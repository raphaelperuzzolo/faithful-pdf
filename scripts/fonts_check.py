"""Inventário de fontes do PDF original e verificação do mapeamento do project.json.
Uso: fonts_check.py [PRIMEIRA ULTIMA]"""
import sys, os, collections, pymupdf
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from conf import SRC, FD, FONTMAP, DEFAULT_FONT, KEEP
d = pymupdf.open(SRC)
a, b = (int(sys.argv[1]), int(sys.argv[2])) if len(sys.argv) > 2 else (1, len(d))
cnt = collections.Counter()
for p in range(a - 1, b):
    for bl in d[p].get_text("dict")["blocks"]:
        for l in bl.get("lines", []):
            for s in l["spans"]:
                if s["text"].strip(): cnt[s["font"].split("+")[-1]] += len(s["text"])
files = set(os.listdir(FD)) if os.path.isdir(FD) else set()
print(f"{'fonte no PDF':40} {'caracteres':>10}  arquivo mapeado")
for f, n in cnt.most_common():
    m = next((fl for pre, fl in FONTMAP if f.startswith(pre)), None)
    st = "MANTIDA (não traduz)" if f.startswith(KEEP) else (m or f"(padrão) {DEFAULT_FONT}")
    ok = "" if f.startswith(KEEP) or (m or DEFAULT_FONT) in files else "  <-- ARQUIVO AUSENTE"
    print(f"{f:40} {n:>10}  {st}{ok}")
