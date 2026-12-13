"""Token-free verification of the bot-controlled caption surface.

Exercises set_layout / set_cta / set_footer / set_brand_tag and the layout engine
in pixiv_lab.caption — no network, no pixiv token, no Telegram.
Note: the brand tag and format tags are appended by pixiv_lab.tags.classify_tags
(a higher layer); this test hands build_caption its already-built tag list, so it
verifies only what caption.py itself owns: ordering, spacing, labels, overrides.
Run:  python test_layout.py
"""
import logging
import sys

# Windows consoles default to cp1252; emoji in the CTA defaults crash print().
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import pixiv_lab.caption as C
import pixiv_lab.tags as T

logging.basicConfig(level=logging.WARNING, format="%(message)s")

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  {detail}" if detail and not cond else ""))
    if not cond:
        failures.append(name)


# fresh state
C.set_layout("")
C.set_cta({})
C.set_footer("")
T.set_brand_tag("")

fake_parts = {"title": "Title & <b>bold</b>", "teaser": "Teaser line"}
fake_hashtags = ["#Character", "#Franchise", "#Art"]

# 1) hashtags BEFORE title; order + spacing must match the batched layout exactly
C.set_layout("hashtags title teaser cta footer")
out = C._assemble(fake_parts, "CTA TEXT", fake_hashtags, "<a href='x'>Join us</a>")
expected = "#Character #Franchise #Art\n\n<b>Title &amp; &lt;b&gt;bold&lt;/b&gt;</b>\n<i>Teaser line</i>\n\n<blockquote>CTA TEXT</blockquote>\n\n<a href='x'>Join us</a>"
check("layout hashtag-first exact", out == expected, repr(out))

# 1b) title/teaser stay TIGHT (one newline) only when adjacent; other blocks get blank lines
check("tight title/teaser (decoded)", "\n<i>Teaser" in out and "\n\n<i>Teaser" not in out, repr(out))
check("blank line before CTA block", "\n\n<blockquote>" in out, repr(out))

# 2) CTA override via set_cta flows into build_caption (zip link label + plain fallback)
C.set_layout("title teaser cta hashtags footer")
C.set_cta({"zip_link": "MY ZIP LINK LABEL", "zip_plain": "MY PLAIN"})
link_out = C.build_caption(fake_parts, "zip", 5, ["#ow"], None, page_url="https://t.me/x")
plain_out = C.build_caption(fake_parts, "zip", 5, ["#ow"], None, page_url=None)
check("zip_link override", "MY ZIP LINK LABEL" in link_out and "Tap to get" not in link_out, link_out)
check("zip_plain override", "MY PLAIN" in plain_out and "below" not in plain_out, plain_out)

# 2b) gallery word override for album/bot format; layout has no hashtags block -> tags not shown
C.set_cta({"gallery_word": "{count} shots"})
C.set_layout("title teaser cta footer")
gout = C.build_caption(fake_parts, "bot", 4, ["#a"], None, page_url="https://t.me/x")
check("gallery_word override+link", "4 shots" in gout and "https://t.me/x" in gout and "#a" not in gout, gout[:200])
C.set_cta({})

# 3) footer flows in from set_footer
C.set_footer("<a href='https://t.me/link'>Join us</a>")
out = C.build_caption(fake_parts, "bot", 6, ["#waifu"], None)
check("footer rendered", "Join us" in out, out[-120:])

# 3b) caption.footer=false in rules suppresses the footer
out = C.build_caption(fake_parts, "bot", 6, ["#waifu"], {"caption": {"footer": False}})
check("footer suppressed by rule", "Join us" not in out, repr(out))
C.set_footer("")

# 4) no teaser: layout without the teaser block drops it
C.set_layout("title cta footer")
out = C._assemble(fake_parts, "CTA", ["#a"], "<footer>")
check("no teaser", "Teaser" not in out and out.startswith("<b>Title"), out[:100])

# 5) invalid layout keeps the last valid one; garbage never breaks a run
C.set_layout("bogus nothing")
check("invalid layout ignored", C._LAYOUT == ("title", "cta", "footer"), C._LAYOUT)

