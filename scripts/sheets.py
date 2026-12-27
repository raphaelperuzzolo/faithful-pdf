"""Revisão visual. Uso:
  sheets.py PDF folha  [COLUNAS LINHAS DPI]   -> folhas de miniaturas qa/folhaNN.png
  sheets.py PDF zoom PAGINA x0 y0 x1 y1 [DPI] -> recorte ampliado qa/zoom_pNNN.png (página 1-based do PDF)
  sheets.py PDF compare FIRST [LAST] [--dpi 150] [--out DIR] [--lado-a-lado] [--en-pdf EN.pdf]
    -> pares en_pNNN.png / pt_pNNN.png (ou cmp_pNNN.png lado a lado com --lado-a-lado)"""
import argparse, sys, os, pymupdf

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
    if args.en_pdf:
        en_path = args.en_pdf
    else:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from conf import SRC
        en_path = SRC
    en_doc = pymupdf.open(en_path)
    pt_doc = pymupdf.open(pdf)
    try:
        if not (1 <= args.first <= last <= len(en_doc)):
            sys.exit(f"Intervalo inválido {args.first}..{last} para PDF EN com {len(en_doc)} página(s)")
        if len(pt_doc) == last - args.first + 1:
            offset = args.first
        elif len(pt_doc) >= last:
            offset = 1
        else:
            sys.exit(
                f"PDF PT tem {len(pt_doc)} página(s); esperado {last - args.first + 1} "
                f"(recorte {args.first}..{last}) ou >= {last} (PDF completo)"
            )
        os.makedirs(args.out, exist_ok=True)
        for p in range(args.first, last + 1):
            en_p = en_doc[p - 1]
            pt_p = pt_doc[p - offset]
            if args.lado_a_lado:
                gap = 8
                w = en_p.rect.width + gap + pt_p.rect.width
                h = max(en_p.rect.height, pt_p.rect.height)
                cmp_doc = pymupdf.open()
                try:
                    pg = cmp_doc.new_page(width=w, height=h)
                    pg.draw_rect(pymupdf.Rect(0, 0, w, h), color=None, fill=(1, 1, 1))
                    pg.show_pdf_page(pymupdf.Rect(0, 0, en_p.rect.width, en_p.rect.height), en_doc, p - 1)
                    pg.draw_line(
                        pymupdf.Point(en_p.rect.width + gap / 2, 0),
                        pymupdf.Point(en_p.rect.width + gap / 2, h),
                        color=(0.6, 0.6, 0.6),
                        width=1,
                    )
                    pg.show_pdf_page(
                        pymupdf.Rect(en_p.rect.width + gap, 0, w, pt_p.rect.height),
                        pt_doc,
                        p - offset,
                    )
                    f = os.path.join(args.out, f"cmp_p{p:03d}.png")
                    pg.get_pixmap(dpi=args.dpi).save(f)
                    print(f)
                finally:
                    cmp_doc.close()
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
