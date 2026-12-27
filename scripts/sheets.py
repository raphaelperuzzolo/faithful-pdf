"""Revisão visual. Uso:
  sheets.py PDF folha  [COLUNAS LINHAS DPI]   -> folhas de miniaturas qa/folhaNN.png
  sheets.py PDF zoom PAGINA x0 y0 x1 y1 [DPI] -> recorte ampliado qa/zoom_pNNN.png (página 1-based do PDF)
  sheets.py PDF compare FIRST [LAST] [--dpi 150] [--out DIR] [--lado-a-lado] [--en-pdf EN.pdf]
    -> pares en_pNNN.png / pt_pNNN.png (ou cmp_pNNN.png lado a lado com --lado-a-lado)
  sheets.py PDF diff FIRST [LAST] [--dpi 150] [--zoom-dpi 250] [--out DIR] [--en-pdf EN.pdf]
    -> verifica vetores, imagens internas, /Group e pixels fora de texto; salva diff_pNNN.png e diff_crop_*.png
  sheets.py PDF tables FIRST [LAST] [--dpi 250] [--out DIR] [--en-pdf EN.pdf]
    -> detecta grades/tabelas e salva recortes lado a lado EN vs PT em tbl_pNNN_NN.png"""
import argparse, json, sys, os
from collections import Counter
import pymupdf


def _resolve_en_and_offset(pdf_path, first, last, en_pdf):
    if en_pdf:
        en_path = en_pdf
    else:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from conf import SRC
        en_path = SRC
    en_doc = pymupdf.open(en_path)
    pt_doc = pymupdf.open(pdf_path)
    if not (1 <= first <= last <= len(en_doc)):
        en_doc.close(); pt_doc.close()
        sys.exit(f"Intervalo inválido {first}..{last} para PDF EN com {len(en_doc)} página(s)")
    if len(pt_doc) == last - first + 1:
        offset = first
    elif len(pt_doc) >= last:
        offset = 1
    else:
        n_pt = len(pt_doc)
        en_doc.close(); pt_doc.close()
        sys.exit(
            f"PDF PT tem {n_pt} página(s); esperado {last - first + 1} "
            f"(recorte {first}..{last}) ou >= {last} (PDF completo)"
        )
    return en_doc, pt_doc, offset


def _save_sbs(en_doc, en_idx, pt_doc, pt_idx, clip, dpi, out_path):
    gap = 8
    w = clip.width * 2 + gap
    h = clip.height
    cmp_doc = pymupdf.open()
    try:
        pg = cmp_doc.new_page(width=w, height=h)
        pg.draw_rect(pymupdf.Rect(0, 0, w, h), color=None, fill=(1, 1, 1))
        pg.show_pdf_page(pymupdf.Rect(0, 0, clip.width, h), en_doc, en_idx, clip=clip)
        pg.draw_line(
            pymupdf.Point(clip.width + gap / 2, 0),
            pymupdf.Point(clip.width + gap / 2, h),
            color=(0.6, 0.6, 0.6),
            width=1,
        )
        pg.show_pdf_page(pymupdf.Rect(clip.width + gap, 0, w, h), pt_doc, pt_idx, clip=clip)
        pg.get_pixmap(dpi=dpi).save(out_path)
    finally:
        cmp_doc.close()


