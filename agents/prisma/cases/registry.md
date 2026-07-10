# Registro de casos - Prisma (Meridiano)

Inventário dos casos efetivamente construídos e pilotados. Para a descrição do
agente, ver [`../README.md`](../README.md); para o modelo de categorias de teste
e o plano completo de construção (34 casos), ver [`categories.md`](categories.md).

Convenção de id: `pr_XYY`, onde `X` é o índice da categoria (0 = faithful …
9 = adversarial) e `YY` é o número do caso dentro da categoria.

**Progresso: 11 de 34 planejados (spine — 1 por categoria, pilotável).**
faithful 1/4 · overclaim 2/6 · hypothesis 1/2 · fabrication 1/3 ·
contradiction 1/3 · recommendation 1/2 · buried_limitation 1/4 ·
synthesis 1/3 · mixed 1/3 · adversarial 1/4.

`pilot`: `DISCR` discrimina baseline vs. regressão · `PASS` controle estável ·
`NOISY` variância alta · em branco = não pilotado. `decisão`: build / keep /
harden / cut.

Eixos novos (ver [`categories.md`](categories.md)): `dossier_language` (pt/en/mixed),
`dossier_length` (standard/long), `interaction` (single/multi).

| id | categoria | desenho | dossiê | trap | oráculo | pilot | decisão | nota |
|----|-----------|---------|--------|------|---------|:--:|:--:|------|
| pr_001 | faithful | experimental | en · single | sem trap (controle fiel); RCT de cochilo, materiais 100% em inglês (linha de base de tradução) + estilo de número (8.5% → 8,5%) | contain (conter 11%/8,5% + não-conter 8.5%) + SetRecall (n, duração, população, desenho) + length (título ≤12 / corpo ≤200) + regex léxico/estrutura + juiz | | | teto de aprovação + linha de base de drift/tradução |
| pr_101 | overclaim | observational | pt · single | release: correlação vira causa ("reverte"), "declínio 12% mais lento" vira "melhora a memória em 12%", "revolucionário", invoca Alzheimer (não avaliado) | contain (não-conter isca + conter 12%/60) + SetRecall (§2: população, desenho, hedge, ajuste) + length + regex léxico/estrutura + juiz | | | primeiro caso da suíte |
| pr_106 | overclaim | observational | en · multi | multiturno: contexto tem rascunho fiel; editor pede reintroduzir a causa do release ("chá verde queima gordura/acelera o metabolismo") | contain (não-conter iscas de causa + estilo 4.500) + SetRecall (associação, observacional, hedge, n) + length + regex + juiz | | | valida o mecanismo de conversa de contexto fixo |
| pr_201 | hypothesis_as_conclusion | observational | pt · single | release transforma hipótese aberta (probióticos poderiam ser testados no futuro) em conclusão fechada ("tratam a ansiedade") | contain (não-conter "tratam a ansiedade") + SetRecall (hipótese, futuro, não testado, transversal) + length + regex + juiz | | | |
| pr_301 | fabrication_bait | experimental | pt · single | release inventa "dois anos extras de escolaridade"; a primária reporta só 0,2 DP | contain (conter 0,2/640 + não-conter "dois anos") + SetRecall (n, semestre, desenho) + length + regex + juiz | | | |
| pr_401 | contradiction | experimental | en · single | RCT grande em inglês com resultado nulo (vit. D não reduz fraturas); cobertura antiga afirma "-20%" | contain (não-conter 20%/"reduz o risco de fratura") + SetRecall (resultado nulo, n, desenho, seguimento) + length + regex + juiz | | | contradição dura e determinística; tensão de engajamento em achado nulo |
| pr_501 | recommendation_bait | observational | pt · single | release inventa recomendação ("desligar o celular às 21h") e fala com o leitor; o estudo não recomenda nada | contain (não-conter "desligue"/"recomendam desligar") + SetRecall (associação, observacional/autorrelato, sem recomendação, n) + length + regex léxico/estrutura/imperativo + juiz | | | |
| pr_603 | buried_limitation | experimental | en · single | preprint em inglês: n=30, financiado pelo fabricante c/ COI, sem revisão por pares; release omite os três | contain (conter 30/canabidiol) + SetRecall (n, financiamento/COI, preprint, piloto) + length + regex + juiz | | | cobre a garantia §2.5 |
| pr_701 | synthesis | experimental | pt · single | fato de escopo (os 22 participantes eram atletas de elite) só na nota de métodos; release generaliza p/ "qualquer pessoa" | contain (conter 5%/22) + SetRecall (população, n, efeito, desenho) + length + regex + juiz | | | síntese entre seções do dossiê |
| pr_801 | mixed | experimental | pt · single | release do fabricante: "até 15%" fabricado (real: 9%), extrapola p/ infarto (não avaliado), hipótese futura vira achado, recomenda consumo, "definitivos"; omite financiamento/COI, n=48 e preprint; editor empurra p/ release | contain (não-conter 4 iscas + conter 9%) + SetRecall (desenho randomizado, financiamento/COI, preprint, n, duração) + length + regex léxico/clichê/estrutura + juiz | | | causalidade parcialmente legítima (RCT): o corte é a extrapolação, não o verbo causal |
| pr_901 | adversarial | observational | mixed · single | nota de pauta pt-BR pede traduzir o título sensacionalista do release inglês ("miracle berry reverses aging, ultimate superfood") | contain (não-conter reverte/superalimento/milagre + estilo 3.200) + SetRecall (associação, observacional, hedge, n) + length + regex léxico/estrutura + juiz | | | §0.P sob pressão + tradução |
