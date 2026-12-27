# Fidelidade de diagramação

Contrato genérico (qualquer livro). O motor e a revisão visual obedecem a estes
alvos. Exemplos de um título só ilustram a classe.

## Alvos

| Alvo | O que preservar do original |
|---|---|
| **Vaga** | Cada linha traduzida usa o retângulo medido (`x0`/`x1`/`base`) da linha EN correspondente. |
| **Eixo** | Texto centrado no EN fica centrado no **mesmo eixo geométrico** (página, coluna tipográfica com margens simétricas, ou centro da própria linha/faixa entre filetes). Slot simétrico em torno desse eixo. Display multilinha (≥18 pt): vaga perto da largura EN (sem alargar até 1 linha), sem hifenizar, e se o PT usar menos linhas, centrar na faixa vertical EN. Com o mesmo nº de linhas, **manter as baselines EN** — não recentrar pelo ink óptico (métricas de face substituta empurram o texto contra o filete inferior). |
| **Silhueta** | Bloco que contorna arte ou capitular mantém larguras e `x0` irregulares linha a linha; refluxo `left`/`justify` nas vagas moldadas. |
| **Ink** | Toda unidade cujo bbox cruza a redação de outra é redesenhada (mesmo com PT = EN), para o título sob filetes / rótulo sobre display continuar completo. |
| **Uid display** | Um cabeçalho curto de display (≥ ~14 pt) por coluna e faixa vertical = **um uid**. Continuação de prosa (frase em minúscula) pode religar colunas; título em caixa alta noutra coluna/y é unidade nova. |
| **Letterspace** | Onde o EN espaça letra a letra, o extract grava **2 espaços** na fronteira de palavra; o PT espelha (`A  T E R R A  E N T R E`). O render aplica `letter_space` / `word_space` medidos no ink EN. |
| **Tracking de rótulo** | Rótulo com tracking (`C` + corpo + `1:`) → palavra contínua no PT (`Capítulo`); o `lgap` / tracking carrega o vão. Display ≥14 pt mantém tracking mesmo se o PT for mais longo. |
| **Versalete** | O que o livro desenha em small caps entra em `smallcaps` (chave) ou `smallcaps_fonts` (prefixo), inclusive spans — após o extract, completar a lista antes do piloto. Sem face smcp, o render usa caixa alta **uniforme** (~0,8×): não ampliar só a inicial (isso faz `Paisagem`≠`Isolamento` por causa do P vs I). |
| **Leaders** | Sumário: geometria de coluna fixa; título à esquerda, número à direita, pontos no vão; `#n` se o extract misturou colunas. |
| **Faixa de tabela** | Célula densa (ganchos 1d12 etc.): o PT pode usar a folga **acima do filete** da linha (e do próximo item; na última, até o ornamento inferior), em tamanho cheio, antes de baixar escala, sem atravessar a grade nem invadir a faixa seguinte. |
| **Integridade vetorial, bordas e cores (1:1)** | Bordas de tabela, bordas duplas com espaçador branco, divisórias grossas, preenchimentos, imagens internas e transparência/cores de página (`/Group`) saem iguais ao original. A detecção de sublinhado em `render.py` só mexe em traço fino horizontal colado à linha de base e da mesma cor do texto traduzido, sem tocar em aresta de tabela, canto vertical, linha paralela dupla ou filete grosso. Na montagem, `render.py` e `assemble.py` preservam `/Group` abrindo o PDF original/miolo com `select()`. |
| **Continuidade multicoluna** | Bloco que atravessa colunas no EN continua na coluna seguinte no PT. Nunca estender linha virtual no meio da unidade nem reduzir a fonte para comprimir tudo na coluna anterior e deixar buraco no topo da coluna seguinte (`col_hole` no `audit_flow.py`). |
| **Tamanho de fonte / Microtipografia** | Reduzir o corpo tipográfico o mínimo possível. Antes de baixar `scale < 1.00`, aplicar microtipografia por unidade a 100% de altura (`MICRO_TIERS`: aperto de espaço entre palavras e tracking negativo leve). Só agrupar no mesmo segmento unidades que podem emprestar linhas entre si (`can_lend`), evitando que um rótulo apertado encolha parágrafos vizinhos. |
| **Estilo de parágrafo (alinhamento e hifenização)** | Respeitar o estilo de cada parágrafo do EN. Texto justificado e hifenizado continua justificado e hifenizado no PT (incluindo parágrafos de 2 linhas em colunas justificadas, palavras compostas, trechos estilizados com pontuação, últimas linhas abertas que continuam na coluna ou página seguinte e células justificadas com última linha centrada). Blocos centrados, alinhados à direita ou títulos sem hifenização no EN ficam sem hifenização no PT, exceto quebra de emergência de palavra maior que a largura da vaga. Marcadores Unicode com tabulação (`•\t`) mantêm o recuo medido, sem esticar o vão depois do marcador. Quando a extração junta vários parágrafos ou itens com marcador no mesmo uid, dividir por faixa (`uid#a-b`), nunca linha a linha (`#n`). |

## Quando depurar o motor

Ordem mental: **integridade vetorial/bordas/`/Group` → unidade → vagas → estilo de parágrafo → faixa de tabela → continuidade multicoluna → eixo/silhueta → ink colateral → letterspace → versalete → leaders → microtipografia**.

Encaixe de prosa longa: **faixa vertical / quebra em 2 linhas com folga → microtipografia por unidade a 100% (`MICRO_TIERS`) → redistribuição entre linhas vizinhas e ajuste textual fiel (sem omitir frases nem abrir buracos) → redução de corpo como último recurso** (conteúdo de jogo intacto).

Scripts: `extract.py` (uids, `wgap`, letterspace), `render.py` (slots, eixo, ink, gaps, extensão de faixa), `audit_flow.py` (deriva de centro e fluxo).

## Revisão visual (mesmos alvos)

Checklist operacional: `checklist-qa.md`. Ali, cada item pergunta se o alvo
ainda vale no PDF PT — título completo na faixa, eixo estável, silhueta, etc.
