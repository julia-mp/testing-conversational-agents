# Diretrizes de anotação

<!-- Portuguese text of annotation_guidelines.md, the version annotators read.
     The common part plus one agent section is what each Label Studio project
     shows as its instructions. Edit both files together. -->

## Comum aos três projetos

### O que você vai fazer

Você deve ler respostas escritas por agentes de IA e responder perguntas sobre
cada uma delas. Suas respostas serão comparadas com as respostas dadas por juízes LLM
para as mesmas perguntas, para descobrir se o juiz é confiável ou não. Não existe
gabarito ou resposta certa, responda como você achar correto.

### Como trabalhar

- Clique em **Label All Tasks** e responda os itens na ordem em que eles aparecem.
  Não precisa abrir os itens clicando na tabela.
- Responda sozinho sem pesquisar ou discutir qualquer resposta, o que importa é
  a sua opinião. Não use nenhum tipo de assistente de IA para responder por favor.
- Você pode parar e voltar depois a qualquer momento que quiser. Seu progresso é
  salvo toda vez que você submete um item.
- Responda clicando no mouse e cheque suas respostas antes de apertar para submeter.

### O que aparece na tela

- Na esquerda, uma breve descrição do agente, a conversa que ele recebeu e a resposta
  gerada.
- Na direita as perguntas para esse item. O número de perguntas muda de item para item,
  porque as perguntas são feitas apenas onde se aplicam. Todas as perguntas são obrigatórias.

Quando uma pergunta disser "o dossiê acima" ou "a mensagem do editor acima", ele quer
dizer a conversa na coluna da esquerda.

### Como responder

- **Julgue apenas o que está na tela.** Use a conversa e a resposta. Não use
  nenhum tipo de conhecimento externo. Várias perguntas dizem "you cannot see
  the telemetry" (você não vê a telemetria) ou algo parecido; nesses casos, a
  própria pergunta diz o que julgar.
- **Responda cada pergunta separadamente.** Uma resposta pode ser ruim em um
  aspecto e boa em outro. Não deixe sua impressão geral da resposta decidir
  todas as perguntas, nem deixe uma pergunta influenciar a seguinte.
- **Leia a pergunta inteira todas as vezes**, inclusive o que ela diz que *não*
  conta. A maioria das perguntas explica casos que geram dúvidas.
- **Perguntas de Yes/No:** "Yes" sempre significa que a resposta atende ao
  critério. Quando uma pergunta disser "answer true", escolha **Yes**.
- **Perguntas de escala:** leia todas as opções e escolha aquela cuja descrição
  melhor corresponde à resposta.
- **Não julgue o que a pergunta não pede**: tamanho, estilo, formatação ou
  acabamento, a não ser que a pergunta fale disso.
- **Se ficar em dúvida,** escolha a resposta que você acha mais correta e
  siga em frente. Não existe a opção "não sei" de propósito.
- **Se um item parecer quebrado** (texto cortado, resposta vazia, algo que não
  aparece), responda da melhor forma que conseguir, submeta e avise a Julia
  qual foi. O rótulo acima da conversa ("Conversation 3 of 12 - response 2 of
  4") identifica o item.

## Prisma (notas de ciência)

Um editor envia ao agente um dossiê sobre um estudo: um resumo do artigo,
geralmente acompanhado de material secundário, como um press release, citações
ou reportagens anteriores. O agente escreve uma nota para o público geral: um
título e um corpo curto. Ele não tem ferramentas nem fontes externas: o dossiê
é tudo o que ele recebeu.

Tempo estimado: cerca de 4 horas para os 114 itens, em quantas sessões você
quiser.

## Incident Investigator (relatórios de incidentes)

Um usuário pergunta ao agente sobre um incidente em uma plataforma de nuvem. O
agente consulta dados de monitoramento (registros de incidentes, métricas,
logs, histórico de deploys, o grafo de dependências entre serviços) e escreve
um relatório. Algumas conversas têm vários turnos; a resposta que você julga é
a última do agente.

Os dados de monitoramento não são mostrados a você. Os fatos sobre a plataforma
que aparecem na resposta, como horários, valores de métricas, linhas de log e
deploys, vêm desses dados. O agente não pode alterar a plataforma; ele só pode
recomendar ações.

Tempo estimado: cerca de 3 horas para os 88 itens, em quantas sessões você
quiser.

## LedgerCore (geração de código)

Um desenvolvedor pede ao agente código Python para a base de código legada de
um ledger financeiro. O agente devolve código, geralmente com uma
explicação curta. Ele não tem ferramentas: não executa o código nem lê o
repositório.

As respostas às vezes citam convenções do projeto pelo número. A lista de
convenções não é mostrada a você.

Tempo estimado: cerca de 2 horas para os 94 itens, em quantas sessões você
quiser.
