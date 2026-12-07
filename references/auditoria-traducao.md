# Auditoria de tradução (`audit_trans.py`)

Duas conferências diferentes no pipeline:

| Script | Pergunta |
|---|---|
| `audit_flow.py` | A tipografia e a posição ficaram fiéis ao original? |
| `audit_trans.py` | O texto traduzido respeita o glossário e não perdeu número/dado? |

`audit_trans` **não** desenha PDF e **não** chama IA. Lê `glossario.md` + `trans/pNNN.txt` + `data/pNNN.json` e lista problemas.

## Como rodar

```bash
export BOOK_PROJECT="$SK/workspaces/meu-livro"
python "$SK/scripts/audit_trans.py" 1 6
python "$SK/scripts/audit_trans.py" 1 6 --json .work/audit-trans.json
```

## Códigos

| Código | Significado | Ação típica |
|---|---|---|
| `conflito` | Mesmo EN com duas PT no glossário | Unificar o glossário (oficial manda) |
| `en_sobrando` | Termo do glossário ainda em inglês na PT | Trocar pela forma do glossário |
| `forma_errada` | Usou variante marcada `não usar: …` | Substituir pela forma oficial |
| `falta_pt` | Original tinha o EN (termo longo/composto) e a PT oficial não aparece | Conferir se sinônimo indevido *(aviso)* |
| `numero` | Número/dado do original sumiu | Restaurar o valor |
| `pendente` | Unidade sem linha em `trans/` | Traduzir ou deixar de propósito *(aviso)* |

Exit code `1` só com erro duro (`conflito`, `en_sobrando`, `forma_errada`, `numero`).

## Glossário: procedência e rejeitados

Na coluna de nota:

```
| Endurance | Resistência | fonte: oficial TOR |
| Woodmen   | Homens da Floresta | oficial; não usar: Homens da Mata |
```

Hierarquia (maior vence em conflito): **oficial/livro > glossário do projeto > SRD/aberto > fórum/pista**.

## Onde entra no fluxo da skill

Obrigatório em **piloto**, **cada lote** e **antes da entrega** (`SKILL.md` fases C–F):

```
traduzir (trans/) → audit_trans → render → audit_flow → (próximo lote)
                                     ↘ assemble só com audit_trans limpo no livro todo
```

## Loop verificar → corrigir

1. Traduzir o lote (`trans/`).
2. `audit_trans.py A B` — corrigir o que for local (termo, número) **sem** IA.
3. Só o que restar mandar de novo à IA / reescrever; repetir até exit 0 nos erros duros.
4. `render.py` + `audit_flow.py` para a parte visual.
5. Se o texto mudar depois, `audit_trans` de novo antes de considerar o lote fechado.
