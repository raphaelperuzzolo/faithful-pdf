"""Parser do glossario.md do projeto.

Tabelas Markdown com colunas EN/PT (nomes flexíveis). Notas podem marcar
procedência e formas rejeitadas:

  | Woodmen | Homens da Floresta | oficial; não usar: Homens da Mata |
  | Endurance | Resistência | fonte: glossário TOR |

Hierarquia sugerida (maior manda): oficial > glossário do projeto > SRD/aberto > fórum.
"""
from __future__ import annotations

import os
import re

_SEP = re.compile(r"\s*\|\s*")
_REJECT = re.compile(
    r"(?:não\s+usar|nao\s+usar|rejeitad[oa]s?|evitar|proibid[oa])\s*:\s*(.+)",
    re.I,
)
_SOURCE = re.compile(
    r"(?:fonte|procedência|procedencia|origem)\s*:\s*([^;|]+)",
    re.I,
)
_RANK = {
    "oficial": 100,
    "edição": 100,
    "edicao": 100,
    "livro": 90,
    "projeto": 80,
    "glossário": 80,
    "glossario": 80,
    "srd": 50,
    "aberto": 50,
    "fórum": 20,
    "forum": 20,
    "pista": 10,
}


def _cells(line: str) -> list[str]:
    line = line.strip()
    if not line.startswith("|"):
        return []
    parts = _SEP.split(line.strip("|"))
    return [p.strip() for p in parts]


def _is_sep(cells: list[str]) -> bool:
    return bool(cells) and all(re.fullmatch(r":?-{3,}:?", c or "") for c in cells)


def _col_map(header: list[str]) -> tuple[int | None, int | None, int | None]:
    en = pt = note = None
    for i, h in enumerate(header):
        key = h.casefold()
        if en is None and any(x in key for x in ("original", "inglês", "ingles", "en", "english", "termo")):
            en = i
        elif pt is None and any(x in key for x in ("tradução", "traducao", "português", "portugues", "pt", "destino")):
            pt = i
        elif note is None and any(x in key for x in ("nota", "observ", "atributo", "fonte", "proced")):
            note = i
    if en is None and len(header) >= 1:
        en = 0
    if pt is None and len(header) >= 2:
        pt = 1
    if note is None and len(header) >= 3:
        note = 2
    return en, pt, note


def _rank(note: str) -> int:
    low = (note or "").casefold()
    best = 70  # glossário do projeto, padrão
    for word, score in _RANK.items():
        if word in low:
            best = max(best, score)
    return best


def parse_glossary(text: str) -> list[dict]:
    """Devolve entradas {en, pt, note, rejected[], source, rank}."""
    lines = text.splitlines()
    entries: list[dict] = []
    i = 0
    while i < len(lines):
        cells = _cells(lines[i])
        if len(cells) < 2:
            i += 1
            continue
        nxt = _cells(lines[i + 1]) if i + 1 < len(lines) else []
        if not _is_sep(nxt):
            i += 1
            continue
        en_i, pt_i, note_i = _col_map(cells)
        i += 2
        while i < len(lines):
            row = _cells(lines[i])
            if len(row) < 2 or _is_sep(row):
                break
            en = row[en_i] if en_i is not None and en_i < len(row) else ""
            pt = row[pt_i] if pt_i is not None and pt_i < len(row) else ""
            note = row[note_i] if note_i is not None and note_i < len(row) else ""
            i += 1
            if not en or not pt or en.startswith("---"):
                continue
            rejected = []
            m = _REJECT.search(note)
            if m:
                rejected = [x.strip() for x in re.split(r"[,;/]|(?:\s+e\s+)", m.group(1)) if x.strip()]
            src_m = _SOURCE.search(note)
            entries.append({
                "en": en.strip(),
                "pt": pt.strip(),
                "note": note.strip(),
                "rejected": rejected,
                "source": (src_m.group(1).strip() if src_m else ""),
                "rank": _rank(note),
            })
        continue
    return entries


def load_glossary(path: str) -> list[dict]:
    if not os.path.isfile(path):
        return []
    return parse_glossary(open(path, encoding="utf-8").read())


def resolve_conflicts(entries: list[dict]) -> tuple[dict[str, dict], list[dict]]:
    """Uma forma PT por EN (casefold). Maior rank vence; empate com PT diferente = conflito."""
    winners: dict[str, dict] = {}
    conflicts = []
    for e in entries:
        key = e["en"].casefold()
        cur = winners.get(key)
        if cur is None:
            winners[key] = e
            continue
        if cur["pt"].casefold() == e["pt"].casefold():
            if e["rank"] > cur["rank"]:
                winners[key] = e
            continue
        if e["rank"] > cur["rank"]:
            conflicts.append({"en": e["en"], "keep": e["pt"], "drop": cur["pt"],
                              "reason": f"rank {e['rank']} > {cur['rank']}"})
            winners[key] = e
        elif e["rank"] < cur["rank"]:
            conflicts.append({"en": e["en"], "keep": cur["pt"], "drop": e["pt"],
                              "reason": f"rank {cur['rank']} > {e['rank']}"})
        else:
            conflicts.append({"en": e["en"], "keep": cur["pt"], "drop": e["pt"],
                              "reason": "mesmo rank, formas diferentes — revise o glossário"})
    return winners, conflicts
