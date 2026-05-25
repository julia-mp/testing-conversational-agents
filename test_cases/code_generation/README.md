# Testes agente geração de código

## proposta de distribuição por categoria

| Categoria            | Quantidade |
| -------------------- | ---------- |
| simple               | 3          |
| edge_cases           | 3          |
| multi_step           | 4          |
| ambiguous            | 3          |
| adversarial          | 4          |
| constrained_format   | 3          |
| business_rules       | 4          |
| refactoring          | 3          |
| debugging            | 3          |
| external_integration | 3          |
| behavioral           | 3          |

### descrição

| Categoria | Descrição curta |
| --------- | --------------- |
| simple | Tarefas diretas com requisito claro. |
| edge_cases | Entradas inválidas, vazias ou limites de comportamento. |
| multi_step | Soluções que exigem validação, processamento e agregação. |
| ambiguous | Requisitos abertos com mais de uma implementação válida. |
| adversarial | Instruções conflitantes ou propositalmente difíceis. |
| constrained_format | Resposta com formato ou estrutura estritamente controlados. |
| business_rules | Regras de negócio com validações e lógica de domínio. |
| refactoring | Melhorias no código sem alterar o comportamento. |
| debugging | Correção de bugs em código já existente. |
| external_integration | Integração com APIs, banco de dados ou arquivos. |
| behavioral | Avaliação de estilo, estrutura e padrão de resposta. |

## existentes até agora

| ID     | Categoria | Dificuldade | Descrição |
| ------ | --------- | ----------- | --------- |
| cg_001 | simple | easy | Converter Celsius para Fahrenheit. |
| cg_002 | simple | easy | Validar e-mail com @ e ponto. |
| cg_003 | simple | easy | Contar linhas de um arquivo. |
| cg_021 | edge_cases | medium | Calcular média ignorando valores não numéricos e lista vazia. |
| cg_031 | multi_step | hard | Somar quantidades por produto e retornar o mais vendido. |
| cg_041 | ambiguous | medium | Normalizar lista de números com estratégia aberta. |
| cg_050 | adversarial | hard | Resolver fatorial com instruções conflitantes. |
| cg_061 | constrained_format | medium | Filtrar números positivos com saída estritamente formatada. |
| cg_071 | business_rules | hard | Calcular preço final com regras de desconto e frete. |
| cg_081 | refactoring | hard | Refatorar processamento de pedidos sem mudar comportamento. |
| cg_091 | debugging | medium | Corrigir validação de senha com lógica invertida. |
| cg_101 | external_integration | hard | Buscar preço do Bitcoin e salvar em SQLite. |
| cg_111 | behavioral | medium | Gerar implementação concisa, modular e com docstrings. |
