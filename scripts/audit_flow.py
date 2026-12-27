"""Compare printed unit geometry, not renderer intentions. Run in the book project:
python scripts/audit_flow.py FIRST LAST OUTPUT.pdf [--all] [--json FILE] [--full-pdf]
"""
import argparse
from collections import Counter
import json
import re
import statistics
import sys
from pathlib import Path

import pymupdf as pdf
sys.path.insert(0,str(Path(__file__).resolve().parent))
import render


_PUA_ADOBE_KIS = str.maketrans({
    "\ue000": "B", "\ue001": "E", "\ue002": "S",
    "\ue003": "b", "\ue004": "s", "\ue005": "w", "\ue006": "y",
})


def letters(text):
    text = text.translate(_PUA_ADOBE_KIS)
    return "".join(c for c in text.casefold() if c.isalnum() or c in "+&")


def printed_rows(page, pno=None):
    """MuPDF can extract separate colours/fonts in separate blocks on one baseline."""
    gutters = render._page_gutters(pno) if pno is not None else None
    groups = {}
    for b in page.get_text("rawdict", flags=0)["blocks"]:
        for line in b["lines"]:
            for s in line["spans"]:
                if "Dingbats" in s["font"]:
                    continue
                for c in s["chars"]:
                    if not letters(c["c"]):
                        continue
                    groups.setdefault(round(c["origin"][1], 2), []).append(c)
    rows = []
    for y, chars in groups.items():
        group = []
        for c in sorted(chars, key=lambda a: a["origin"][0]):
            norms = letters(c["c"])
            if group and norms and abs(c["origin"][0] - group[-1]["origin"][0]) < 0.8 and group[-1]["c"] == norms[0]:
                continue
            gap = c["bbox"][0] - group[-1]["bbox"][2] if group else 0
            cross_gutter = bool(
                gutters
                and group
                and gap > 4
                and any(group[-1]["bbox"][2] < g + 2 and c["bbox"][0] > g - 2 for g in gutters)
            )
            if group and (gap > max(14, c["bbox"][3]-c["bbox"][1]) or cross_gutter):
                rows.append((y, group))
                group = []
            group.extend((c | {"c": normalized}) for normalized in norms)
        if group:
            rows.append((y, group))
    return [(y, g, "".join(letters(c["c"])[0] for c in g)) for y, g in rows]


def locate(rows, unit, text):
    """Consume the entire translation. Break ties between repeated labels by EN geometry."""
    text = letters(re.sub(r"<[^>]*>|\[\[icon:\d+\]\]", "", text))
    if not text:
        return []
    src = unit["lines"]
    steps = [0]
    failed = set()
    def search(pos, prev, seen):
        if pos == len(text):
            return []
        steps[0] += 1
        if steps[0] > 4000:
            return None
        state = (pos, prev[0] if prev else None, prev[1] if prev else None)
        if state in failed:
            return None
        choices = []
        for i, (y, chars, row) in enumerate(rows):
            if i in seen:
                continue
            k = row.find(text[pos]) if pos == 0 else (0 if row.startswith(text[pos]) else -1)
            while k != -1:
                length = 0
                while k + length < len(row) and pos + length < len(text) and row[k + length] == text[pos + length]:
                    length += 1
                if length and (k + length == len(row) or pos + length == len(text) or pos == 0 or k == 0):
                    x = chars[k]["bbox"][0]
                    dist = min(3 * abs(y - l["base"]) + abs(x - l["tx0"]) for l in src)
                    if k or k + length < len(row):
                        dist += 15
                    if prev:
                        py, px = prev
                        if y < py - .1 and abs(x - px) < 70:
                            break
                        dist += abs(x - px) * .1
                    choices.append((-length, dist, i, k))
                k = row.find(text[pos], k + 1) if pos == 0 else -1
        for neg, _, i, k in sorted(choices)[:16]:
            y, chars, _ = rows[i]
            x = chars[k]["bbox"][0]
            rest = search(pos - neg, (y, x), seen | {i})
            if rest is not None:
                return [(y, x, chars[k - neg - 1]["bbox"][2])] + rest
        failed.add(state)
        return None
    result = search(0, None, set())
    if not result:
        raise ValueError(f'{unit["uid"]}: printed text not found in full: {text[:50]}')
    return result


def runs(lines):
    parts = []
    for y, x, r in lines:
        if parts and abs(y-parts[-1][-1][0]) < .2:
            yy,xx,rr = parts[-1].pop()
            parts[-1].append((yy,min(xx,x),max(rr,r)))
            continue
        if not parts or y < parts[-1][-1][0]-.1 or (abs(x-parts[-1][-1][1]) > 75 and
                min(r,parts[-1][-1][2]) <= max(x,parts[-1][-1][1])):
            parts.append([])
        parts[-1].append((y, x, r))
    return parts


