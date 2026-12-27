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
| `references/` | sim | formatos, checklist QA, glossários de exemplo, fidelidade de diagramação |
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

Intermediários de render/assemble vão para tempfile ou `.work/` — PDF de entrega,
fontes proprietárias e PDF-fonte ficam fora do commit (direitos autorais).

### Temporários — higiene do agente (não é passo do usuário)

Quem cria o arquivo temporário **apaga no mesmo turno** depois de usar (crop de
QA, PDF de 1 página, log, fonte embutida extraída, scrape). O usuário não invoca
nada.

| Manter | Apagar no mesmo turno após uso |
|---|---|
| `.work/piloto.pdf`, `.work/lote-*.pdf` pedidos, `entrega/*.pdf` | `qa-*`, `*-show`, `pNNN-check.pdf`, logs, dumps `.cff`, cópia EN só para zoom |
| `audit-trans-*.json` ainda úteis no lote | o resto de debug |

Scripts: `tempfile` + `os.remove` (como `assemble.py` no miolo).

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
| `smallcaps` | não | chaves `fonte\|tamanho\|cor` em versalete (rótulos inline inclusive) |
| `smallcaps_fonts` | não | prefixos de fonte em versalete (ex. `AdobeKis-CaptionBold`) — cobre todos os tamanhos/cores |
| `bullet_key` | não | estilo reserva para bullets |
| `keep_fonts` | não | fontes que nunca se traduzem |
| `side_margin`, `bottom_margin` | não | limites de emergência (padrão 45 / 55) |
| `column_gutters` | não | `{"even": [...], "odd": [...], "pages": {"N": [...]}}`: calhas verticais para separar colunas com vão estreito |
| `output_title` | não | metadado de título do PDF final |

Modelo: `templates/exemplo-project.json` e `references/exemplo-project.json`.

## 2. Do que o projeto precisa

1. **PDF original** com camada de texto (scan puro → OCR, fidelidade cai).
2. **Fontes do livro** — `fonts_check.py`; faltando itálica → `oblique.py`.
   Prefira arquivos cujo **nome PostScript** bata com o PDF original. TTFs
   genéricos (`NewBaskerville` sem Std) podem perder glifos PT sob Affinity/Windows.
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
Conferir o texto antes de montar entrega; erros duros de `audit_trans` bloqueiam a entrega.

Dois auditores (não confundir):

| Script | O quê |
|---|---|
| `audit_trans.py` | Glossário, termo EN sobrando, forma proibida, números — ver `references/auditoria-traducao.md` |
| `audit_flow.py` | Tipografia/posição no PDF (vãos, center drift, `col_hole`, `shrink`, `ragged_just`) e integridade `art_diff` (vetores, imagens internas, `/Group`) |
| `sheets.py diff` / `tables` | Diff vetorial, de imagens e de pixels fora de texto a 150 DPI (`diff`) e recortes 1:1 de tabelas a 250 DPI (`tables`) |

### Fase A — Diagnóstico
1. PDF com texto selecionável? (scan puro → OCR; avisar fidelidade)
2. `project.json` + `glossario.md` em `workspaces/<slug>/` (hierarquia e `fonte:` / `não usar:`)
3. `python "$SK/scripts/fonts_check.py"`
Bloqueios só — nível esperado antes de traduzir.

### Fase B — Extração
```
cd "$BOOK_PROJECT" && python "$SK/scripts/extract.py" PRIMEIRA ULTIMA --quiet --export-source
```
Windows: `python` (não `python -I`). Grava `data/pNNN.json` + `styles.json` e, com
`--export-source` (opcional, também disponível em `show.py`), grava `source/pNNN.txt`
pareado com `trans/pNNN.txt`.
**Extraia uma vez** — reextrair muda ids e quebra `trans/`. Depois do extract:
completar `smallcaps` / `smallcaps_fonts` para rótulos que o livro desenha em versalete.

### Fase C — Piloto (~10 páginas)
Páginas com prosa, tabela, ficha e abertura. Mesmo pipeline do lote (fase D),
só que no piloto: validar fontes, tom e glossário antes de escalar.

