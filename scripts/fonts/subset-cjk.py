"""Cuts Noto Sans SC to the characters the PDF reports need: usage: subset-cjk.py NotoSansSC[wght].ttf out.ttf.

Origin, weight and renaming are recorded in backend/ucm_console/reports/fonts/SOURCES.txt."""
import sys
from fontTools.ttLib import TTFont
from fontTools.varLib import instancer
from fontTools import subset
src, out = sys.argv[1], sys.argv[2]
f = TTFont(src)
f = instancer.instantiateVariableFont(f, {"wght": 400})
cps = set()
def codec_chars(enc, lead, trail):
    for a in lead:
        for b in trail:
            try:
                s = bytes([a, b]).decode(enc)
            except Exception:
                continue
            if len(s) == 1: cps.add(ord(s))
codec_chars("gb2312", range(0xA1, 0xF8), range(0xA1, 0xFF))
codec_chars("shift_jis", range(0x81, 0xF0), range(0x40, 0xFD))
cps.update(range(0x3000, 0x3040)); cps.update(range(0x3040, 0x3100)); cps.update(range(0xFF00, 0xFFF0))
cps.update(range(0x20, 0x7F)); cps.update(range(0x2010, 0x2030)); cps.update([0xB7, 0xD7, 0x2026])
opts = subset.Options(); opts.layout_features = []; opts.name_IDs = [0,1,2,3,4,5,6,13,14]; opts.notdef_outline = True
opts.drop_tables += ["GSUB","GPOS","GDEF","BASE","vhea","vmtx","VORG"]
s = subset.Subsetter(opts); s.populate(unicodes=sorted(cps)); s.subset(f)
n = f["name"]
for rec in list(n.names):
    if rec.nameID in (1, 16): rec.string = "UCM Report CJK"
    elif rec.nameID in (4,): rec.string = "UCM Report CJK Regular"
    elif rec.nameID == 6: rec.string = "UCMReportCJK-Regular"
    elif rec.nameID == 3: rec.string = "UCMReportCJK-Regular;subset"
    elif rec.nameID == 5: rec.string = "Subset of Noto Sans SC"
    elif rec.nameID in (2, 17): rec.string = "Regular"
f.save(out)
print(len(cps))
