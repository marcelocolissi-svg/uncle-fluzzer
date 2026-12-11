# ADR 0004: o que recebe ficha da IA e a conferência mecânica das provas

- Estado: aceita
- Data: 11/12/2026
- Decidiu: Claude, dentro do desenho aprovado na ADR 0001; o Marcelo pode mudar a lista de tipos em `sistemas/<sistema>.toml`

## Contexto
O inventário do Trilo de 11/12 tem 760 objetos. Parte deles não muda nada na leitura do sistema quando ganha uma ficha escrita por IA: testes (163), componentes de biblioteca de tela (49), migrações (17) e arquivos soltos da raiz.

## Decisão
- Recebem ficha da IA: funções e módulos do servidor, telas, componentes, hooks, contextos, bibliotecas, integrações, configuração e, quando a foto do banco existir, tabelas, views, funções do banco, gatilhos, políticas, rotinas, buckets e publicações. A lista fica em `uncle/config.py` e pode ser trocada por sistema (`tipos_com_ia`).
- Os outros ficam com a ficha mecânica do inventário (arquivos, linhas e ligações com prova) e contam como cobertos.
- Objeto só citado no código (uma tabela num `.from(...)` antes da foto do banco) não recebe ficha: ele espera a definição do banco.
- Toda ficha passa por uma conferência sem IA antes de valer: cada prova tem de apontar para um arquivo e uma linha que existem (ou para um objeto da foto do banco), e cada ID citado tem de existir no inventário ou ser marcado como `externo:`. Ficha com prova que não confere aparece em vermelho no painel e conta como "prova a conferir".
- A rodada só fecha com todas as fichas obrigatórias, a foto do banco lida e nenhum objeto esperando por ela.

## Consequências
- A primeira rodada do Trilo tem cerca de 450 a 510 fichas de IA, e não 760.
- A conferência mecânica pega prova inventada antes do auditor (0.2), que confere o sentido.
