# faithful-pdf

Skill e pipeline para **localização fiel de PDFs**: traduzir o texto de um livro
(RPG, manual, título ilustrado) mantendo arte, molduras, tabelas e as vagas
tipográficas do original.

## Estrutura

```
faithful-pdf/
├── SKILL.md              # skill Cursor (name: faithful-pdf)
├── scripts/              # extract, render, assemble, audit, …
├── references/           # formatos, checklist QA, exemplos
├── templates/            # project.json / glossário em branco
├── workspaces/           # um projeto por livro (gitignored)
│   └── _template/        # esqueleto para copiar
└── .work/                # temporários e gerados (gitignored)
```

| Pasta | Versionada? | Uso |
|---|---|---|
| `scripts/`, `references/`, `templates/` | sim | código e docs da skill |
| `workspaces/<livro>/` | não | PDF-fonte, fontes, `trans/`, `entrega/` |
| `.work/` | não | lotes PDF, sheets, medidas — pode apagar |

## Uso rápido

```bash
cp -r templates workspaces/meu-livro   # ou copiar _template
# preencher project.json, colocar PDF e fontes

export BOOK_PROJECT="$(pwd)/workspaces/meu-livro"
export PYTHONUTF8=1
pip install pymupdf pyphen fonttools pypdf

python scripts/extract.py 1 20 --quiet
# escrever trans/p001.txt …
# Ordem fixa por lote (também no piloto e antes da entrega):
python scripts/audit_trans.py 1 20 --json .work/audit-trans.json   # texto / glossário
python scripts/render.py 1 20 .work/piloto.pdf
python scripts/audit_flow.py 1 20 .work/piloto.pdf                 # tipografia
python scripts/assemble.py "workspaces/meu-livro/entrega/Livro - PT.pdf"
```

Fluxo completo na skill: **traduzir → audit_trans → render → audit_flow → assemble**.
Detalhes: [SKILL.md](SKILL.md) e [references/auditoria-traducao.md](references/auditoria-traducao.md).

## Requisitos

- Python 3.10+
- Fontes do livro com o mesmo nome PostScript do PDF (evita substituição no Affinity/Windows)

## Licença e direitos

O código desta skill pode ser usado e adaptado. **PDFs e fontes de terceiros não
estão neste repositório** — use apenas material que você possui e para o fim
permitido.
