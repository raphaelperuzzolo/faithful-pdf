"""Page geometry for text reflow; artwork is fixed unless its *placement* is isolated."""
from collections import Counter, defaultdict
import re
import pymupdf as pdf
import form_clips


def image_forms(page, images):
    """Prove a paint belongs to a tiny, image-only Form in page coordinates.

    Clipped, mirrored and transparent images keep their original Form, clip and
    paint order. Never modify a shared image resource or parse arbitrary PDF text.
    """
    doc = page.parent
    forms = page.get_xobjects()
    counts = Counter(f[0] for f in forms)
    parents = defaultdict(list)
    for im in page.get_images(full=True):
        parents[im[-1]].append(im[0])
    found = {}
    for ref, _, _, box in forms:
        if counts[ref] != 1 or len(parents[ref]) != 1:
            continue
        bounds = pdf.Rect(box) * page.transformation_matrix
        if bounds.width > page.rect.width*.16 or bounds.height > page.rect.height*.1:
            continue
        ids = [i for i,im in enumerate(images) if im.get("xref") == parents[ref][0]
               and bounds.intersects(pdf.Rect(im["bbox"]))
               and abs(bounds.width-pdf.Rect(im["bbox"]).width)<max(3,bounds.width*.45)
               and abs(bounds.height-pdf.Rect(im["bbox"]).height)<max(3,bounds.height*.45)]
        if len(ids) != 1:
            continue
        stream = doc.xref_stream(ref)
        # Whitelist an image draw surrounded only by graphics state / clipping.
        tokens = stream.replace(b"/", b" /").split()
        if tokens.count(b"Do") != 1 or not all(
                t in (b"Do", b"q", b"Q", b"cm", b"re", b"W", b"W*", b"n", b"gs", b"TL")
                or re.fullmatch(rb"/[\w.-]+|[-+]?(?:\d+(?:\.\d*)?|\.\d+)",t) for t in tokens):
            continue
        found[ids[0]] = ref
    return found


def framed_units(page, units):
    """A pair brackets the *visible* text envelope with similar boxes on the same band."""
    images = page.get_image_info(xrefs=True)
    forms = image_forms(page, images)
    shapes = [(pdf.Rect(im["bbox"]),i,im["xref"]) for i,im in enumerate(images)]
    shapes += [(d["rect"],None,None) for d in page.get_drawings()]
    words = page.get_text("words")
    frames = {}
    for u in units:
        ls = u["lines"]
        if not u.get("pt") or u["bullet"] or len(ls)>4:
            continue
        ink = [w for l in ls for w in words if w[1]<l["base"]<w[3] and
               w[0]>=l["tx0"]-.5 and w[2]<=l["x1"]+.5]
        if not ink:
            continue
        x,r = min(w[0] for w in ink),max(w[2] for w in ink)
        em = ls[0]["size"]
        y = (ls[0]["base"]+ls[-1]["base"])/2-.25*em
        near = [(s,i,ref) for s,i,ref in shapes if s.y0<=y<=s.y1 and
                1<s.width<5*em and 1<s.height<6*em]
        a = max((k for k in near if 0<=x-k[0].x1<=2.5*em),key=lambda k:k[0].x1,default=None)
        b = min((k for k in near if 0<=k[0].x0-r<=2.5*em),key=lambda k:k[0].x0,default=None)
        if a is None or b is None or (a[1] is None)!=(b[1] is None) or abs(a[0].width-b[0].width)>1 or \
                abs(a[0].height-b[0].height)>1 or abs(a[0].y0-b[0].y0)>1:
            continue
        frames[u["uid"]] = dict(x=x,r=r,boxes=(a[0],b[0]),ids=(a[1],b[1]),
                                movable=form_clips.read_object is not None and a[1] in forms and b[1] in forms)
    # One placement cannot belong to two units.
    counts = Counter(tuple(box) for f in frames.values() for box in f["boxes"])
    return {k:f for k,f in frames.items() if all(counts[tuple(b)]==1 for b in f["boxes"])}


