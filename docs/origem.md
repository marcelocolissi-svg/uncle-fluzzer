# Origem

Em 10/12/2026, depois de um dia de evento com a atendente do Trilo no ar, o Marcelo se irritou com a arquitetura do Trilo: cada melhoria virava um parto, os leads não saíam etiquetados nem viravam negócio, e não havia confiança para mudar nada. A auditoria daquela noite mostrou por quê:

- 40 dos 67 contatos que conversaram com a atendente não tinham negócio, por uma corrida entre os avisos `conversation.started` e `message.received` do Zernio, presente desde o código original do remix (07/11);
- o pipeline tinha oito etapas e nenhuma andava sozinha;
- automações e campanhas existiam na tela sem rotina que as disparasse;
- a lógica do banco (funções, gatilhos, políticas, rotinas) vivia só no banco, fora do GitHub.

Havia um mapa de 30/11, de 240 KB, que contou 110 tabelas, 123 funções e 69 gatilhos, mas não seguiu o que cada peça faz, e 13 versões do código depois ele já estava velho. Às 23h53 o Marcelo pediu um mapeamento completo, detalhe por detalhe, que pudesse ser repetido; às 23h57 decidiu que rodaria no computador dele, com painel visual como o do Isaac Fluzzer; às 00h01 pediu que a primeira rodada fosse tripla (mapear, auditar e confirmar) e que a documentação seguisse as melhores práticas de engenharia de software. Às 00h08 escolheu ferramenta separada do Isaac, com o nome Uncle Fluzzer.