def _color_sig(c):
    if c is None:
        return None
    return tuple(round(v, 3) for v in c)


def drawing_sig(d):
    r = d["rect"]
    return (
        round(r.x0, 1), round(r.y0, 1), round(r.x1, 1), round(r.y1, 1),
        _color_sig(d["color"]), _color_sig(d["fill"]),
        round(d["width"] or 0, 2), len(d["items"]),
    )


def _drawing_style(d):
    return (_color_sig(d["color"]), _color_sig(d["fill"]), round(d["width"] or 0, 2), len(d["items"]))


def _image_sig_list(page, skip_boxes=()):
    inner = page.rect + (2, 2, -2, -2)
    out = []
    for im in page.get_image_info():
        r = pdf.Rect(im["bbox"])
        if not r.intersects(inner):
            continue
        if any(r.intersects(sb) and abs(r.width - sb.width) < 1 and abs(r.height - sb.height) < 1 for sb in skip_boxes):
            continue
        out.append((round(r.x0, 1), round(r.y0, 1), round(r.x1, 1), round(r.y1, 1), im["width"], im["height"]))
    return out


def page_art_diffs(en, pt, units=None, tr=None):
    diffs = []
    en_grp = en.parent.xref_get_key(en.xref, "Group")
    pt_grp = pt.parent.xref_get_key(pt.xref, "Group")
    if en_grp[0] != "null" and pt_grp[0] == "null":
        diffs.append(dict(kind="group_lost", en=en_grp[1], pt=pt_grp[1]))

    icon_paths = set()
    icon_boxes = []
    ul_seqnos = set()
    skip_img_boxes = []
    if units is not None and tr is not None:
        changed = [i for i, u in enumerate(units) if u["uid"] in tr and tr[u["uid"]] != u["text"]]
        for i in changed:
            for l in units[i].get("lines", ()):
                for ic in l.get("icons", {}).values():
                    icon_paths.update(ic.get("paths", ()))
                    icon_boxes.append(pdf.Rect(ic["bbox"]) + (-0.05, -0.05, 0.05, 0.05))
        if changed:
            uls = render.underlines(en, units, changed, icon_boxes)
            ul_seqnos = {ul["seqno"] for ul in uls}
        try:
            frames = render.flow_bands.framed_units(en, units)
            for f in frames.values():
                if f.get("movable"):
                    skip_img_boxes.extend(pdf.Rect(b) for b in f.get("boxes", ()))
        except Exception:
            pass

    allowed_styles = Counter()
    en_cnt = Counter()
    for d in en.get_drawings():
        if not (d["rect"] + (-0.5, -0.5, 0.5, 0.5)).intersects(en.rect):
            continue
        if d["seqno"] in icon_paths or d["seqno"] in ul_seqnos:
            allowed_styles[_drawing_style(d)] += 1
            continue
        en_cnt[drawing_sig(d)] += 1

    pt_cnt = Counter()
    for d in pt.get_drawings():
        if not (d["rect"] + (-0.5, -0.5, 0.5, 0.5)).intersects(pt.rect):
            continue
        pt_cnt[drawing_sig(d)] += 1

    missing = en_cnt - pt_cnt
    raw_added = pt_cnt - en_cnt
    added = Counter()
    for sig, cnt in raw_added.items():
        style = (sig[4], sig[5], sig[6], sig[7])
        used = min(cnt, allowed_styles.get(style, 0))
        if used:
            allowed_styles[style] -= used
        if cnt - used > 0:
            added[sig] = cnt - used

    n_miss = sum(missing.values())
    n_add = sum(added.values())
    if n_miss or n_add:
        diffs.append(dict(
            kind="vector_diff",
            missing=n_miss,
            added=n_add,
            sample_missing=[list(s) for s in list(missing.keys())[:5]],
            sample_added=[list(s) for s in list(added.keys())[:5]],
        ))

    en_imgs = Counter(_image_sig_list(en, skip_img_boxes))
    pt_imgs = Counter(_image_sig_list(pt, skip_img_boxes))
    im_miss = sum((en_imgs - pt_imgs).values())
    im_add = sum((pt_imgs - en_imgs).values())
    if im_miss or im_add:
        diffs.append(dict(
            kind="image_diff",
            missing=im_miss,
            added=im_add,
            sample_missing=[list(s) for s in list((en_imgs - pt_imgs).keys())[:3]],
            sample_added=[list(s) for s in list((pt_imgs - en_imgs).keys())[:3]],
        ))
    return diffs