```
python "$SK/scripts/show.py" A B --pendentes
# escrever trans/pNNN.txt  →  references/formato-traducao.md
python "$SK/scripts/audit_trans.py" A B --json "$SK/.work/audit-trans-piloto.json"
python "$SK/scripts/render.py" A B "$SK/.work/piloto.pdf"
python "$SK/scripts/audit_flow.py" A B "$SK/.work/piloto.pdf"
python "$SK/scripts/sheets.py" "$SK/.work/piloto.pdf" diff A B --out "$SK/.work/qa-diff"
python "$SK/scripts/sheets.py" "$SK/.work/piloto.pdf" compare A B --out "$SK/.work/qa-piloto"
python "$SK/scripts/sheets.py" "$SK/.work/piloto.pdf" tables A B --dpi 250 --out "$SK/.work/qa-tables"
```

Corrigir erros duros de `audit_trans` (`conflito`, `en_sobrando`, `forma_errada`,
`numero`), qualquer `art_diff` de `audit_flow` e saída diferente de 0 em `sheets.py ... diff` **antes** de seguir. Avisos (`falta_pt`, `pendente`) olho humano.
Conferir `references/fidelidade-diagramacao.md` + `checklist-qa.md` no piloto em
loop fechado de QA com revisores independentes e limpos (contexto novo, sem viés
de quem traduziu ou editou): comparar o texto quase 1:1 (`source/pNNN.txt` vs.
`trans/pNNN.txt` + `glossario.md`, sem omissões, sem regras inventadas e sem
tiques de IA), comparar cada par `en_pNNN.png` / `pt_pNNN.png` a 150 DPI (ou
`cmp_pNNN.png` com `--lado-a-lado`) e conferir os recortes `tbl_pNNN_NN.png` a
250 DPI. Classificar achados em `BLOQUEANTE`
(sobreposição, corte, invasão de grade/margem, borda de tabela ou cor `/Group`
alterada, erro de termo ou número, omissão
de frase, quebra do estilo de parágrafo original, redução desnecessária de fonte
ou buraco no topo de coluna) ou `MENOR`, corrigir os bloqueantes e revalidar até
100% `PASS` antes de abrir os lotes. Apagar `.work/qa-piloto`, `.work/qa-diff` e
`.work/qa-tables` ao terminar.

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
7. `python "$SK/scripts/sheets.py" "$SK/.work/lote-A-B.pdf" diff A B --out "$SK/.work/qa-diff"` (exit 0 obrigatório; olhar `diff_crop_*.png` se aparecer)
8. Conferir visualmente com `sheets.py "$SK/.work/lote-A-B.pdf" compare A B --out "$SK/.work/qa-lotes"` e, onde houver tabela, `sheets.py "$SK/.work/lote-A-B.pdf" tables A B --dpi 250 --out "$SK/.work/qa-tables"` (mesmo critério `BLOQUEANTE`/`MENOR` do piloto; apagar ao fechar o lote)
9. Se o texto mudou depois do render: `audit_trans` outra vez, depois rerender e revalidar as páginas afetadas

Em livros longos ou densos, rodar `render.py` e `audit_flow.py` com timeout por página
(ex.: 45 s) para detectar travamento ou loop cedo.

### Fase E — Revisão visual e textual (livro ou bloco grande)
- Revisores limpos e sem viés (contexto novo, sem histórico das rodadas anteriores) conferem **texto quase 1:1** (`source/pNNN.txt` vs. `trans/pNNN.txt` + `glossario.md`), **diagramação quase 1:1** (`sheets.py ... compare --lado-a-lado` a 150 DPI) e **bordas/grades de tabela 1:1** (`sheets.py ... tables --dpi 250`)
- `references/checklist-qa.md` (inclui gate de `audit_trans`, integridade `art_diff`/`sheets.py diff`, estilo de parágrafo, redução mínima de fonte e continuidade multicoluna)
- `audit_flow` e `sheets.py ... diff` em páginas críticas ou no PDF montado inteiro (`--full-pdf` no `audit_flow`, ou automático quando o PDF tem o mesmo nº de páginas do original)
- Varredura final: `audit_trans.py` em **todas** as páginas do projeto

### Fase F — Entrega
Só depois de `audit_trans` limpo (erros duros) no intervalo completo:

