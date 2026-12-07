# workspaces

Um diretório por livro. **Não é commitado** (exceto este README e `_template/`).

```bash
cp -r _template ../workspaces/meu-slug
# ou: mkdir -p workspaces/meu-slug/{fonts,trans,data,entrega}
```

Layout típico de um projeto:

```
workspaces/meu-slug/
├── project.json      # caminhos relativos a esta pasta
├── glossario.md
├── fonte.pdf         # original (não versionar)
├── fonts/            # .ttf / .otf do livro
├── trans/            # p001.txt …
├── data/             # pNNN.json gerados pelo extract
└── entrega/          # PDF final
```

Rascunhos de lote e sheets: use `../../.work/` na raiz do repo (também gitignored).

Defina `BOOK_PROJECT` apontando para a pasta do livro antes de rodar os scripts.