def clip_edits(page, offsets, floor):
    images = page.get_image_info(xrefs=True)
    refs = image_forms(page,images)
    objects = {ref:(name,parent,pdf.Rect(box)*page.transformation_matrix)
               for ref,name,parent,box in page.get_xobjects()}
    parents = defaultdict(dict)
    for i,(dx,dy) in offsets.items():
        if i not in refs or refs[i]<floor: raise form_clips.FixedClip("image Form not private")
        name,parent,_ = objects[refs[i]]
        box = pdf.Rect(images[i]["bbox"])
        ancestor = parent
        while ancestor:
            an,grand,bounds = objects[ancestor]
            move = (dx,dy,dx,dy)
            if max(abs(x-y) for x,y in zip((box & bounds)+move,(box+move) & bounds))>.002:
                raise form_clips.FixedClip("enclosing Form bounds would crop the ornament")
            # Never loosen a clip around an ancestor which may contain the
            # background or other paint. Its original crop must remain sufficient.
            raw = page.parent.xref_stream(grand) if grand else page.read_contents()
            if form_clips.edit(raw,{an:(box,dx,dy)},page.transformation_matrix)!=raw:
                raise form_clips.FixedClip("clipped ancestor contains other artwork")
            ancestor = grand
        if not parent:
            contents = page.get_contents()
            if len(contents)!=1: raise form_clips.FixedClip("multiple enclosing streams")
            parent = contents[0]
        if parent<floor: raise form_clips.FixedClip("enclosing stream not private")
        parents[parent][name] = box,dx,dy
    edits = {}
    for parent,targets in parents.items():
        old = page.parent.xref_stream(parent)
        new = form_clips.edit(old,targets,page.transformation_matrix)
        if new!=old: edits[parent] = old,new
    return edits


def translate_forms(page, offsets, floor):
    """Only touch private Forms created by MuPDF's redaction of *this* page.
    Check actual page-space transforms; reject nested/scaled or repeated instances
    that don't move by exactly the requested amount. No image removal, ever.
    """
    if not offsets:
        return
    doc = page.parent
    before = page.get_image_info(xrefs=True)
    refs = image_forms(page,before)
    previous = {}
    clips = clip_edits(page,offsets,floor)
    try:
        for ref,(_,new) in clips.items():
            doc.update_stream(ref,new)
        for i,(dx,dy) in offsets.items():
            ref = refs.get(i,0)
            if ref < floor or not ref:
                raise ValueError("Não foi possível isolar o ornamento nesta página")
            typ, val = doc.xref_get_key(ref,"Matrix")
            previous[ref] = val
            matrix = pdf.Matrix(1,1) if typ=="null" else pdf.Matrix(*map(float,val.strip("[]").split()))
            # Translate a vector (not a point) through the page-to-PDF transform.
            inv = ~page.transformation_matrix
            delta = pdf.Point(dx,dy)*inv - pdf.Point(0,0)*inv
            matrix.e += delta.x
            matrix.f += delta.y
            doc.xref_set_key(ref,"Matrix","["+" ".join(f"{v:.9g}" for v in matrix)+"]")
        # get_image_info caches hashes and placements on the Page object.
        after = doc[page.number].get_image_info(xrefs=True)
        if len(before)!=len(after):
            raise ValueError("Contagem de imagens mudou")
        for i,(a,b) in enumerate(zip(before,after)):
            dx,dy = offsets.get(i,(0,0))
            expected = list(a["transform"])
            expected[4] += dx
            expected[5] += dy
            if a["digest"]!=b["digest"] or max(abs(v-w) for v,w in zip(expected,b["transform"]))>.015:
                raise ValueError("Deslocamento ambíguo de arte; PDF não salvo")
    except Exception:
        for ref,(old,_) in clips.items():
            doc.update_stream(ref,old)
        for ref,val in previous.items():
            doc.xref_set_key(ref,"Matrix",val)
        raise


