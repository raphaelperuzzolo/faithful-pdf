"""Conferência da TRADUÇÃO (texto), não do layout.

audit_flow.py  → “a tipografia/posição ficou fiel?”
audit_trans.py → “o texto traduzido respeita o glossário e não perdeu número?”

Uso (na pasta do livro ou com BOOK_PROJECT):
  python scripts/audit_trans.py PRIMEIRA ULTIMA
  python scripts/audit_trans.py 1 23 --json .work/audit-trans.json

O que ele procura, página a página, em trans/ vs data/ + glossario.md:
  - conflito     glossário com duas PT para o mesmo EN
  - en_sobrando  termo do glossário ainda em inglês na tradução
  - forma_errada tradução usou variante marcada como “não usar: …”
  - falta_pt     original tinha o termo EN e a PT oficial não apareceu
  - numero       número/dado do original sumiu na tradução
  - pendente     unidade traduzível sem linha em trans/

Corrigir: editar trans/pNNN.txt (ou o glossário) e rodar de novo.
Não chama IA e não mexe no PDF.
"""
from __future__ import annotations

import argparse
import functools
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from conf import DATA, TRANS, W, KEEP
from glossary import load_glossary, resolve_conflicts

TAG = re.compile(r"<[^>]+>|\[\[icon:\d+\]\]")
NUM = re.compile(r"[+]?\d+(?:[.,]\d+)?|[–—-]\d+")
TRANS_LINE = re.compile(r"^(p\d{3}u\d{3})(?:#\d+(?:-\d+)?)?:\s*(.*)$")
WORDY = re.compile(r"[\d\s+–—/.,()\-]*$")


def strip_markup(s: str) -> str:
    return TAG.sub("", s or "")


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", strip_markup(s)).strip()


@functools.lru_cache(maxsize=None)
def word_re(term: str) -> re.Pattern:
    # limites que respeitam hífen/apostrofo dentro do termo
    esc = re.escape(term)
    return re.compile(rf"(?<![\wÁÉÍÓÚÂÊÔÃÕÀÜáéíóúâêôãõàü]){esc}(?![\wÁÉÍÓÚÂÊÔÃÕÀÜáéíóúâêôãõàü])", re.I)


def numbers(s: str) -> list[str]:
    return NUM.findall(strip_markup(s))


def load_trans(page: int) -> dict[str, str]:
    path = os.path.join(TRANS, f"p{page:03d}.txt")
    out: dict[str, str] = {}
    if not os.path.isfile(path):
        return out
    for line in open(path, encoding="utf-8"):
        m = TRANS_LINE.match(line.rstrip("\n"))
        if not m:
            continue
        uid, text = m.group(1), m.group(2)
        out[uid] = out[uid] + "\n" + text if uid in out else text
    return out


def load_units(page: int) -> list[dict]:
    path = os.path.join(DATA, f"p{page:03d}.json")
    if not os.path.isfile(path):
        return []
    return json.load(open(path, encoding="utf-8"))


def skip_unit(u: dict) -> bool:
    text = u.get("text", "")
    if WORDY.fullmatch(text or ""):
        return True
    font = (u.get("key") or u.get("font") or "").split("|")[0]
    return any(font.startswith(k) for k in KEEP)


def issue(kind, page, uid, detail, **extra):
    row = {"kind": kind, "page": page, "uid": uid, "detail": detail}
    row.update(extra)
    return row


