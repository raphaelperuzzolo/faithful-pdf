# Checklist de revisão

Critérios alinhados a `fidelidade-diagramacao.md` (mesmos alvos, forma de checagem).

## Por lote
- [ ] `audit_trans.py` do lote sem `en_sobrando` / `forma_errada` / `numero` / `conflito` (pendentes só se ainda não traduziu).
- [ ] O relatório de render está limpo de `EMERGENCIA FALHOU`.
- [ ] Cada `NÃO COUBE` e cada escala ≤ 0,90 foi olhado em zoom; em tabelas/ganchos, preferir o mesmo corpo tipográfico da coluna (faixa usada antes de encolher — inclusive a última linha de cada coluna).
- [ ] Os termos novos entraram no glossário (com `fonte:` / `não usar:` se couber).
- [ ] Cada povo/lugar do glossário aparece numa só forma PT (ex.: qualificativo completo de forma consistente no corpo).

## Revisão visual e textual EN vs. PT (piloto e lotes)
- [ ] Rodar `sheets.py <pdf> diff A B --out .work/qa-diff` (verifica vetores, imagens internas, `/Group` e pixels fora do texto a 150 DPI; salva `diff_pNNN.png` em magenta e até 4 recortes `diff_crop_pNNN_NN.png` a 250 DPI onde houver alteração vetorial, perda de `/Group` ou `nontext_px > 40`).
- [ ] Gerar pares a 150 DPI com `sheets.py <pdf> compare A B --out .work/qa-...` (ou `--lado-a-lado` para `cmp_pNNN.png`) e, nas páginas com grade ou tabela, recortes lado a lado a 250 DPI com `sheets.py <pdf> tables A B --dpi 250 --out .work/qa-tables`.
- [ ] Na revisão do piloto e na validação final, usar revisores independentes e limpos (contexto novo, sem histórico nem viés das rodadas anteriores), conferindo **texto quase 1:1** (`source/pNNN.txt` vs. `trans/pNNN.txt` + `glossario.md`), **diagramação quase 1:1** (`cmp_pNNN.png`) e **bordas de tabela 1:1** (`tbl_pNNN_NN.png` a 250 DPI), registrando `PASS` ou `FAIL`.
- [ ] **BLOQUEANTE** (exige correção e nova rodada): sobreposição de texto, corte ou sumiço de texto, invasão de borda/grade/arte, alteração não intencional de vetor/borda de tabela, borda dupla quebrada, ponta sobrando, dente branco em canto, imagem interna perdida ou deslocada, perda de `/Group` alterando cores/transparência (`art_diff` no `audit_flow.py` ou `sheets.py ... diff` com exit 1), erro de glossário ou número, omissão de frase ou regra / resumo excessivo frente ao EN, tique de IA evidente, desalinhamento evidente frente ao EN, quebra do estilo de parágrafo original (parágrafo justificado no EN desalinhado à esquerda no PT, falta de hifenização gerando rios/buracos em colunas justificadas hifenizadas, hifenização gratuita em células centradas ou títulos sem hifenização no EN, ou listas com marcadores partidas linha a linha `#n` em vez de faixa `#a-b`), redução desnecessária de tamanho de fonte (principalmente em prosa ou bloco multicoluna que cabe a 100% da altura; `shrink` no `audit_flow.py`), quebra de continuidade multicoluna deixando buraco no topo da coluna seguinte (`col_hole` no `audit_flow.py`) ou buraco vertical anormal (`hole` no `audit_flow.py`).
- [ ] **MENOR** (registrar sem travar a entrega): detalhe estético leve que não prejudica leitura nem alinhamento (ex.: hífen isolado aceitável).
- [ ] No piloto, repetir correção e nova verificação até 100% `PASS` antes de abrir o livro completo.
- [ ] Após montar o PDF final, conferir visualmente as páginas especiais (capa, mapas, contracapa) e apagar `.work/qa-*`.

## Varredura final (miniaturas)
- [ ] Texto dentro das margens e das páginas certas.
- [ ] Tabelas: cada linha e a coluna de números no próprio retângulo.
- [ ] **Bordas, vetores e transparência (1:1):** `audit_flow.py` sem `art_diff` (`vector_diff`, `image_diff`, `group_lost`), `sheets.py ... diff` com exit 0 e inspeção visual em 250 DPI (`sheets.py ... tables`) sem canto aberto, dente branco, borda dupla cortada ou cor de faixa deslocada.
- [ ] **Títulos / citações completos:** cada linha display do EN tem ink PT na mesma faixa (abertura de capítulo, atribuição, cabeçalho entre filetes).
- [ ] **Letterspace:** vão entre palavras > vão entre letras; PT com 2 espaços na fronteira (`A  T E R R A  E N T R E`).
- [ ] **Eixo:** o que era centrado no EN (página, coluna, box, faixa entre filetes) permanece no mesmo eixo no PT — títulos Apothecary/display insetos nos filetes inclusive.
- [ ] **Silhueta:** prosa que contorna arte irregular mantém o contorno medido.
- [ ] **Estilo de parágrafo:** prosa justificada e hifenizada no EN sai justificada e hifenizada no PT (sem linhas desalinhadas nem rios exagerados; `ragged_just` no `audit_flow.py`); últimas linhas abertas fecham na margem direita e células justificadas com última linha centrada mantêm esse fecho; células centradas e títulos sem hifenização no EN não ganham hífen gratuito; marcadores com recuo deslocado (`•\t`) mantêm a tabulação fixa.
- [ ] **Capitular:** resto da palavra à direita da letra ornamentada; linhas sob a letra na largura cheia do bloco.
- [ ] **Versalete:** rótulos que o livro desenha em small caps (`Landscape.` / `Isolation.` → `Paisagem.` / `Isolamento.`) saem iguais entre si em versalete — `smallcaps` / `smallcaps_fonts` (CaptionBold e Bold são prefixos distintos); altura uniforme, sem inicial “gigante”.
- [ ] **Sumário:** números à direita da coluna, leaders no vão; hierarquia e colunas iguais ao EN.
- [ ] Fichas: rótulos centrados no eixo da ficha; valores intactos.
- [ ] Cabeços e números de página corretos.
- [ ] Páginas só de arte/mapa intactas.

## Entrega
- [ ] `audit_trans.py` no intervalo completo sem erros duros; JSON em `.work/audit-trans-final.json`.
- [ ] O total de páginas é igual ao original.
- [ ] Os metadados de título estão preenchidos.
- [ ] O resumo ao usuário cita as páginas com letra reduzida, o que ficou no original, as fontes substituídas e o resultado de `audit_trans` / `audit_flow`.
