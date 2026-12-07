"""Lista as unidades extraídas para tradução. Uso: show.py PRIMEIRA ULTIMA [--pendentes]
--pendentes mostra só as unidades ainda sem tradução em trans/pNNN.txt."""
import json, sys, os, re
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from conf import DATA, TRANS
a, b = int(sys.argv[1]), int(sys.argv[2]); only = "--pendentes" in sys.argv
for p in range(a, b + 1):
    f = f"{DATA}/p{p:03d}.json"
    if not os.path.exists(f): continue
    done = set()
    tf = f"{TRANS}/p{p:03d}.txt"
    if os.path.exists(tf):
        done = {m.group(1) for m in re.finditer(r"^(p\d{3}u\d{3})", open(tf, encoding="utf-8").read(), re.M)}
    print(f"#### {p}")
    for u in json.load(open(f, encoding="utf-8")):
        if only and (u["uid"] in done or re.fullmatch(r"[\d\s+–—/.,()-]*", u["text"])): continue
        print(f'{u["uid"]}: {u["text"]}')
