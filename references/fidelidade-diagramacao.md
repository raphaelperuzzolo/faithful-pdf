# Fidelidade de diagramação

Contrato genérico (qualquer livro). O motor e a revisão visual obedecem a estes
alvos. Exemplos de um título só ilustram a classe.

## Alvos

| Alvo | O que preservar do original |
|---|---|
| **Vaga** | Cada linha traduzida usa o retângulo medido (`x0`/`x1`/`base`) da linha EN correspondente. |
| **Eixo** | Texto centrado no EN fica centrado no **mesmo eixo geométrico** (página, coluna tipográfica com margens simétricas, ou centro da própria linha/faixa entre filetes). Slot simétrico em torno desse eixo. |
| **Silhueta** | Bloco que contorna arte ou capitular mantém larguras e `x0` irregulares linha a linha; refluxo `left`/`justify` nas vagas moldadas. |
| **Ink** | Toda unidade cujo bbox cruza a redação de outra é redesenhada (mesmo com PT = EN), para o título sob filetes / rótulo sobre display continuar completo. |
| **Uid display** | Um cabeçalho curto de display (≥ ~14 pt) por coluna e faixa vertical = **um uid**. Continuação de prosa (frase em minúscula) pode religar colunas; título em caixa alta noutra coluna/y é unidade nova. |
| **Letterspace** | Onde o EN espaça letra a letra, o extract grava **2 espaços** na fronteira de palavra; o PT espelha (`A  T E R R A  E N T R E`). O render aplica `letter_space` / `word_space` medidos no ink EN. |
| **Tracking de rótulo** | Rótulo com tracking (`C` + corpo + `1:`) → palavra contínua no PT (`Capítulo`); o `lgap` / tracking carrega o vão. Display ≥14 pt mantém tracking mesmo se o PT for mais longo. |
| **Versalete** | O que o livro desenha em small caps entra em `smallcaps` (chave) ou `smallcaps_fonts` (prefixo), inclusive spans — após o extract, completar a lista antes do piloto. |
| **Leaders** | Sumário: geometria de coluna fixa; título à esquerda, número à direita, pontos no vão; `#n` se o extract misturou colunas. |

## Quando depurar o motor

Ordem mental: **unidade → vagas → eixo/silhueta → ink colateral → letterspace → versalete → leaders**.

Scripts: `extract.py` (uids, `wgap`, letterspace), `render.py` (slots, eixo, ink, gaps), `audit_flow.py` (deriva de centro e fluxo).

## Revisão visual (mesmos alvos)

Checklist operacional: `checklist-qa.md`. Ali, cada item pergunta se o alvo
ainda vale no PDF PT — título completo na faixa, eixo estável, silhueta, etc.