# 6) cta: unknown keys and non-string values are ignored, valid ones applied
C.set_cta({"bogus": "x", "btn_none": 3, "sep": " | ", "zip_link": "new"})
check("unknown/non-string cta ignored, valid applied",
      C._CTA["sep"] == " | " and C._CTA["zip_link"] == "new" and C._CTA["gallery_one"] == "Get the album",
      {k: C._CTA[k] for k in ("sep", "zip_link", "gallery_one")})

# 6b) multiline cover CTA is split; only one filled line is printed
C.set_cta({"franchise": "More {f} one 🎮\nMore {f} two ✨\nMore {f} three"})
hook = C.pick_cover_line("franchise", None, "Honkai", {}, "hook")
check("multiline CTA splits to a list", len(C._as_cta_lines(C._CTA_COVER["franchise"])) == 3)
check("one franchise line chosen", "Honkai" in hook and "\n" not in hook, hook)
mem = {}
seen = {C.pick_cover_line("franchise", None, "Genshin", mem, "hook") for _ in range(12)}
check("rotation uses more than one version", len(seen) >= 2, seen)

# 6c) real lists: pick one; char → franchise → generic
C.set_cta({
    "char": ["Only {n} line"],
    "franchise": ["Only {f} line"],
    "none": ["Only generic line"],
})
one = C.pick_cover_line("franchise", None, "Star Rail", {}, "hook")
check("list CTA picks one franchise line", one == "Only Star Rail line", one)
fb = C.pick_cover_line("char", None, "Genshin", {}, "hook")
check("missing character falls back to franchise", fb == "Only Genshin line", fb)
gen = C.pick_cover_line("none", None, None, {}, "hook")
check("no names uses generic", gen == "Only generic line", gen)

# 6d) channel tag policy drops denied tags and respects max
T.set_hashtag_cfg({"deny": ["waifu", "beer", "maid"], "max": 3, "fallback": ["#GachaArt"]})
polished = T.polish_hashtags(["#HonkaiStarRail", "#Waifu", "#Beer", "#Gallery", "#Maid", "#Art"])
check("denied hashtags stripped", "#Waifu" not in polished and "#Beer" not in polished and "#Maid" not in polished, polished)
check("hashtag max applied", len(polished) <= 3, polished)
T.set_hashtag_cfg({})

# 7) set_brand_tag normalizes and stores (used by classify_tags, verified here)
T.set_brand_tag("#MyChannel")
check("brand tag normalized", T.get_brand_tag() == "#MyChannel", T.get_brand_tag())
T.set_brand_tag("")
check("empty brand tag clears", T.get_brand_tag() == "", T.get_brand_tag())

# 8) bot schema sync check (fails if bot pixiv.rules.json drifts from rules.ALLOWED_KEYS)
import json as _json
from pathlib import Path as _Path
_schema_path = _Path(__file__).resolve().parent.parent / "triggeraidabot" / "docs" / "schemas" / "pixiv.rules.json"
if _schema_path.exists():
    from pixiv_lab.rules import ALLOWED_KEYS as _ALLOWED_KEYS
    _bot_keys = set(_json.loads(_schema_path.read_text(encoding="utf-8"))["keys"].keys())
    check("pixiv schema matches bot", _bot_keys == _ALLOWED_KEYS, {"bot_only": sorted(_bot_keys - _ALLOWED_KEYS), "machine_only": sorted(_ALLOWED_KEYS - _bot_keys)})

print()
# 8) contract ack grammar check
import json as _cjson, re as _cre
from pathlib import Path as _CPath
_cpath = _CPath(__file__).resolve().parent.parent / "triggeraidabot" / "docs" / "schemas" / "contract.json"
if _cpath.exists():
    _pats = _cjson.loads(_cpath.read_text(encoding="utf-8"))["ack"]["patterns"]
    check("pixiv ack item grammar", bool(_cre.match(_pats["item"], "/ack wl-1 item pixiv:123=sent sent - -")))
    check("pixiv ack blob grammar", bool(_cre.match(_pats["blob"], "/ack wl-1 blob rt 1 1 {}")))
    check("pixiv ack done grammar", bool(_cre.match(_pats["done"], "/ack wl-1 done")))

print("all checks passed") if not failures else print(f"{len(failures)} FAILURE(S)")
sys.exit(1 if failures else 0)
