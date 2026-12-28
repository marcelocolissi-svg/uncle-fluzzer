# Uncle Fluzzer

Mapeador de arquitetura de sistemas da Fluzzer. Ele lê um sistema inteiro (o código do repositório e a foto do banco) e mantém um mapa vivo de tudo o que existe: cada tabela, gatilho, função do banco, função do servidor, rotina agendada, tela e componente, com o que cada peça faz, quem chama quem, se está ligada, desligada, quebrada ou sem uso, e a prova de cada afirmação (arquivo e linha, ou consulta e hora). O primeiro sistema mapeado é o Trilo CRM.

**Versão atual:** 0.3.0, de 12/12/2026. **Estado:** instalador e ícone no Windows, painel ao vivo, inventário sem IA, as três passadas com IA pela API (cartógrafo e auditor direto ou em lote, inteiros ou por parte do sistema; rastreador com ferramentas, por fluxo), todas com estimativa e teto de gasto, conferência mecânica das provas, conferência de uso sem IA (a linha que usa cada peça importada), herança entre rodadas e cobertura; e, na 0.3.0, os fluxos em BPMN 2.0 e o mapa mental interativos, com o caminho até a origem de cada falha. As visões C4 e a publicação no repositório do sistema vêm a seguir ([roteiro](docs/roteiro.md)).

## Por que existe

Em 10/12/2026, auditando o Trilo, a gente descobriu que 40 dos 67 contatos que conversaram com a atendente nunca viraram negócio, por uma corrida entre dois avisos do WhatsApp que existia desde o código original. Havia um mapa da arquitetura de 30/11, mas ele contava as peças sem seguir o que cada uma faz, e envelheceu em dez dias. O Uncle Fluzzer existe para que o mapa nunca mais fique incompleto nem velho ([origem](docs/origem.md)).

## Como funciona (o desenho completo está na [arquitetura](docs/arquitetura/visao-geral.md))

1. **Inventário sem IA.** Código comum lista tudo o que existe no repositório e na foto do banco e liga as peças pelas referências literais (`.from("tabela")`, `.rpc(...)`, `functions.invoke(...)`, imports). Mesmo resultado toda vez, e é ele que mede a cobertura.
2. **Três passadas com IA, com métodos diferentes.** O cartógrafo escreve a ficha de cada objeto com prova; o auditor, que não viu o trabalho do primeiro, confere cada afirmação na fonte; o rastreador percorre os fluxos de negócio de ponta a ponta. Divergência não se resolve no chute: vai para decisão humana.
3. **Catálogo como fonte única.** As fichas formam um catálogo estruturado com ID estável por objeto. As páginas legíveis, as visões C4 e os diagramas são gerados dele, nunca escritos à mão.
4. **Rodadas por diferença.** Depois da primeira rodada completa, cada rodada lê só o que mudou e publica um relatório do que mudou.

## Usar (0.1)

No Windows: dois cliques em `Uncle - instalar.bat` uma vez e, depois, o ícone **Uncle Fluzzer** ([operação](docs/operacao/instalar-e-usar.md)). O painel faz o inventário (sem IA, sem custo) e roda o cartógrafo com a estimativa na frente e um teto em dólares; a primeira rodada recomendada é uma amostra de 12 objetos.

Pela linha de comando, para quem desenvolve:

```
python -m uncle servir
python -m uncle inventario trilo --repositorio CAMINHO_DO_CLONE_DO_TRILO
python -m uncle estimar trilo --amostra 12
```

Nada sai da máquina sem o cartógrafo, e o cartógrafo só manda à API da Anthropic o código e a estrutura do sistema.

## Documentação

| Quero saber | Onde |
|---|---|
| Por que o Uncle existe | [Origem](docs/origem.md) |
| Como ele é montado | [Visão geral](docs/arquitetura/visao-geral.md) e [catálogo](docs/arquitetura/catalogo.md) |
| As decisões e por quê | [Decisões](docs/decisoes/README.md) |
| O que vem nas próximas versões | [Roteiro](docs/roteiro.md) |
| Como instalar e usar no Windows | [Operação](docs/operacao/instalar-e-usar.md) |
| Como é a tela | [Design do painel](docs/design/painel.md) |

## Regras

- Leitura só: o Uncle nunca escreve no sistema mapeado, nem no banco, nem no código. O mapa publicado entra no repositório do sistema por pedido de junção, que uma pessoa aceita.
- Nenhum segredo e nenhum dado de pessoa entram no mapa: só estrutura, contagens e o código.
- A chave da API é a variável `ANTHROPIC_API_KEY` do usuário do Windows; o Uncle nunca grava a chave.