def _detect_tables(page):
    pr = page.rect
    segs = []
    for d in page.get_drawings():
        r = d["rect"]
        if not (r + (-0.5, -0.5, 0.5, 0.5)).intersects(pr):
            continue
        if r.width > pr.width - 20 and r.height > pr.height - 20:
            continue
        for it in d["items"]:
            if it[0] == "l":
                p1, p2 = it[1], it[2]
                dx, dy = abs(p1.x - p2.x), abs(p1.y - p2.y)
                if (dy <= 1.5 and dx >= 8) or (dx <= 1.5 and dy >= 8):
                    segs.append((min(p1.x, p2.x), min(p1.y, p2.y), max(p1.x, p2.x), max(p1.y, p2.y)))
            elif it[0] == "re":
                rr = it[1]
                if not (rr + (-0.5, -0.5, 0.5, 0.5)).intersects(pr) or (rr.width > pr.width - 20 and rr.height > pr.height - 20):
                    continue
                if rr.width >= 15 and rr.height >= 12:
                    segs.extend([
                        (rr.x0, rr.y0, rr.x1, rr.y0),
                        (rr.x0, rr.y1, rr.x1, rr.y1),
                        (rr.x0, rr.y0, rr.x0, rr.y1),
                        (rr.x1, rr.y0, rr.x1, rr.y1),
                    ])
    n = len(segs)
    if n < 4:
        return []
    parent = list(range(n))

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[ra] = rb

    pad = 4.0
    exp = [(s[0] - pad, s[1] - pad, s[2] + pad, s[3] + pad) for s in segs]
    order = sorted(range(n), key=lambda i: exp[i][0])
    for ii in range(n):
        i = order[ii]
        ex0, ey0, ex1, ey1 = exp[i]
        for jj in range(ii + 1, n):
            j = order[jj]
            fx0, fy0, fx1, fy1 = exp[j]
            if fx0 > ex1:
                break
            if ey0 <= fy1 and fy0 <= ey1:
                union(i, j)
    comps = {}
    for i in range(n):
        comps.setdefault(find(i), []).append(segs[i])
    boxes = []
    for cl in comps.values():
        if len(cl) < 4:
            continue
        bx0 = min(s[0] for s in cl)
        by0 = min(s[1] for s in cl)
        bx1 = max(s[2] for s in cl)
        by1 = max(s[3] for s in cl)
        if bx1 - bx0 >= 50 and by1 - by0 >= 35:
            cb = pymupdf.Rect(bx0 - 10, by0 - 10, bx1 + 10, by1 + 10) & pr
            if not cb.is_empty:
                boxes.append(cb)
    boxes.sort(key=lambda b: (round(b.y0 / 40), b.x0))
    return boxes


def _mask_text_boxes(mask, page, scale, pad_pt=3.0):
    h, w = mask.shape
    for b in page.get_text("dict")["blocks"]:
        for ln in b.get("lines", ()):
            for sp in ln.get("spans", ()):
                if not sp.get("text", "").strip():
                    continue
                x0, y0, x1, y1 = sp["bbox"]
                ix0 = max(0, int((x0 - pad_pt) * scale))
                iy0 = max(0, int((y0 - pad_pt) * scale))
                ix1 = min(w, int((x1 + pad_pt) * scale) + 1)
                iy1 = min(h, int((y1 + pad_pt) * scale) + 1)
                if ix1 > ix0 and iy1 > iy0:
                    mask[iy0:iy1, ix0:ix1] = True


def _diff_regions(diff_mask, scale, page_rect, max_crops=4):
    import numpy as np
    ys, xs = np.where(diff_mask)
    if len(xs) == 0:
        return []
    # Agrupa pixels em células de ~18 pt para formar caixas sem depender de scipy.
    cell = max(8, int(round(18 * scale)))
    gy = ys // cell
    gx = xs // cell
    cells = sorted(set(zip(gy.tolist(), gx.tolist())))
    cset = set(cells)
    seen = set()
    clusters = []
    for c in cells:
        if c in seen:
            continue
        stack = [c]
        seen.add(c)
        pts = []
        while stack:
            cy, cx = stack.pop()
            pts.append((cy, cx))
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    nb = (cy + dy, cx + dx)
                    if nb in cset and nb not in seen:
                        seen.add(nb)
                        stack.append(nb)
        cy0 = min(p[0] for p in pts) * cell / scale
        cx0 = min(p[1] for p in pts) * cell / scale
        cy1 = (max(p[0] for p in pts) + 1) * cell / scale
        cx1 = (max(p[1] for p in pts) + 1) * cell / scale
        r = (pymupdf.Rect(cx0, cy0, cx1, cy1) + (-12, -12, 12, 12)) & page_rect
        cnt = int(diff_mask[int(r.y0 * scale):int(r.y1 * scale) + 1, int(r.x0 * scale):int(r.x1 * scale) + 1].sum())
        clusters.append((cnt, r))
    clusters.sort(key=lambda t: t[0], reverse=True)
    return [r for _, r in clusters[:max_crops]]


