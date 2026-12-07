# Checklist de revisão

## Por lote
- [ ] `audit_trans.py` do lote sem `en_sobrando` / `forma_errada` / `numero` / `conflito` (pendentes só se ainda não traduziu).
- [ ] O relatório de render não tem `EMERGENCIA FALHOU`.
- [ ] Cada `NÃO COUBE` e cada escala ≤ 0,84 foi olhado em zoom ou encurtado.
- [ ] Os termos novos entraram no glossário (com `fonte:` / `não usar:` se couber).
- [ ] Cada povo/lugar do glossário aparece numa só forma PT (sem “X das Terras Ermas” num parágrafo e só “X” noutro).

## Varredura final (miniaturas)
- [ ] Nenhum texto fora das margens ou entre páginas (sobras soltas na lateral).
- [ ] Nenhuma sobreposição em tabelas: o texto de uma linha não pode invadir a de baixo nem a coluna de números.
- [ ] Os títulos de abertura de capítulo e as citações estão completos.
- [ ] Elementos centrados no original (título no meio da página, citação, rótulo no meio da coluna) continuam no mesmo eixo após o PT (`audit_flow` sem `center drift` > 6).
- [ ] Os parágrafos com capitular não cobrem a letra decorativa.
- [ ] As fichas de criatura têm rótulos centrados e valores intactos.
- [ ] Os cabeços e números de página estão corretos.
- [ ] As páginas sem texto (arte inteira, mapas) estão intactas.

## Entrega
- [ ] `audit_trans.py` no intervalo completo sem erros duros; JSON em `.work/audit-trans-final.json`.
- [ ] O total de páginas é igual ao original.
- [ ] Os metadados de título estão preenchidos.
- [ ] O resumo ao usuário cita as páginas com letra reduzida, o que ficou no original, as fontes substituídas e o resultado de `audit_trans` / `audit_flow`.
