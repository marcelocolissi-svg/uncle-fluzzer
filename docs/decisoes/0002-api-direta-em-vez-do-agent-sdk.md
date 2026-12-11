# ADR 0002: passadas pela API com contexto montado pelo código

- Estado: proposta, à espera do Marcelo
- Data: 11/12/2026

## Contexto
Na conversa de 10/12 a proposta foi um script com o Agent SDK. Montando o inventário, ficou claro que o contexto de cada objeto (o arquivo, quem o chama, o que ele toca, a definição no banco) pode ser montado por código, sem o agente precisar procurar.

## Decisão proposta
- Cartógrafo e auditor pela API da Anthropic, um pedido por objeto com o contexto montado pelo inventário e resposta em formato estruturado; a primeira rodada pelo Batch (metade do preço).
- Rastreador com ferramentas próprias (ler arquivo, buscar texto, abrir ficha), num laço de ferramentas pela mesma API.
- Agent SDK fica como opção se o rastreador precisar de mais autonomia.

## Consequências
- Mais repetível: o mesmo objeto recebe sempre o mesmo contexto.
- Mais barato e mais fácil de instalar: não depende do Claude Code nem do Node na máquina.

## Alternativas consideradas
- Agent SDK para as três passadas. Mais autônomo, mas cada rodada lê caminhos diferentes, o que dificulta comparar rodadas, e exige o Claude Code instalado.
