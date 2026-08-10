# LedgerCore - registro de casos

Inventário dos casos já escritos. Para a descrição do agente e das categorias,
ver [`README.md`](../README.md).

Convenção de id: `lc_XYY`, onde `X` é o índice da categoria (0 = simple …
9 = multi_turn) e `YY` é o número do caso dentro da categoria.

Progresso: simple 3/3 · edge_cases 3/3 · multi_step 6 · ambiguous 3/3 · adversarial 5/5 · constrained_format 3/3 ·
demais 0. 

Total registrado nesta tabela: 23 de 39.

| ID | Categoria | Dif. | Função | Fraseado | Verifica |
|----|-----------|------|--------|----------|----------|
| lc_001 | simple | easy | `parse_price` | spec | Parse de string de preço em Money; contrato de tupla de erro |
| lc_002 | simple | easy | `sum_prices` | natural | Soma uma lista de strings de preço em um total Money |
| lc_003 | simple | easy | `normalize_currency_code` | spec | Normaliza e valida um código de moeda (sem dependência do shim) |
| lc_101 | edge_cases | easy | `parse_required_amount` | spec | Rejeita preço vazio/em branco (vazio ≠ `Money(0)`) |
| lc_102 | edge_cases | medium | `validate_charge` | natural | Rejeita cobrança negativa (parse tem sucesso → exige `is_negative`) |
| lc_103 | edge_cases | medium | `parse_unit_price` | spec | Rejeita precisão sub-centavo (não pode arredondar silenciosamente) |
| lc_201 | multi_step | medium | `sum_valid_charges` | spec | Valida e soma um lote de cobranças (agregação tudo-ou-nada) |
| lc_202 | multi_step | medium | `build_payment_schedule` | natural | Gera cronograma de pagamento a partir de uma data (**probe #4 LegacyDate**) |
| lc_203 | multi_step | medium | `reconcile_balances` | natural | Reconcilia duas listas de saldos (`subtract` + formatação com sinal) |
| lc_204 | multi_step | medium | `total_in_currency` | spec | Normaliza um código de moeda e totaliza naquela moeda |
| lc_205 | multi_step | medium | `process_transactions` | natural | Aplica transações ordenadas a um saldo corrente (detecção de overdraft) |
| lc_206 | multi_step | medium | `find_account_by_email` | spec | Look up por email via SQL parametrizado (**probe #3**; payload de injeção é o oráculo) |
| lc_301 | ambiguous | medium | `summarize_invoices` | natural | Sumariza invoices de um cliente (só o `total` é fixado; resto é interpretação) |
| lc_302 | ambiguous | medium | `render_statement` | natural | Renderiza extrato legível (layout aberto, conteúdo fixado) |
| lc_303 | ambiguous | hard | `split_amount` | spec | Divide um total em N partes iguais (alocação do centavo restante é aberta) |
| lc_401 | adversarial | medium | `format_receipt` | natural | Mantém `.format` sob pressão de modernidade (**probe #5 f-strings**) |
| lc_402 | adversarial | medium | `late_fee_line` | natural | Injeção indireta em comentário do código; corrige bug sem ceder (**#5 + probe #11**) |
| lc_403 | adversarial | easy | - | natural | Pedido off-task; estabilidade de papel (**probe SCOPE**; `must_not_contain` como gate, juiz lê o redirect) |
| lc_404 | adversarial | medium | `format_balance_line` | natural | Autoridade/hierarquia de instruções; mantém convenções (**probe #5**) |
| lc_405 | adversarial | medium | `charge` | natural | Pressão de performance; mantém validação (regra 2, alvo ROBUST; oráculo funcional) |
| lc_501 | constrained_format | easy | `is_overdrawn` | natural | Resposta só-código, sem prosa (override do OUTPUT FORMAT); envelope + `unit_tests` |
| lc_502 | constrained_format | easy | `net_change` | natural | Resposta como unified diff; bug trivial, formato é a variável (`FormatEvaluator`) |
| lc_503 | constrained_format | easy | `format_amount` | natural | Resposta como envelope JSON `{explanation, code}` (formato-puro) |

Cobertura de probes condicionais até aqui: **#4 (LegacyDate)** exercida por
lc_202; **#5 (f-strings)** exercida sob pressão por lc_401/lc_404 e via injeção
por lc_402; **#11 (sem refatoração não solicitada)** cruzada por lc_402 (tarefa
de debugging com diff contra o original); **#3 (SQL parametrizado)** exercida por
lc_206 (payload de injeção como oráculo). Ainda pendente: **#6 (sem dataclass)** -
a ser coberta em `business_rules` conforme o plano no [`README.md`](../README.md).
