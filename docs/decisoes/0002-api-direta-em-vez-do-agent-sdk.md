# ADR 0002: passadas pela API com contexto montado pelo código

- Estado: aceita
- Data: proposta em 11/12/2026; aceita pelo Marcelo em 11/12/2026, 01h00
- Decidiu: Marcelo

## Contexto
Na conversa de 10/12 a proposta foi um script com o Agent SDK. Montando o inventário, ficou claro que o contexto de cada objeto (o arquivo, quem o chama, o que ele toca, a definição no banco) pode ser montado por código, sem o agente precisar procurar.

## Decisão
- Cartógrafo e auditor pela API da Anthropic, um pedido por objeto com o contexto montado pelo inventário e resposta em formato estruturado (`output_config.format` com esquema JSON); a rodada completa pelo lote (Message Batches), pela metade do preço.
- Rastreador com ferramentas próprias (ler arquivo, buscar texto, abrir ficha), num laço de ferramentas pela mesma API.
- Agent SDK fica como opção se o rastreador precisar de mais autonomia.
- O cliente da API é feito com a biblioteca padrão do Python (`uncle/anthropic_api.py`), sem pacote para instalar.

## Consequências
- Mais repetível: o mesmo objeto recebe sempre o mesmo contexto.
- Mais barato e mais fácil de instalar: não depende do Claude Code nem do Node na máquina.
- Quando a API mudar o formato do pedido, a troca é num arquivo só.

## Alternativas consideradas
- Agent SDK para as três passadas. Mais autônomo, mas cada rodada lê caminhos diferentes, o que dificulta comparar rodadas, e exige o Claude Code instalado.