def pack(page, units, lines, frames):
    """Walk physical neighbours after all font families are fitted. A short unit
    can pull the next text up by its surplus, never by its original padding.
    """
    by = defaultdict(list)
    for ln in lines:
        by[ln["u"]["uid"]].append(ln)
    bands = []
    for u in units:
        parts = []
        for l in u["lines"]:
            if not parts or l["base"] < parts[-1][-1]["base"] or (
                    abs(l["x0"]-parts[-1][-1]["x0"])>60 and
                    min(l["x1"],parts[-1][-1]["x1"])<=max(l["x0"],parts[-1][-1]["x0"])):
                parts.append([])
            parts[-1].append(l)
        for part in parts:
            x,r = min(l["x0"] for l in part),max(l["x1"] for l in part)
            actual = [ln for ln in by[u["uid"]] if len(parts)==1 or
                      x-35 <= ln["slot"]["left"] < r]
            bands.append(dict(u=u,x=x,r=r,top=part[0]["base"],end=part[-1]["base"],
                              ls=actual,single=len(parts)==1))
    moving_images = {i for f in frames.values() if f["movable"] for i in f["ids"]}
    obstacles = [pdf.Rect(im["bbox"]) for i,im in enumerate(page.get_image_info())
                 if i not in moving_images and not (
                     pdf.Rect(im["bbox"]).width > page.rect.width * 0.45 and
                     pdf.Rect(im["bbox"]).height > page.rect.height * 0.45)]
    moving_paths = {i for u in units if u.get("pt") is not None for icon in u["icons"].values()
                    for i in icon["paths"]}
    obstacles += [d["rect"]+(-.2,-.2,.2,.2) for i,d in enumerate(page.get_drawings()) if i not in moving_paths]
    obstacles += [pdf.Rect(bb) for u in units if u.get("pt") is None for l in u["lines"] for bb in l["bboxes"]]
    # Keep fonts intentionally omitted by the extractor (folios, ornamental
    # initials, etc.) as obstacles too; don't mistake translated source ink for art.
    source = [l for u in units for l in u["lines"]]
    for b in page.get_text("dict",flags=0)["blocks"]:
        for l in b["lines"]:
            for s in l["spans"]:
                box = pdf.Rect(s["bbox"])
                if s["text"].strip() and not any(abs(t["base"]-s["origin"][1])<1.5 and
                        t["x0"]-1<=box.x0 and box.x1<=t["x1"]+1 for t in source):
                    obstacles.append(box)
    table_cells = set()
    for b in bands:
        if b["top"] != b["end"]:
            continue
        if any(c is not b and c["top"]==c["end"] and abs(c["top"]-b["top"])<1 and
               abs(c["x"]-b["x"])<page.rect.width*.37 for c in bands):
            table_cells.add(b["u"]["uid"])
    # A title and short instruction immediately introducing a fixed grid must
    # remain with that grid. Otherwise the cascade opens a new hole at its head.
    pinned = set(table_cells)
    for b in bands:
        if b["u"]["uid"] not in table_cells:
            continue
        pred = sorted((a for a in bands if 0<b["top"]-a["end"]<=1.6*a["u"]["pitch"]
                       and min(a["r"],b["r"])>max(a["x"],b["x"])),key=lambda a:-a["end"])
        if not pred or pred[0]["u"]["uid"] in table_cells:
            continue
        caption = pred[0]
        pinned.add(caption["u"]["uid"])
        for a in bands:
            if a["top"]==a["end"] and abs(a["x"]-caption["x"])<4 and \
                    0<caption["top"]-a["end"]<=1.6*caption["u"]["pitch"]:
                pinned.add(a["u"]["uid"])
    # Pin headings that have a horizontal rule (<hr>, vector OR raster ornament)
    # directly underneath or above so they never detach from their divider/frame.
    pw, ph = page.rect.width, page.rect.height
    img_rects = [pdf.Rect(im["bbox"]) for im in page.get_image_info(xrefs=True)
                 if im.get("xref") not in moving_images]
    non_bg_imgs = [r for r in img_rects if not (r.width > pw * 0.8 and r.height > ph * 0.8)]
    hr_lines = [d["rect"] for i, d in enumerate(page.get_drawings())
                if i not in moving_paths and d["rect"].height <= 4 and d["rect"].width >= 40]
    hr_lines += [r for r in non_bg_imgs if r.height <= 80 and r.width >= 40]
    for b in bands:
        u_lines = b["u"].get("lines") or []
        em = max((l.get("size") or 0 for l in u_lines), default=0)
        if (len(u_lines) <= 3 or em >= 13) and hr_lines:
            top_ink = b["top"] - 0.83 * em
            if any(((-6 <= hr.y0 - b["end"] <= 16) or (-6 <= top_ink - hr.y1 <= 16))
                   and min(hr.x1, b["r"]) > max(hr.x0, b["x"]) for hr in hr_lines):
                pinned.add(b["u"]["uid"])
    callout_boxes = [d["rect"] for i, d in enumerate(page.get_drawings())
                     if i not in moving_paths and d["rect"].height > 25 and d["rect"].width > 120
                     and not d["rect"].contains(page.rect)]
    for b in sorted(bands,key=lambda b:b["top"]):
        u, actual = b["u"],b["ls"]
        if not actual or not b["single"] or "#" in u["uid"]:
            continue
        if any(min(ln["slot"]["right"],b["r"]) <= max(ln["slot"]["left"],b["x"]) for ln in actual):
            continue  # the fitted translation itself jumped into another column
        if u["uid"] in pinned or u.get("cell_centered"):
            continue  # never detach a table label from another cell on its row
        if b["top"] == b["end"] and len(u.get("lines") or []) <= 2:
            below = [c for c in bands if c["top"] > b["end"] + 0.5 and min(c["r"], b["r"]) > max(c["x"], b["x"])]
            if below:
                nxt = min(below, key=lambda c: c["top"])
                if (nxt["top"] - b["end"] <= 1.6 * max(u["pitch"], nxt["u"]["pitch"])
                        and (not nxt["single"] or nxt["u"]["uid"] in pinned or not nxt["ls"] or "#" in nxt["u"]["uid"])):
                    continue  # never detach a heading from its pinned/multi-column body
        above = [a for a in bands if a["end"]<b["top"]-.5 and min(a["r"],b["r"])>max(a["x"],b["x"])]
        if not above:
            continue
        a = max(above,key=lambda a:a["end"])
        a_box = pdf.Rect(a["x"], a["top"] - 6, a["r"], a["end"] + 2)
        b_box = pdf.Rect(b["x"], b["top"] - 6, b["r"], b["end"] + 2)
        if any(cb.contains(a_box) and not cb.contains(b_box) for cb in callout_boxes):
            continue
        gap = b["top"]-a["end"]
        if not a["ls"] or gap>3*max(a["u"]["pitch"],u["pitch"]) or \
                any(c is not a and abs(c["end"]-a["end"])<1 for c in above):
            continue
        delta = max(ln["slot"]["base"] for ln in a["ls"])+gap-min(ln["slot"]["base"] for ln in actual)
        if delta>=-.45:
            continue
        frame = frames.get(u["uid"])
        if frame and not frame["movable"]:
            continue
        # Sweep each line's full measure, not just its start/end coordinates.
        def linebox(ln):
            s = ln["slot"]; em = ln["u"]["lines"][0]["size"]
            icons = ln["meas"].icons
            extras = [icons[token] for w in ln["words"] for token,_ in w if token in icons]
            y0 = min([-.83*em]+[i["bbox"][1]-i["base"] for i in extras])
            y1 = max([.20*em]+[i["bbox"][3]-i["base"] for i in extras])
            return pdf.Rect(s["left"],s["base"]+y0,s["right"],s["base"]+y1)
        boxes = [linebox(ln) for ln in actual]
        boxes += list(frame["boxes"]) if frame else []
        fixed = [o for o in obstacles if not o.contains(page.rect) and not any(o.intersects(box) for box in boxes)]
        fixed += [linebox(ln) for ln in lines if ln["u"] is not u]
        for uid,f in frames.items():
            if uid!=u["uid"] and f["movable"]:
                other = by[uid][0]
                dy = other["slot"]["base"]-other["u"]["lines"][0]["base"]
                fixed.extend(r+(0,dy,0,dy) for r in f["boxes"])
        draw_boxes = [d["rect"]+(-.2,-.2,.2,.2) for i,d in enumerate(page.get_drawings()) if i not in moving_paths]
        img_containers = [r+(-2,-2,2,2) for r in non_bg_imgs if r.height > 16 and r.width > 40]
        containers = [o for o in draw_boxes + img_containers if not o.contains(page.rect) and all(o.contains(box) for box in boxes)]
        if any(not o.contains(box+(0,delta,0,delta)) for o in containers for box in boxes):
            continue
        if any((box | (box+(0,delta,0,delta))).intersects(o) for box in boxes for o in fixed):
            continue
        for ln in actual:
            ln["slot"] = dict(ln["slot"],base=ln["slot"]["base"]+delta)
