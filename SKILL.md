---
name: faithful-pdf
description: >-
  Faithful PDF localization and reflow: translate books (RPG, manuals, illustrated
  titles) while keeping art, frames, tables and line slots; glossary-aware
  audit_trans before render, audit_flow after. Use when the user sends a
  selectable-text PDF and asks for diagramação fiel, tradução diagramada, reflow
  into original layout, or to continue such a project.
---

# faithful-pdf

Recria um livro em PDF em outro idioma com a mesma aparência do original: remove o
texto de origem e desenha a tradução nas **vagas** (slots) medidas, com as mesmas
fontes, cores e tamanhos. Arte fixa e fundos permanecem.

Neste documento, `$SK` é a pasta desta skill (raiz do repositório).

## Layout do repositório e workspaces

| Caminho | Commit? | Função |
|---|---|---|
| `scripts/` | sim | pipeline (`extract`, `render`, `assemble`, `audit_trans`, `audit_flow`, …) |
| `references/` | sim | formatos, checklist QA, glossários de exemplo |
| `templates/` | sim | `project.json` / glossário em branco para novos livros |
| `workspaces/<livro>/` | **não** | projeto de um livro (PDF, fontes, `trans/`, `entrega/`) |
| `.work/` | **não** | rascunhos, lotes temporários, medidas, sheets — pode apagar |

Cada livro é um **projeto** em `workspaces/<slug>/` (ou pasta externa) com
`project.json`. Scripts leem `$BOOK_PROJECT` ou o cwd:

```bash
export BOOK_PROJECT="$SK/workspaces/meu-livro"
export PYTHONUTF8=1
python "$SK/scripts/extract.py" 1 20 --quiet
```

Intermediários de render/assemble vão para tempfile ou `.work/` — nunca commitar
PDF de entrega, fontes proprietárias nem o PDF-fonte (direitos autorais).

## 1. Parâmetros do projeto

| Parâmetro | Obrigatório | O que é |
|---|---|---|
| `source_pdf` | sim | PDF original, com texto selecionável |
| `fonts_dir` | sim | pasta com .ttf/.otf das fontes do livro |
| `fontmap` | sim | lista `[prefixo no PDF, arquivo]`, do mais específico ao geral |
| `default_font` | sim | arquivo quando nenhum prefixo casa |
| `families` | sim | prefixos de família tipográfica (ex.: `"NewBaskerville"`) |
| `pages` | sim | `[primeira, última]` páginas do pipeline |
| `hyphen_lang` | não | pyphen (padrão `pt_BR`) |
| `front_pdf` | não | PDF de capa/créditos na frente |
| `smallcaps` | não | chaves `fonte\|tamanho\|cor` em versalete |
| `bullet_key` | não | estilo reserva para bullets |
| `keep_fonts` | não | fontes que nunca se traduzem |
| `side_margin`, `bottom_margin` | não | limites de emergência (padrão 45 / 55) |
| `output_title` | não | metadado de título do PDF final |

Modelo: `templates/exemplo-project.json` e `references/exemplo-project.json`.

## 2. Do que o projeto precisa

1. **PDF original** com camada de texto (scan puro → OCR, fidelidade cai).
2. **Fontes do livro** — `fonts_check.py`; faltando itálica → `oblique.py`.
   Prefira arquivos cujo **nome PostScript** bata com o PDF original. Evite TTFs
   genéricos (`NewBaskerville` sem Std): Affinity/Windows podem substituir por
   variante sem glifos PT.
3. **Idioma e finalidade** — uso pessoal de livros que o usuário possui.
4. **Glossário** do projeto (`glossario.md`) manda sobre exemplos da skill.
   Uma forma PT por termo EN no **corpo**; em **títulos Aniron** de 2 linhas,
   espelhar o qualificativo (`of wilderland` → segunda linha PT).
   Hierarquia: **oficial/livro > glossário do projeto > SRD/aberto > fórum**.
   Na nota: `fonte: …` e `não usar: variante`. Ver `references/auditoria-traducao.md`.
5. **Páginas especiais** (capa, créditos, sumário) — combinar no início.
6. **Libs:** `pip install pymupdf pyphen fonttools pypdf`.

## 3. Modelo de atuação

Ciclos curtos. Ordem fixa por lote: **traduzir → `audit_trans` → render → `audit_flow`**.
Não pular a conferência de texto; não montar entrega com erro duro em `audit_trans`.

Dois auditores (não confundir):