```
python "$SK/scripts/audit_trans.py" PRIMEIRA ULTIMA --json "$SK/.work/audit-trans-final.json"
python "$SK/scripts/assemble.py" "entrega/Titulo - IDIOMA.pdf"
```

Conferir visualmente no PDF final montado as páginas especiais (capa, mapas,
contracapa) e eventuais correções pontuais antes de apagar `.work/qa-*`. Miolo em
tempfile (apagado). Resumo ao usuário: o que ficou no original, escalas, fontes, e
se `audit_trans`/`audit_flow` passaram.

## 4. Relatório do render

| Ocorrência | Ação |
|---|---|
| `escala 0.98–0.96` | conferir se microtipografia a 100% ou redistribuição local resolve antes de aceitar |
| `escala 0.94–0.92` | revisar; em prosa de corpo, corrigir para 1.00 (ou 0.98 no pior caso) |
| `escala ≤ 0.90` | prosa mais densa ou redistribuição nesse uid; em rótulos fixos curtos, manter o nome completo |
| `escala … (fluxo)` | conferir ordem de leitura |
| `NÃO COUBE` | prosa mais densa / `#n`; zoom |
| `EMERGENCIA FALHOU` | corrigir uid e rerender |

Encaixe (nesta ordem): **1) faixa vertical da célula ou quebra em 2 linhas onde há folga** (`cell_wrap` / `extra_wrap`, a 100% da altura) → **2) microtipografia por unidade a 100% da altura** (`MICRO_TIERS`: espaço entre palavras e tracking negativo sutil, sem encolher parágrafos vizinhos) → **3) redistribuição entre linhas partidas (`#n` / unidades de 1 linha) e ajuste textual fiel** (sem omitir frases nem resumir demais para não abrir buracos) → **4) redução de corpo tipográfico** (`scale < 1.00`), apenas como último recurso em rótulos curtos e fixos de tabela ou ficha.

Nunca reduzir a fonte de um bloco que continua na coluna seguinte para fazê-lo caber inteiro na coluna anterior e abrir buraco no topo da coluna seguinte (`col_hole` no `audit_flow.py`). Conferir também os avisos `hole` e `shrink` de `audit_flow.py`. `uid#n` para linhas independentes misturadas pelo extract; `uid#a-b` para separar parágrafos ou itens com marcador agrupados sem perder o refluxo justificado e hifenizado.

## 5. Motor — fidelidade

Unidade → vagas → estilo de parágrafo (alinhamento, hifenização e recuo de marcadores) → refluxo/hifenização → fluxos por família (segmentos só agrupam vizinhos com `can_lend`) → microtipografia por unidade a 100% (`MICRO_TIERS`) → escala 1.00…0.70 → folga vertical (`add_extension` nunca insere linha virtual no meio de unidade multicoluna) → emergência. Arte fixa, bordas de tabela e `/Group` de transparência preservados (`select()` sem perder dicionário de página, e `underlines()` restrito a sublinhados reais finos na mesma cor do texto); `[[icon:N]]` inline; scrub C0; pares ornamentais.

Contrato completo (vaga, eixo, silhueta, ink, uid display, letterspace, tracking,
versalete, leaders): **`references/fidelidade-diagramacao.md`**. Ao depurar
layout ou revisar QA, siga esse arquivo; o checklist só operacionaliza os mesmos
alvos.

Resumo dos alvos:

- **Vaga / silhueta** — geometria medida por linha; bloco moldado por arte ou
  capitular preserva `x0`/`x1` irregulares.
- **Eixo** — centro = eixo EN (página, coluna ou linha/faixa entre filetes);
  slot simétrico em torno do eixo.
- **Ink** — redesenhar também unidades intactas cujo bbox cruza uma redação.
- **Uid display** — um cabeçalho display curto por coluna/faixa.
- **Letterspace / tracking** — 2 espaços na fronteira de palavra no letterspace;
  rótulo com tracking → palavra contínua + `lgap`.
- **Versalete / leaders** — listas no `project.json`; sumário com geometria fixa.

## 6. Limites

Texto em curva/imagem fica no original; índices: títulos só; citações longas de
terceiros = versão livre; nomes de entrega só `[A-Za-z0-9 ._ -]`.