def audit_page(en, pt, units, tr):
    pno = int(units[0]["uid"][1:4]) if units and re.match(r"^p\d{3}", units[0].get("uid", "")) else None
    rows = printed_rows(pt, pno)
    pt_spans = [
        sp
        for b in pt.get_text("dict")["blocks"]
        for l in b.get("lines", [])
        for sp in l.get("spans", [])
        if sp["text"].strip()
    ]
    bands = []
    col_holes = []
    shrinks = []
    ragged_just = []
    norm_align = {}
    _units_copy = [dict(u) for u in units]
    render.normalize_paragraph_styles(_units_copy, page_w=en.rect.width)
    for uc in _units_copy:
        norm_align[uc["uid"]] = uc.get("align")
    for u in units:
        ls = u["lines"]
        src = runs([(l["base"], l["tx0"], l["x1"]) for l in ls])
        changed = u["uid"] in tr and tr[u["uid"]] != u["text"]
        loc = []
        out = []
        if changed:
            try:
                loc = locate(rows, u, tr[u["uid"]])
                out = runs(loc) if loc else []
            except ValueError as e:
                print(f'aviso [locate] {e}', file=sys.stderr)
            if len(ls) >= 3 and loc:
                en_sz = render.kparts(u["key"])[0]
                pt_szs = [
                    sp["size"]
                    for y, x0, x1 in loc
                    for sp in pt_spans
                    if abs(sp["origin"][1] - y) <= 1.2
                    and sp["bbox"][2] >= x0 - 2
                    and sp["bbox"][0] <= x1 + 2
                ]
                if pt_szs and en_sz:
                    pt_sz = statistics.median(pt_szs)
                    ratio = pt_sz / en_sz
                    if ratio <= 0.945:
                        shrinks.append(dict(
                            uid=u["uid"],
                            en_sz=round(en_sz, 2),
                            pt_sz=round(pt_sz, 2),
                            ratio=round(ratio, 3),
                        ))
            if (norm_align.get(u["uid"]) == "justify" and len(ls) >= 3 and out
                    and max(l.get("size") or 0 for l in ls) < 14
                    and not render.shaped_block(u)):
                nl = ls[:-1]
                bx0 = nl[1]["x0"] if len(nl) >= 2 else nl[0]["x0"]
                same_en = [l for l in nl if abs(l["x0"] - bx0) <= 22 and (l["x1"] - l["x0"]) > 80]
                if len(same_en) >= 2 and max(l["x1"] for l in same_en) - min(l["x1"] for l in same_en) <= 3.2:
                    worst_gap = 0.0
                    worst_col_r = 0.0
                    for part in out:
                        if len(part) < 3:
                            continue
                        en_same = [l["x1"] for l in ls if abs(l["x0"] - part[0][1]) <= 25 and (l["x1"] - l["x0"]) > 80]
                        col_r = max(en_same) if en_same else max(p[2] for p in part)
                        min_r = min(p[2] for p in part[:-1])
                        if col_r - min_r > 18.0 and (col_r - min_r) > worst_gap:
                            worst_gap = col_r - min_r
                            worst_col_r = col_r
                    if worst_gap > 0.0:
                        ragged_just.append(dict(
                            uid=u["uid"],
                            worst_gap=round(worst_gap, 1),
                            col_r=round(worst_col_r, 1),
                        ))
        for idx_part, part in enumerate(src):
            x = min(l[1] for l in part)
            printed = min(out, key=lambda p: abs(min(l[1] for l in p)-x)) if out else []
            # A source run can disappear when a paragraph no longer continues in the other column.
            if len(src)>1 and printed and abs(min(l[1] for l in printed)-x) > 75:
                printed = []
            if changed and len(src) > 1 and idx_part >= 1 and not printed:
                col_holes.append(dict(
                    uid=u["uid"],
                    en_lines=len(part),
                    y0=round(part[0][0], 1),
                    y1=round(part[-1][0], 1),
                ))
            bands.append((u, part, printed))
    pitch = statistics.median([b[0]-a[0] for _, part, _ in bands for a,b in zip(part, part[1:])
                               if 5 < b[0]-a[0] < 25] or [12])
    def fixed_grid(u,part):
        # A stationary cell beside an untouched cell, with the same two column
        # starts repeated on the next/previous row, is independently verifiable.
        if len(part)!=1:
            return False
        y,x,_ = part[0]
        for v,p,_ in bands:
            if v is u or len(p)!=1 or abs(y-p[0][0])>1 or abs(x-p[0][1])>en.rect.width*.37:
                continue
            if v["uid"] in tr and tr[v["uid"]]!=v["text"]:
                continue
            for _,near,_ in bands:
                yy,xx,_ = near[0]
                if 1<abs(yy-y)<2*pitch and abs(xx-x)<5 and any(
                        abs(row[0][0]-yy)<1 and abs(row[0][1]-p[0][1])<5 for _,row,_ in bands):
                    return True
        return False
    pairs = []
    for u, part, out in bands:
        if not out:
            continue
        x, r = min(l[1] for l in part), max(l[2] for l in part)
        above = [(v, p, q) for v,p,q in bands if v is not u and p[-1][0] < part[0][0]-.5
                 and min(r,max(l[2] for l in p)) > max(x,min(l[1] for l in p))]
        top = max((p[-1][0] for _,p,_ in above), default=-1e9)
        for v,p,q in above:
            if not q or top-p[-1][0] > .5:
                continue
            gap = part[0][0]-p[-1][0]
            actual = out[0][0]-q[-1][0]
            local = statistics.median([l[0]-k[0] for k,l in zip(p,p[1:]) if 4<l[0]-k[0]<35] or [pitch])
            b_shift = out[0][0] - part[0][0]
            pairs.append(dict(a=v["uid"], b=u["uid"], en=round(gap,2), pt=round(actual,2),
                              pitch=round(local,2), flow=gap <= 1.6*local,
                              fixed_grid=fixed_grid(u,part), b_shift=round(b_shift,2)))
    pads = []
    def shapes(page):
        return [pdf.Rect(im["bbox"]) for im in page.get_image_info()] + [d["rect"] for d in page.get_drawings()]
    def ink(page, part):
        words = page.get_text("words")
        rs = [pdf.Rect(w[:4]) for y,x,r in part for w in words
              if w[1] < y < w[3] and x-4 <= w[0] and w[2] <= r+5]
        if not rs:
            raise ValueError(f"no printed words at {part}")
        return min(w.x0 for w in rs), max(w.x1 for w in rs)
    shapes_en, shapes_pt = shapes(en), shapes(pt)
    for u,part,out in bands:
        if not out or len(part)>4 or u["bullet"]:
            continue
        left, right = ink(en, part)
        cy = (part[0][0]+part[-1][0])/2-2
        small = [s for s in shapes_en if s.y0 <= cy <= s.y1 and 1<s.width<4*pitch and 1<s.height<4*pitch]
        a = max((s for s in small if 0 <= left-s.x1 <= 2*pitch),key=lambda s:s.x1,default=None)
        b = min((s for s in small if 0 <= s.x0-right <= 2*pitch),key=lambda s:s.x0,default=None)
        if a is None or b is None or abs(a.height-b.height)>1 or abs(a.width-b.width)>1:
            continue
        l,r = ink(pt, out)
        cy += out[0][0]-part[0][0]
        def match(s):
            candidates = [t for t in shapes_pt if abs(t.width-s.width)<.1 and abs(t.height-s.height)<.1]
            return min(candidates,key=lambda t:abs(t.x0-s.x0)+abs((t.y0+t.y1)/2-cy))
        c,d = match(a),match(b)
        pads.append(dict(uid=u["uid"], en=[round(left-a.x1,2),round(b.x0-right,2)],
                         pt=[round(l-c.x1,2),round(d.x0-r,2)],
                         shapes=[shapes_en.index(a),shapes_en.index(b)],
                         text_dx=[round(l-left,3),round(r-right,3)],text_dy=round(out[0][0]-part[0][0],3)))
    centers = []
    mid = en.rect.width / 2
    vlines, _ = render._page_grid_lines(en)
    # unidades completas da página (eixo de coluna)
    page_units = [b[0] for b in bands]
    for u, part, out in bands:
        if not out:
            continue
        box = [{"x0": min(p[1] for p in part), "x1": max(p[2] for p in part),
                "size": max(l.get("size") or 0 for l in u["lines"])}]
        on_page = render.page_centered(box, en.rect.width)
        col_ax = render.column_center_axis(u, page_units, en.rect.width)
        box_w = box[0]["x1"] - box[0]["x0"]
        en_cx = statistics.mean((l[1] + l[2]) / 2 for l in part)
        pt_cx = statistics.mean((p[1] + p[2]) / 2 for p in out)
        vl, vr = render._enclosing_vcell(u["lines"][0], vlines, en.rect.width) if u.get("lines") else (None, None)
        cell_ax = (vl + vr) / 2 if (vl is not None and vr is not None) else None
        if cell_ax is not None:
            en_x0 = min(l[1] for l in part)
            en_x1 = max(l[2] for l in part)
            if u.get("align") != "center" and (en_x0 - vl) < 6.0 and (vr - en_x1) > (en_x0 - vl) + 6.0:
                continue
        centered = (u.get("align") == "center" or col_ax is not None or (
            on_page and box_w > en.rect.width * 0.4 and abs(en_cx - mid) <= 18))
        if not centered or render.shaped_block(u) or render.dual_band_headers(u):
            continue
        if abs(min(p[1] for p in out) - min(l[1] for l in part)) < 2.5 and col_ax is None:
            continue
        if cell_ax is not None:
            axis = cell_ax
            if abs(en_cx - axis) >= 4.5:
                axis = en_cx
        elif abs(en_cx - mid) <= 8:
            axis = mid
        else:
            axis = col_ax if col_ax is not None else en_cx
            if abs(en_cx - axis) >= 4.5:
                axis = en_cx
        centers.append(dict(uid=u["uid"], en_cx=round(en_cx, 2), pt_cx=round(pt_cx, 2),
                            axis=round(axis, 2), drift=round(abs(pt_cx - axis), 2)))
    art_diffs = page_art_diffs(en, pt, units, tr)
    return pairs, pads, centers, col_holes, shrinks, ragged_just, art_diffs


