import sys
from fontTools.ttLib import TTFont
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.pens.transformPen import TransformPen
from fontTools.pens.recordingPen import DecomposingRecordingPen
src, dst, fam = sys.argv[1], sys.argv[2], sys.argv[3]
f = TTFont(src)
gs = f.getGlyphSet()
glyf = f["glyf"]
for name in f.getGlyphOrder():
    rec = DecomposingRecordingPen(gs)
    gs[name].draw(rec)
    pen = TTGlyphPen(None)
    rec.replay(TransformPen(pen, (1, 0, 0.2, 1, 0, 0)))
    glyf[name] = pen.glyph()
for t in ("fpgm", "prep", "cvt ", "hdmx", "LTSH", "VDMX", "gasp"):
    if t in f: del f[t]
for rec in f["name"].names:
    if rec.nameID in (1, 4, 6, 16):
        s = fam.replace(" ", "") if rec.nameID == 6 else fam
        rec.string = s
f["post"].italicAngle = -11.3
f["head"].macStyle |= 2
f["OS/2"].fsSelection = (f["OS/2"].fsSelection | 1) & ~64
f.save(dst)
