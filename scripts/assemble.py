"""Monta o PDF final. Uso: assemble.py SAIDA.pdf [--de N --ate M] [--frente frente.pdf]
Renderiza as páginas N..M (padrão: 'pages' do project.json) e, se houver, põe na frente um PDF
de páginas diagramadas à parte (capa, créditos, sumário).
O miolo intermediário fica em arquivo temporário e é apagado ao terminar."""
import sys, os, subprocess, argparse, tempfile, pymupdf
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from conf import C, W

ap = argparse.ArgumentParser()
ap.add_argument("out")
ap.add_argument("--de", type=int)
ap.add_argument("--ate", type=int)
ap.add_argument("--frente")
ap.add_argument("--titulo", default=C.get("output_title"))
a = ap.parse_args()

pg = C.get("pages", [1, 1])
de = a.de or pg[0]
ate = a.ate or pg[1]
render = os.path.join(os.path.dirname(os.path.abspath(__file__)), "render.py")
# Sem -I: no Windows o modo isolado esconde site-packages do usuário (pymupdf etc.).
env = dict(os.environ, BOOK_PROJECT=W, PYTHONUTF8="1", PYTHONIOENCODING="utf-8")

os.makedirs(os.path.dirname(os.path.abspath(a.out)) or ".", exist_ok=True)
fd, body = tempfile.mkstemp(prefix="faithful-pdf-body-", suffix=".pdf", dir=W)
os.close(fd)
try:
    r = subprocess.run([sys.executable, render, str(de), str(ate), body],
                       capture_output=True, text=True, env=env)
    open(os.path.join(W, "relatorio.txt"), "w", encoding="utf-8").write((r.stdout or "") + (r.stderr or ""))
    if r.returncode:
        sys.exit(r.stderr or r.stdout or f"render falhou com código {r.returncode}")
    front = a.frente or C.get("front_pdf")
    doc = pymupdf.open(body)
    try:
        if front:
            front_doc = pymupdf.open(front)
            try:
                doc.insert_pdf(front_doc, start_at=0)
            finally:
                front_doc.close()
        if a.titulo:
            doc.set_metadata({"title": a.titulo})
        doc.save(a.out, garbage=3, deflate=True)
        print(len(doc), "páginas; relatório em relatorio.txt")
    finally:
        doc.close()
finally:
    try:
        os.remove(body)
    except OSError:
        pass
    # limpa miolo antigo de versões anteriores da skill
    legacy = os.path.join(W, "body.pdf")
    if os.path.isfile(legacy):
        try:
            os.remove(legacy)
        except OSError:
            pass
