"""Revisão visual. Uso:
  sheets.py PDF folha  [COLUNAS LINHAS DPI]   -> folhas de miniaturas qa/folhaNN.png
  sheets.py PDF zoom PAGINA x0 y0 x1 y1 [DPI] -> recorte ampliado qa/zoom_pNNN.png (página 1-based do PDF)"""
import sys, os, pymupdf
pdf, mode = sys.argv[1], sys.argv[2]
d = pymupdf.open(pdf); os.makedirs("qa", exist_ok=True)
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