def audit_pages(a: int, b: int, glossary_path: str | None = None) -> dict:
    gloss_path = glossary_path or os.path.join(W, "glossario.md")
    entries = load_glossary(gloss_path)
    winners, conflicts = resolve_conflicts(entries)
    issues = []
    for c in conflicts:
        issues.append(issue(
            "conflito", None, None,
            f'«{c["en"]}» → manter "{c["keep"]}", dropar "{c["drop"]}" ({c["reason"]})',
            en=c["en"], keep=c["keep"], drop=c["drop"],
        ))

    terms = sorted(winners.values(), key=lambda e: -len(e["en"]))
    pages_ok = 0
    units_checked = 0

    for page in range(a, b + 1):
        units = load_units(page)
        if not units:
            continue
        pages_ok += 1
        tr = load_trans(page)
        for u in units:
            uid = u["uid"]
            src = u.get("text", "")
            if skip_unit(u):
                continue
            if uid not in tr:
                issues.append(issue("pendente", page, uid, f"sem tradução: {src[:80]}"))
                continue
            dst = tr[uid]
            units_checked += 1
            src_n, dst_n = norm(src), norm(dst)
            src_check, dst_check = src_n, dst_n
            for pe in terms:
                if pe["pt"].casefold() == pe["en"].casefold() and " " in pe["en"].strip():
                    pat = word_re(pe["en"])
                    if pat.search(src_check):
                        src_check = pat.sub(" ", src_check)
                    if pat.search(dst_check):
                        dst_check = pat.sub(" ", dst_check)
            src_cf = src_check.casefold()

            for e in terms:
                en, pt = e["en"], e["pt"]
                if len(en) < 3 or en.casefold() not in src_cf:
                    continue
                if not word_re(en).search(src_check):
                    continue
                en_in_dst = bool(word_re(en).search(dst_check))
                pt_in_dst = bool(word_re(pt).search(dst_n)) if pt.casefold() != en.casefold() else True
                # EN ainda visível e PT oficial diferente
                if en_in_dst and pt.casefold() != en.casefold():
                    issues.append(issue(
                        "en_sobrando", page, uid,
                        f'glossário pede “{pt}”; ainda aparece “{en}”',
                        en=en, pt=pt,
                    ))
                elif (
                    not pt_in_dst
                    and not en_in_dst
                    and pt.casefold() != en.casefold()
                    and (" " in en.strip() or len(en) >= 8)
                ):
                    # só termos longos/compostos: "Tall"→"altos" geraria falso positivo
                    issues.append(issue(
                        "falta_pt", page, uid,
                        f'original tinha “{en}”; faltou “{pt}” na tradução',
                        en=en, pt=pt,
                    ))
                for bad in e.get("rejected") or []:
                    if len(bad) >= 3 and word_re(bad).search(dst_n):
                        dst_bad = dst_n
                        for oe in terms:
                            opt = oe["pt"]
                            if len(opt) > len(bad) and word_re(bad).search(opt):
                                dst_bad = word_re(opt).sub(" ", dst_bad)
                        if word_re(bad).search(dst_bad):
                            issues.append(issue(
                                "forma_errada", page, uid,
                                f'não usar “{bad}”; glossário manda “{pt}”',
                                en=en, pt=pt, rejected=bad,
                            ))

            src_nums = numbers(src)
            dst_nums = numbers(dst)
            # Duplicate source rows can be extraction-layer duplicates (the TOC
            # had Threadborn twice at identical geometry, and its duplicate was
            # deliberately removed from PT). Only collapse them when the
            # translation has fewer line fragments than the original.
            source_rows = [l.get("raw", "").strip() for l in u.get("lines") or []]
            source_rows = [row for row in source_rows if row]
            if (len(source_rows) > len(dst.splitlines())
                    and len(set(source_rows)) < len(source_rows)):
                src_nums = numbers(" ".join(dict.fromkeys(source_rows)))
            # só cobra números “de regra” (presença); ordem pode mudar na frase
            missing = []
            dst_bag = list(dst_nums)
            for n in src_nums:
                alts = [n, n.replace("–", "-").replace("—", "-")]
                if "," in n and "." not in n:
                    alts.append(n.replace(",", "."))
                if "." in n and "," not in n:
                    alts.append(n.replace(".", ","))
                found = next((a for a in alts if a in dst_bag), None)
                if found is not None:
                    dst_bag.remove(found)
                else:
                    # Some dense tables have adjacent cells without a separator
                    # in the extracted source (e.g. "Construct13508" = CR 13,
                    # page 508). Accept a split only when that glued token is
                    # present in the source and both numeric parts are in PT.
                    attached = re.search(rf"[A-Za-z]{re.escape(n)}(?!\d)", src_n)
                    split = next((i for i in range(1, len(n) - 2)
                                  if n[:i] in dst_bag and n[i:] in dst_bag), None) if attached else None
                    if split is not None:
                        dst_bag.remove(n[:split])
                        dst_bag.remove(n[split:])
                    else:
                        missing.append(n)
            if missing:
                issues.append(issue(
                    "numero", page, uid,
                    f"números do original ausentes na PT: {', '.join(missing)}",
                    missing=missing,
                ))

    summary = {}
    for it in issues:
        summary[it["kind"]] = summary.get(it["kind"], 0) + 1
    return {
        "glossary": gloss_path,
        "entries": len(entries),
        "pages": pages_ok,
        "units": units_checked,
        "summary": summary,
        "issues": issues,
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("primeira", type=int)
    ap.add_argument("ultima", type=int)
    ap.add_argument("--json", dest="json_out")
    ap.add_argument("--glossario", help="caminho alternativo do glossario.md")
    args = ap.parse_args()
    report = audit_pages(args.primeira, args.ultima, args.glossario)

    print(f"glossário: {report['glossary']} ({report['entries']} entradas)")
    print(f"páginas {args.primeira}–{args.ultima}: {report['units']} unidades traduzidas conferidas")
    HARD = {"conflito", "en_sobrando", "forma_errada", "numero"}
    if not report["summary"]:
        print("OK — nenhum problema de tradução encontrado.")
    else:
        print("resumo:", ", ".join(f"{k}={v}" for k, v in sorted(report["summary"].items())))
        print()
        for it in report["issues"]:
            loc = f"p{it['page']:03d}" if it["page"] else "glossário"
            uid = it["uid"] or "-"
            tag = "ERRO" if it["kind"] in HARD else "aviso"
            print(f"{tag} [{it['kind']}] {loc} {uid}: {it['detail']}")

    if args.json_out:
        os.makedirs(os.path.dirname(os.path.abspath(args.json_out)) or ".", exist_ok=True)
        json.dump(report, open(args.json_out, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
        print(f"\nJSON → {args.json_out}")

    # exit 1 só em erro duro; falta_pt/pendente são avisos
    hard = sum(v for k, v in report["summary"].items() if k in HARD)
    sys.exit(1 if hard else 0)


if __name__ == "__main__":
    main()