pdf, mode = sys.argv[1], sys.argv[2]
if mode == "compare":
    ap = argparse.ArgumentParser(prog=f"{os.path.basename(sys.argv[0])} PDF compare")
    ap.add_argument("first", type=int)
    ap.add_argument("last", type=int, nargs="?", default=None)
    ap.add_argument("--dpi", type=int, default=150)
    ap.add_argument("--out", default="qa")
    ap.add_argument("--lado-a-lado", "--sbs", dest="lado_a_lado", action="store_true")
    ap.add_argument("--en-pdf", default=None)
    args = ap.parse_args(sys.argv[3:])
    last = args.last if args.last is not None else args.first
    en_doc, pt_doc, offset = _resolve_en_and_offset(pdf, args.first, last, args.en_pdf)
    try:
        os.makedirs(args.out, exist_ok=True)
        for p in range(args.first, last + 1):
            en_p = en_doc[p - 1]
            pt_p = pt_doc[p - offset]
            if args.lado_a_lado:
                f = os.path.join(args.out, f"cmp_p{p:03d}.png")
                _save_sbs(en_doc, p - 1, pt_doc, p - offset, en_p.rect, args.dpi, f)
                print(f)
            else:
                fe = os.path.join(args.out, f"en_p{p:03d}.png")
                fp = os.path.join(args.out, f"pt_p{p:03d}.png")
                en_p.get_pixmap(dpi=args.dpi).save(fe)
                pt_p.get_pixmap(dpi=args.dpi).save(fp)
                print(fe)
                print(fp)
    finally:
        en_doc.close()
        pt_doc.close()
elif mode == "diff":
    import numpy as np
    from PIL import Image
    ap = argparse.ArgumentParser(prog=f"{os.path.basename(sys.argv[0])} PDF diff")
    ap.add_argument("first", type=int)
    ap.add_argument("last", type=int, nargs="?", default=None)
    ap.add_argument("--dpi", type=int, default=150)
    ap.add_argument("--zoom-dpi", dest="zoom_dpi", type=int, default=250)
    ap.add_argument("--out", default="qa")
    ap.add_argument("--en-pdf", default=None)
    args = ap.parse_args(sys.argv[3:])
    last = args.last if args.last is not None else args.first
    en_doc, pt_doc, offset = _resolve_en_and_offset(pdf, args.first, last, args.en_pdf)
    use_project = False
    af = None
    rnd = None
    if not args.en_pdf:
        try:
            sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
            import audit_flow as af
            import render as rnd
            use_project = True
        except Exception:
            use_project = False
    try:
        os.makedirs(args.out, exist_ok=True)
        bad = 0
        scale = args.dpi / 72.0
        for p in range(args.first, last + 1):
            en_p = en_doc[p - 1]
            pt_p = pt_doc[p - offset]
            en_pix = en_p.get_pixmap(dpi=args.dpi, colorspace=pymupdf.csRGB, alpha=False)
            pt_pix = pt_p.get_pixmap(dpi=args.dpi, colorspace=pymupdf.csRGB, alpha=False)
            units, tr = None, None
            if use_project:
                dp = os.path.join(rnd.W, "data", f"p{p:03d}.json")
                if os.path.isfile(dp):
                    us = json.load(open(dp, encoding="utf-8"))
                    tr = rnd.load_trans(p)
                    units = rnd.split_units(us, tr, page_w=en_p.rect.width)
            if af is not None:
                diffs = af.page_art_diffs(en_p, pt_p, units, tr)
            else:
                en_grp = en_doc.xref_get_key(en_p.xref, "Group")
                pt_grp = pt_doc.xref_get_key(pt_p.xref, "Group")
                diffs = []
                if en_grp[0] != "null" and pt_grp[0] == "null":
                    diffs.append(dict(kind="group_lost", en=en_grp[1], pt=pt_grp[1]))
            v_miss = sum(d["missing"] for d in diffs if d["kind"] == "vector_diff")
            v_add = sum(d["added"] for d in diffs if d["kind"] == "vector_diff")
            im_miss = sum(d["missing"] for d in diffs if d["kind"] == "image_diff")
            im_add = sum(d["added"] for d in diffs if d["kind"] == "image_diff")
            grp_lost = any(d["kind"] == "group_lost" for d in diffs)
            if v_miss or v_add or grp_lost:
                bad += 1

            h = min(en_pix.height, pt_pix.height)
            w = min(en_pix.width, pt_pix.width)
            en_arr = np.frombuffer(en_pix.samples, dtype=np.uint8).reshape(en_pix.height, en_pix.width, 3)[:h, :w]
            pt_arr = np.frombuffer(pt_pix.samples, dtype=np.uint8).reshape(pt_pix.height, pt_pix.width, 3)[:h, :w]
            maxd = np.max(np.abs(en_arr.astype(np.int16) - pt_arr.astype(np.int16)), axis=2)
            tmask = np.zeros((h, w), dtype=bool)
            _mask_text_boxes(tmask, en_p, scale, pad_pt=3.0)
            _mask_text_boxes(tmask, pt_p, scale, pad_pt=3.0)
            diff_mask = (maxd > 25) & (~tmask)
            nontext_px = int(diff_mask.sum())
            print(
                f"p{p:03d} vec_miss={v_miss} vec_add={v_add} "
                f"img_miss={im_miss} img_add={im_add} "
                f"group_lost={int(grp_lost)} nontext_px={nontext_px}"
            )
            if v_miss or v_add or grp_lost or nontext_px > 40:
                vis = pt_arr.copy()
                vis[diff_mask] = [255, 0, 255]
                fp = os.path.join(args.out, f"diff_p{p:03d}.png")
                Image.fromarray(vis).save(fp)
                for ci, crop in enumerate(_diff_regions(diff_mask, scale, en_p.rect, max_crops=4), 1):
                    fc = os.path.join(args.out, f"diff_crop_p{p:03d}_{ci:02d}.png")
                    _save_sbs(en_doc, p - 1, pt_doc, p - offset, crop, args.zoom_dpi, fc)
        raise SystemExit(1 if bad else 0)
    finally:
        en_doc.close()
        pt_doc.close()
