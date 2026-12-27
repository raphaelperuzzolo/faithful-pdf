# Formato dos arquivos de tradução (`trans/pNNN.txt`)

Uma linha por unidade, no formato `uid: texto traduzido`. Linhas sem uid são ignoradas.

```
p124u000: CAPÍTULO 6
p124u003: A Comitiva começa viajando para o leste em pôneis.
p124u005: Um dia depois... <s k="s33">Saqueadores da Terra Parda</s> atravessaram o Isen.
```

## Marcas de estilo
- `<s k="sNN">trecho</s>` aplica outro estilo ao trecho. Copie exatamente os `sNN` do texto original mostrado por `show.py`.
- Mantenha a mesma quantidade de marcas quando fizer sentido. Pode reordenar o trecho marcado para seguir a sintaxe do idioma.

## O que omitir
- Unidades só com números, dados ou símbolos ("3", "+1", "1–2"): sem linha no arquivo, o original permanece.
- Fontes listadas em `keep_fonts`.

## Casos especiais
- **Capitular:** o original "his adventure..." (com o "T" como imagem) vira "ranscorre esta aventura...": a unidade é o resto da palavra; a 1ª letra da tradução PT é a que a capitular cobre.
- **Continuação entre páginas:** uma unidade que termina no meio da frase continua na unidade da página seguinte. Corte a tradução no ponto equivalente.
- **Letterspace de título:** se o EN veio como `T H E  L A N D` (espaços entre letras; **dois** espaços entre palavras), o PT mantém o mesmo padrão (`A  T E R R A  E N T R E`). O render mede os vãos no ink EN.
- **Rótulo com tracking** (extract tipo `C ha pt er 1:`): traduzir em palavra contínua (`Capítulo 1:`); o tracking/`lgap` cuida do vão.
- **Cabeçalho display:** um uid por título curto em sua coluna/faixa. Se o `show.py` juntou dois títulos de colunas diferentes numa linha, separar no extract antes de traduzir.
- **Unidade com várias linhas independentes** (linhas de tabela que a extração juntou): use uma linha por linha original.
  ```
  p147u007#0: Os Heróis-jogadores cometeram Delitos que somam 4 de Sombra ou mais
  p147u007#1: Vila não é enviada a Isengard
  p147u007#2: Scepa é morto
  ```
  Cada `#n` corresponde à n-ésima linha original (começando em 0). Também serve para forçar quebra em títulos.
- **Unidade com vários parágrafos ou itens com marcador agrupados (`uid#a-b`):** quando a extração juntou parágrafos corridos ou itens de lista no mesmo uid, separe por **faixa de linhas** (`#a-b`), não linha a linha (`#n`). Assim cada item reflui como parágrafo completo, mantendo alinhamento justificado, hifenização e recuo deslocado do original.
  ```
  p016u010#0-5: <s k="s31">•</s> <s k="s35">Golpe Rápido de Curta Distância:</s> Atacar até duas vezes...
  p016u010#6-11: <s k="s31">•</s> <s k="s35">Golpe Rápido à Distância:</s> Com arco ou besta...
  ```
  Linhas dentro da faixa são inclusivas (0-indexadas) e não podem se sobrepor. O `#n` continua valendo para linhas isoladas e células independentes.
- **Desenho inline:** `a result of [[icon:1]], with…` → `um resultado de [[icon:1]], com…`. Mantenha cada marca na unidade (ou linha `#n`) de origem, no ponto correspondente da frase. Se o ícone separa duas unidades e não há marca, respeite essa divisão.
