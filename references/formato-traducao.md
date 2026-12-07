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
- **Capitular:** o original "his adventure..." (com o "T" como imagem) vira "ranscorre esta aventura...". A palavra traduzida precisa começar com a letra da capitular.
- **Continuação entre páginas:** uma unidade que termina no meio da frase continua na unidade da página seguinte. Corte a tradução no ponto equivalente.
- **Unidade com várias linhas independentes** (linhas de tabela que a extração juntou): use uma linha por linha original.
  ```
  p147u007#0: Os Heróis-jogadores cometeram Delitos que somam 4 de Sombra ou mais
  p147u007#1: Vila não é enviada a Isengard
  p147u007#2: Scepa é morto
  ```
  Cada `#n` corresponde à n-ésima linha original (começando em 0). Também serve para forçar quebra em títulos.
- **Desenho inline:** `a result of [[icon:1]], with…` → `um resultado de [[icon:1]], com…`. Mantenha cada marca na unidade (ou linha `#n`) de origem, no ponto correspondente da frase. Se o ícone separa duas unidades e não há marca, respeite essa divisão.
