"""Move only the four numeric operands of a proved, ornament-only clipping rect.
The PDF object reader skips strings, arrays and dictionaries; unrelated stream
bytes (including text and marked content) are never reserialized.
"""
import io
import re
import pymupdf as pdf
try:
    from pypdf.generic import read_object
except ImportError:
    read_object = None


class FixedClip(ValueError):
    pass


def operators(raw):
    s = io.BytesIO(raw)
    args, first = [], 0
    while True:
        pos = s.tell()
        c = s.read(1)
        if not c: break
        if c in b"\0\t\n\f\r ": continue
        if c==b"%":
            end = re.search(rb"[\r\n]",raw[pos:])
            s.seek(pos+end.end() if end else len(raw))
            continue
        if not args: first = pos
        if c.isalpha() or c in b"'\"":
            m = re.match(rb"[a-zA-Z0-9*'\"]+",raw[pos:pos+32])
            op = m.group()
            s.seek(pos+len(op))
            if op==b"BI": raise FixedClip("inline bitmap in enclosing stream")
            yield op,args,first,pos
            args = []
        else:
            s.seek(pos)
            try:
                args.append(read_object(s,None,"bytes"))
            except Exception as exc:
                raise FixedClip("unrecognized enclosing PDF operand") from exc
            if s.tell()<=pos: raise FixedClip("invalid PDF operand")


def edit(raw, targets, page_matrix):
    """targets: local Form name -> (old image bounds in page space, dx, dy)."""
    active, stack, clips = [],[],[]
    ctm = pdf.Matrix(1,1)
    path = None
    pending = False
    seen = set()
    paints = {b"Do",b"Tj",b"TJ",b"'",b'"',b"S",b"s",b"f",b"F",b"f*",b"B",b"B*",b"b",b"b*",b"sh"}
    for op,args,start,end in operators(raw):
        if op==b"q": stack.append((active[:],ctm))
        elif op==b"Q": active,ctm = stack.pop()
        elif op==b"cm": ctm = pdf.Matrix(*map(float,args))*ctm
        elif op==b"re" and path is None:
            x,y,w,h = map(float,args)
            path = (pdf.Rect(x,y,x+w,y+h),start,end) if w>0 and h>0 and ctm==pdf.Matrix(1,1) else False
        elif op in (b"m",b"l",b"c",b"v",b"y",b"h",b"re"):
            path = False
        elif op in (b"W",b"W*"): pending = True
        if op in paints:
            name = str(args[0])[1:] if op==b"Do" else None
            if name in targets:
                if name in seen or ctm!=pdf.Matrix(1,1): raise FixedClip("ambiguous Form placement")
                seen.add(name)
            for idx in active:
                clips[idx][1].add(name)
        if op==b"n" or op in paints-{b"Do",b"Tj",b"TJ",b"'",b'"',b"sh"}:
            if pending:
                active.append(len(clips)); clips.append((path,set()))
            path,pending = None,False
    if seen!=set(targets): raise FixedClip("missing Form placement")
    edits = []
    for path,children in clips:
        these = [targets[k] for k in children if k in targets]
        if not these: continue
        if not path: raise FixedClip("non-rectangular enclosing clip")
        original,start,end = path
        clip = original*page_matrix
        def equivalent(new):
            for box,dx,dy in these:
                move = (dx,dy,dx,dy)
                expected = (box & clip)+move
                actual = (box+move) & new
                if max(abs(x-y) for x,y in zip(expected,actual))>.002:
                    return False
            return True
        if equivalent(clip): continue
        if not children.issubset(targets): raise FixedClip("clip shared with unrelated paint")
        left = min(these,key=lambda t:t[0].x0)[1]
        right = max(these,key=lambda t:t[0].x1)[1]
        top = min(these,key=lambda t:t[0].y0)[2]
        bottom = max(these,key=lambda t:t[0].y1)[2]
        new = clip+(left,top,right,bottom)
        if not equivalent(new): raise FixedClip("cannot preserve each clipped footprint")
        r = new*~page_matrix
        # Retain exact original PDF-space coordinates in dimensions that didn't
        # change (page transforms use single-precision floats).
        d = tuple(v-w for v,w in zip(r,original))
        vals = [v+(step if abs(step)>.0001 else 0) for v,step in zip(original,d)]
        x,y,x1,y1 = vals
        edits.append((start,end,(" ".join(f"{n:.9f}".rstrip("0").rstrip(".") for n in (x,y,x1-x,y1-y))+" ").encode()))
    for start,end,new in sorted(edits,reverse=True):
        raw = raw[:start]+new+raw[end:]
    return raw
