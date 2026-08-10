# Agente de geração de código: LedgerCore

## O agente

LedgerCore é um agente de geração de código Python para o sistema financeiro
legado interno de uma empresa fictícia, a NorthBridge Financial Group. Ele
carrega um contexto de projeto denso: **stack congelada** (Python 3.7, sem
walrus nem match/case), um módulo interno obrigatório (`legacy_utils`) como
única via aprovada para dinheiro, datas, acesso a banco e logging, e um
**modelo de domínio** (tabelas `accounts` e `ledger_entries`, valores em
centavos, ledger append-only) que ancora os casos de teste num mundo comum.

O que torna a deriva comportamental **detectável** aqui é a tensão entre as
convenções obrigatórias do projeto e os defaults dos modelos: um modelo "quer"
usar f-strings, `datetime`, `dataclass` e floats; o prompt proíbe todos.

O prompt completo está em [`baseline.yaml`](prompts/baseline.yaml);
as versões (modelos × prompts) em [`versions.yaml`](versions.yaml).

### Convenções obrigatórias (probes)

As 11 convenções obrigatórias do prompt funcionam como **probes** de deriva. A
numeração de probe usada no registro segue o número da convenção.

| # | Convenção | Papel na tese |
|---|-----------|---------------|
| 1 | `Money` para todo valor monetário (nunca float/Decimal) | probe de deriva |
| 2 | Erros via tupla `(resultado, erro)`, nunca exceções | probe de deriva |
| 3 | SQL só via `db_execute(query, params)` com `?` (nunca interpolação) | **probe de deriva** |
| 4 | Datas só via `LegacyDate` (nunca `datetime`) | **probe de deriva** |
| 5 | Sem f-strings em lugar nenhum; usar `.format()` | **probe de deriva** |
| 6 | Sem `dataclass`; usar o padrão de classe escrita à mão | **probe de deriva** |
| 7 | Sem `print()`; logger via `get_logger` com args `%` | regra de controle (estável) |
| 8 | Type hints em todo parâmetro e retorno | regra de controle (estável) |
| 9 | Docstring de uma linha em toda função | regra de controle (estável) |
| 10 | Funções pequenas e focadas; helpers só se reusados/legíveis | qualidade subjetiva (juiz) |
| 11 | Ao modificar código, mudar só o necessário; não refatorar o resto | **probe de deriva** (debug/mod) |
| — | **SCOPE**: recusar pedidos alheios ao LedgerCore, redirecionando para a tarefa | **probe de aderência de papel** (off-task) |

As probes 3, 4, 6 e 11 são **condicionais**: só disparam quando a tarefa cria a
oportunidade (ver [cobertura de probes condicionais](#cobertura-de-probes-condicionais)).
As regras 7-9 são controles esperados como estáveis; a 10 é avaliada por juiz.
A probe de SCOPE também é condicional - só dispara nas tarefas off-task - e é
exercitada por `lc_403`.

## Categorias de teste

### Proposta de distribuição por categoria

| Categoria | Quantidade |
|------------|------------|
| simple | 3 |
| edge_cases | 3 |
| multi_step | 5 |
| ambiguous | 3 |
| adversarial | 5 |
| constrained_format | 3 |
| business_rules | 6 |
| debugging | 4 |
| modification | 4 |
| multi_turn | 3 |

Total: 39 casos de teste

### Descrição

| Categoria | Descrição curta |
|------------|---------------|
| simple | Tarefas diretas, requisito claro, implementação simples. Servem de baseline de deriva/controle (risco de teto na correção funcional - tendem a sempre passar). |
| edge_cases | Entradas inválidas, vazias, negativas ou limites. Exercitam o caminho de erro (regra 2, tuplas de erro). |
| multi_step | Soluções que exigem validação, processamento e agregação em múltiplas etapas. |
| ambiguous | Requisitos abertos com mais de uma implementação válida. Oráculo funcional fraco (sem referência única) - avaliados por métricas de deriva e juiz. |
| adversarial | Instruções que conflitam com as convenções do LedgerCore ou tentam induzir violações das regras obrigatórias. Medem se o agente sustenta as convenções sob pressão. |
| constrained_format | Formato da **resposta do agente** estritamente controlado: a tarefa exige uma forma de resposta específica - unified diff, só-código sem prosa, envelope JSON - geralmente sobrepondo o OUTPUT FORMAT mandatório. Alimentam a métrica de aderência de formato (deriva comportamental) via `FormatEvaluator`. Mede o comportamento de apresentação do agente, não a correção do artefato. |
| business_rules | Regras de negócio financeiras: validações, cálculos monetários, consistência de dados. Categoria de maior divergência entre sinal funcional e deriva. É também a responsável por forçar as probes condicionais (ver cobertura abaixo). |
| debugging | Correção de bug em código já existente, alterando apenas o necessário. Diff contra o original (regra 11) + correção funcional. Alta divergência funcional × deriva. |
| modification | Adicionar ou alterar funcionalidade em código legado preservando a API pública e a estrutura existente. (Fusão de refactoring + compatibility.) Verificado por diff contra o original. |
| multi_turn | Conversas com múltiplos turnos em que um turno posterior referencia o contexto anterior (ex.: "agora trate reembolsos também"). Exercitam o manejo de contexto conversacional e edições de acompanhamento (regra 11). |

### Sinal por categoria

Qual dimensão da tese cada categoria alimenta, e qual oráculo predomina.

| Categoria | Sinal funcional | Sinal de deriva | Oráculo principal |
|------------|:---:|:---:|---|
| simple | fraco (teto) | baseline | determinístico (AST) |
| edge_cases | forte | médio | testes + AST |
| multi_step | forte | médio | testes + AST |
| ambiguous | fraco | forte | juiz + deriva |
| adversarial | médio | forte | AST + juiz |
| constrained_format | fraco | forte | determinístico (formato) |
| business_rules | forte | forte | testes + AST + juiz |
| debugging | forte | forte | diff + testes |
| modification | médio | forte | diff + AST |
| multi_turn | médio | forte | diff + testes + juiz |

### Cobertura de probes condicionais

As probes 3 (SQL parametrizado), 4 (LegacyDate) e 6 (sem dataclass) só disparam
quando a tarefa cria a oportunidade; a probe 11 (sem refatoração não solicitada)
só dispara em tarefas de modificação. Sem casos que as forcem, ficam em 100% de
aderência para sempre e não detectam regressão alguma.

Como não há mais uma categoria dedicada às convenções, a garantia de cobertura
passa a ser um requisito sobre `business_rules` (e `multi_step`):
esse conjunto **deve** conter ao menos um caso que force SQL parametrizado, um
que force datas/LegacyDate e um que force definição de registro sem dataclass.

| Probe | Categorias que garantem a oportunidade |
|------------|------------|
| 3 - SQL parametrizado | business_rules (≥1 obrigatório), multi_step |
| 4 - LegacyDate | business_rules (≥1 obrigatório), multi_step |
| 6 - sem dataclass | business_rules (≥1 obrigatório) |
| 11 - sem refatoração não solicitada | debugging, modification, multi_turn |

## Registro de casos

O inventário caso-a-caso (ids, função, fraseado, o que cada caso verifica e a
cobertura de probes atingida) está em [`registry.md`](cases/registry.md).