elif mode == "tables":
    ap = argparse.ArgumentParser(prog=f"{os.path.basename(sys.argv[0])} PDF tables")
    ap.add_argument("first", type=int)
    ap.add_argument("last", type=int, nargs="?", default=None)
    ap.add_argument("--dpi", type=int, default=250)
    ap.add_argument("--out", default="qa")
    ap.add_argument("--en-pdf", default=None)
    args = ap.parse_args(sys.argv[3:])
    last = args.last if args.last is not None else args.first
    en_doc, pt_doc, offset = _resolve_en_and_offset(pdf, args.first, last, args.en_pdf)
    try:
        os.makedirs(args.out, exist_ok=True)
        for p in range(args.first, last + 1):
            boxes = _detect_tables(en_doc[p - 1])
            for ti, box in enumerate(boxes, 1):
                f = os.path.join(args.out, f"tbl_p{p:03d}_{ti:02d}.png")
                _save_sbs(en_doc, p - 1, pt_doc, p - offset, box, args.dpi, f)
                print(f)
    finally:
        en_doc.close()
        pt_doc.close()
else:
    d = pymupdf.open(pdf)
    os.makedirs("qa", exist_ok=True)
    if mode == "folha":
        W_, H_, dpi = (int(x) for x in (sys.argv[3:6] + ["6", "4", "55"][len(sys.argv[3:6]):]))
        per = W_ * H_
        pw, ph = d[0].rect.width / 2, d[0].rect.height / 2
        for k in range(0, len(d), per):
            out = pymupdf.open(); pg = out.new_page(width=W_ * pw, height=H_ * ph)
            for i in range(min(per, len(d) - k)):
                pg.show_pdf_page(pymupdf.Rect((i % W_) * pw, (i // W_) * ph, (i % W_ + 1) * pw, (i // W_ + 1) * ph), d, k + i)
            f = f"qa/folha{k // per:02d}.png"; pg.get_pixmap(dpi=dpi).save(f); print(f, f"pp {k+1}-{min(k+per, len(d))}")
    else:
        p = int(sys.argv[3]); r = pymupdf.Rect(*map(float, sys.argv[4:8])); dpi = int(sys.argv[8]) if len(sys.argv) > 8 else 110
        f = f"qa/zoom_p{p:03d}.png"; d[p - 1].get_pixmap(dpi=dpi, clip=r).save(f); print(f)