def scan(first, last, path, full_pdf=False):
    result = {}
    with pdf.open(render.SRC) as src, pdf.open(path) as out:
        if not full_pdf and len(out) == last - first + 1:
            offset = first
        elif len(out) == len(src) or (full_pdf and len(out) >= last):
            offset = 1
        else:
            raise ValueError("OUTPUT.pdf must contain FIRST..LAST or match full source_pdf page count (use --full-pdf for 1-based indexing)")
        for n in range(first, last + 1):
            us = json.loads((Path(render.W)/f"data/p{n:03}.json").read_text(encoding="utf-8"))
            tr = render.load_trans(n)
            pw = src[n-1].rect.width
            pairs, pads, centers, col_holes, shrinks, ragged_just, art_diffs = audit_page(src[n-1], out[n-offset], render.split_units(us, tr, page_w=pw), tr)
            result[n] = dict(pairs=pairs, pads=pads, centers=centers, col_holes=col_holes, shrinks=shrinks, ragged_just=ragged_just, art_diffs=art_diffs)
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("first",type=int); cli.add_argument("last",type=int); cli.add_argument("pdf")
    cli.add_argument("--all",action="store_true"); cli.add_argument("--json",type=Path)
    cli.add_argument("--strict",action="store_true",help="also fail on surplus before immovable table cells")
    cli.add_argument("--full-pdf",action="store_true",help="index OUTPUT.pdf 1-based (full assembled PDF)")
    args = cli.parse_args()
    result = scan(args.first, args.last, args.pdf, full_pdf=args.full_pdf)
    bad = 0
    for n,page in result.items():
        print(f'p{n:03}: {len(page["pairs"])} pairs, {len(page["pads"])} framed units')
        for k in page["pairs"]:
            overflow = k["pt"]-k["en"] >= .5*k["pitch"]-.1
            pushed = k.get("b_shift", 0) >= .4*k["pitch"]-.1
            framed_edge = k["en"]<=3*k["pitch"] and any(p["uid"] in (k["a"],k["b"]) for p in page["pads"])
            bad += overflow and pushed and (k["flow"] or framed_edge) and (args.strict or not k["fixed_grid"])
            if args.all or (overflow and pushed):
                print("  gap",k)
            elif (not k["fixed_grid"] and k["en"] <= 4.5 * k["pitch"]
                  and k["pt"] - k["en"] >= 1.8 * k["pitch"]):
                print("  hole", dict(a=k["a"], b=k["b"], en=k["en"], pt=k["pt"],
                                     extra=round(k["pt"] - k["en"], 2), pitch=k["pitch"]))
        for k in page["pads"]:
            bad += max(abs(x-y) for x,y in zip(k["en"],k["pt"]))>8
            print("  pad",k)
        for k in page.get("centers", ()):
            bad += k["drift"] > 6
            if args.all or k["drift"] > 6:
                print("  center", k)
        for k in page.get("col_holes", ()):
            if k["en_lines"] >= 2:
                bad += 1
            print("  col_hole", k)
        for k in page.get("shrinks", ()):
            print("  shrink", k)
        for k in page.get("ragged_just", ()):
            print("  ragged_just", k)
        for k in page.get("art_diffs", ()):
            bad += 1
            print("  art_diff", k)
    if args.json:
        args.json.write_text(json.dumps(result,indent=2),encoding="utf-8")
    raise SystemExit(1 if bad else 0)