| Script | O quê |
|---|---|
| `audit_trans.py` | Glossário, termo EN sobrando, forma proibida, números — ver `references/auditoria-traducao.md` |
| `audit_flow.py` | Tipografia/posição no PDF (vãos, center drift) |

### Fase A — Diagnóstico
1. PDF com texto selecionável? (scan puro → OCR; avisar fidelidade)
2. `project.json` + `glossario.md` em `workspaces/<slug>/` (hierarquia e `fonte:` / `não usar:`)
3. `python "$SK/scripts/fonts_check.py"`
Bloqueios só — nível esperado antes de traduzir.

### Fase B — Extração
```
cd "$BOOK_PROJECT" && python "$SK/scripts/extract.py" PRIMEIRA ULTIMA --quiet
```
Windows: `python` (não `python -I`). Grava `data/pNNN.json` + `styles.json`.
**Extraia uma vez** — reextrair muda ids e quebra `trans/`.

### Fase C — Piloto (~10 páginas)
Páginas com prosa, tabela, ficha e abertura. Mesmo pipeline do lote (fase D),
só que no piloto: validar fontes, tom e glossário antes de escalar.

```
python "$SK/scripts/show.py" A B --pendentes
# escrever trans/pNNN.txt  →  references/formato-traducao.md
python "$SK/scripts/audit_trans.py" A B --json "$SK/.work/audit-trans-piloto.json"
python "$SK/scripts/render.py" A B "$SK/.work/piloto.pdf"
python "$SK/scripts/audit_flow.py" A B "$SK/.work/piloto.pdf"
```

Corrigir erros duros de `audit_trans` (`conflito`, `en_sobrando`, `forma_errada`,
`numero`) **antes** de seguir. Avisos (`falta_pt`, `pendente`) olho humano.

### Fase D — Lotes (~6 páginas)
Repetir até cobrir `pages` do `project.json`:

1. `python "$SK/scripts/show.py" A B --pendentes`
2. Escrever `trans/pNNN.txt` (`references/formato-traducao.md`)
3. `python "$SK/scripts/audit_trans.py" A B`
   - Corrigir local o que der (termo, número, glossário)
   - Só o resto reescrever / mandar de novo à IA
   - Rodar de novo até exit 0 nos erros duros
4. `python "$SK/scripts/render.py" A B "$SK/.work/lote-A-B.pdf"`
5. Relatório do render (seção 4); unificar termos novos no glossário
6. `python "$SK/scripts/audit_flow.py" A B "$SK/.work/lote-A-B.pdf"`
7. Se o texto mudou depois do render: `audit_trans` outra vez, depois rerender

### Fase E — Revisão visual (livro ou bloco grande)
- `sheets.py` — miniaturas / zoom
- `references/checklist-qa.md` (inclui gate de `audit_trans`)
- `audit_flow` em páginas críticas (abertura, ficha, tabela densa)
- Varredura final: `audit_trans.py` em **todas** as páginas do projeto

### Fase F — Entrega
Só depois de `audit_trans` limpo (erros duros) no intervalo completo:

```
python "$SK/scripts/audit_trans.py" PRIMEIRA ULTIMA --json "$SK/.work/audit-trans-final.json"
python "$SK/scripts/assemble.py" "entrega/Titulo - IDIOMA.pdf"
```

Miolo em tempfile (apagado). Resumo ao usuário: o que ficou no original, escalas,
fontes, e se `audit_trans`/`audit_flow` passaram.

## 4. Relatório do render

| Ocorrência | Ação |
|---|---|
| `escala 0.94–0.86` | aceitável |
| `escala ≤ 0.84` | encurtar prosa; rótulos: nome completo |
| `escala … (fluxo)` | conferir ordem de leitura |
| `NÃO COUBE` | encurtar/dividir; zoom |
| `EMERGENCIA FALHOU` | corrigir uid e rerender |

Encurtar: sinônimos → cortar redundância → abreviar só se o original abreviar →
`uid#n`. Nunca remover regra/número/efeito.

## 5. Motor (depuração)

Unidade → vagas → refluxo/hifenização → fluxos por família → escala 1.00…0.70 →
folga vertical → emergência. Arte fixa; `[[icon:N]]` inline; scrub C0; pares
ornamentais; **centralização** de título/citação/rótulo no eixo do original;
tracking via `lgap`; capitular = imagem + texto sem a 1ª letra.

## 6. Limites

Texto em curva/imagem não extrai; índices: títulos só; citações longas de
terceiros = versão livre; nomes de entrega só `[A-Za-z0-9 ._ -]`.
