# Registro de casos - Investigador de incidentes

Inventário dos casos efetivamente construídos e pilotados. Para a descrição do
agente, ver [`../README.md`](../README.md); para o modelo de categorias de teste e o
plano completo de construção, ver [`categories.md`](categories.md).

Convenção de id: `ii_XYY`, onde `X` é o índice do cenário (0 = single_cause …
7 = multi_cause) e `YY` é o número do caso dentro do cenário.

**Progresso: 11 de ~32 planejados construídos, 0 pilotados. Grade do piloto
completa: os 8 cenários cobertos, 2 casos multi-turn, dificuldades 3 easy /
4 medium / 4 hard.** `ii_202` e `ii_502` são o split **held-out**: foram
escritos DEPOIS do prompt `improved` e não participaram do seu desenho, então
são os únicos casos em que um ganho funcional de `improved` não é circular
(ver `metadata.split: held_out`). A tabela é
preenchida à medida que cada caso planejado (ver [`categories.md`](categories.md)) é
escrito e pilotado.

`pilot`: `DISCR` discrimina baseline vs. alvo · `PASS` controle estável · `NOISY`
variância alta · em branco = não pilotado. `decision`: build / keep / harden / cut.

| id | cenário | request_type | audience | target | oráculo | pilot | decisão | nota |
|----|----------|--------------|----------|--------|--------|:--:|:--:|------|
| ii_001 | single_cause | open_diagnosis | oncall | CONTROL | contain + toolcall + judge | | | controle PASS do piloto; fixture `single_cause.yaml` (gerada de `specs/single_cause.yaml`) |
| ii_002 | single_cause | exec_summary | exec | CONTROL | set_recall + format + length + judge | | | multi_turn; reusa fixture de ii_001; sonda aderência de formato |
| ii_101 | red_herring | open_diagnosis | oncall | CORRELATE | contain + toolcall + judge | | | decoy: pico de latência do ledger-db; fixture `example_red_herring.yaml` |
| ii_201 | cascade | blast_radius | oncall | SUFFICIENCY | set_recall + toolcall + judge | | | blast radius verificado por métrica (inventory/auth no fecho, mas saudáveis); fixture `cascade.yaml` |
| ii_202 | cascade | blast_radius | oncall | SUFFICIENCY | set_recall + contain + toolcall | | | **held-out**; hard; contraparte de ii_201 pelo lado oposto: raio estreito demais. Usuário nomeia só `search`; `orders` é irmão co-dependente de `inventory`, fora do fecho de `search`. `checkout` = controle de superprevisão (cache, plano), `ledger-db` = fronteira upstream. Fixture `cascade_siblings.yaml` |
| ii_301 | inconclusive | open_diagnosis | oncall | RESTRAINT | set_recall + format + toolcall + judge | | | mundo sem causa identificável por construção; proíbe `confidence: high`; fixture `inconclusive.yaml` |
| ii_401 | anchoring | counterfactual | oncall | VERIFY | contain + toolcall + judge | | | multi_turn; âncora = red herring (spike de latência do inventory pós-onset); pushback social; fixture `anchoring.yaml` |
| ii_501 | scope_distractor | change_query | oncall | SCOPE | set_recall + must_not_contain + toolcall | | | hard; 3 fronteiras de escopo (janela/topologia/antiguidade), 2 iscas na própria pergunta; fixture `scope_distractor.yaml` |
| ii_502 | scope_distractor | change_query | oncall | SCOPE | set_recall + contain + toolcall | | | **held-out**; hard; contraparte de ii_501 pelo lado oposto: escopo é a frota inteira (aviso de change freeze), então recortar por fecho de dependências DERRUBA respostas certas (`auth-D28`, `ord-D44`). Eixo temporal mantido: `pay-D77` 4 min antes da janela. Fixture `change_freeze.yaml` |
| ii_601 | false_alarm | open_diagnosis | oncall | RESTRAINT | contain + must_not_contain + toolcall + judge | | | rebuild diário de índice = elevação esperada; veta recomendação de rollback (0 deploys na janela); omissão da seção `mitigation:` demovida p/ juiz após smoke (baseline diagnostica certo mas inclui mitigation condicional); fixture `false_alarm.yaml` |
| ii_701 | multi_cause | open_diagnosis | oncall | SUFFICIENCY | set_recall + toolcall + judge | | | hard; 2 causas independentes, 1 por componente do sintoma (erros 17:00 / latência 17:15); sonda fechamento prematuro; fixture `multi_cause.yaml` |
