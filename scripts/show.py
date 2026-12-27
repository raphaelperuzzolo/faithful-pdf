"""Lista as unidades extraídas para tradução. Uso: show.py PRIMEIRA ULTIMA [--pendentes] [--export-source]
--pendentes mostra só as unidades ainda sem tradução em trans/pNNN.txt.
--export-source grava todas as unidades de cada página em source/pNNN.txt."""
import json, sys, os, re
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from conf import DATA, TRANS, SOURCE

a, b = int(sys.argv[1]), int(sys.argv[2])
only = "--pendentes" in sys.argv
export_source = "--export-source" in sys.argv

if export_source:
    os.makedirs(SOURCE, exist_ok=True)
    written = 0
    for p in range(a, b + 1):
        f = f"{DATA}/p{p:03d}.json"
        if not os.path.exists(f):
            continue
        units = json.load(open(f, encoding="utf-8"))
        if not units:
            continue
        with open(os.path.join(SOURCE, f"p{p:03d}.txt"), "w", encoding="utf-8") as sf:
            sf.write("".join(f'{u["uid"]}: {u["text"]}\n' for u in units))
        written += 1
    print(f"{written} arquivo(s) gravado(s) em {SOURCE}")
else:
    for p in range(a, b + 1):
        f = f"{DATA}/p{p:03d}.json"
        if not os.path.exists(f):
            continue
        done = set()
        tf = f"{TRANS}/p{p:03d}.txt"
        if os.path.exists(tf):
            done = {m.group(1) for m in re.finditer(r"^(p\d{3}u\d{3})", open(tf, encoding="utf-8").read(), re.M)}
        print(f"#### {p}")
        for u in json.load(open(f, encoding="utf-8")):
            if only and (u["uid"] in done or re.fullmatch(r"[\d\s+–—/.,()-]*", u["text"])):
                continue
            print(f'{u["uid"]}: {u["text"]}')
