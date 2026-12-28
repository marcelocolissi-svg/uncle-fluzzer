# Visão geral

## Princípio

Separar o que é mecânico do que é interpretação. O mecânico (listar, ligar por referência literal, contar, comparar versões) é código comum, que dá o mesmo resultado toda vez e não erra por cansaço. A IA entra só onde é preciso ler e entender, e nunca é a única a afirmar algo: toda afirmação leva prova, e a prova é conferida.

## Peças

| Peça | O que faz | Versão |
|---|---|---|
| Inventário | Lista todos os objetos do repositório e da foto do banco e as ligações literais entre eles, com arquivo e linha | 0.0 |
| Cobertura | Compara o inventário com as fichas; rodada que deixa objeto sem ficha não fecha | 0.1, feito |
| Cartógrafo | Escreve a ficha de cada objeto (o que faz, quem chama, o que dispara, estado, prova) pela API, direto ou em lote, e cada prova passa por conferência mecânica | 0.1, feito |
| Auditor | Outro agente, sem ver o raciocínio do cartógrafo, confere cada afirmação na fonte | 0.2 |
| Rastreador | Percorre os fluxos de negócio de ponta a ponta e aponta o passo sem dono ou desligado | 0.2 |
| Conferência de uso | Sem IA: acha a linha que usa cada import, anda das entradas (main da frente e funções do servidor) e decide as fichas que a auditoria deixou "desconhecido" ([ADR 0007](../decisoes/0007-conferencia-de-uso-sem-ia.md)) | 0.2.5 |
| Gerador de visões | Gera do catálogo as visões: na 0.3.0, os fluxos em BPMN 2.0 e o mapa mental interativos, com o caminho até a origem ([ADR 0008](../decisoes/0008-visoes-interativas-sem-ia.md)); depois as páginas, as visões C4 e a publicação | 0.3 |
| Painel | Janela local com a rodada ao vivo, o mapa navegável, as divergências e o custo | 0.1 (rodada, cobertura, mapa e fichas), 0.2 e 0.3 |
| Agenda | Rodada por mudança no repositório e uma por noite para o banco | 0.4 |

## Fontes de um sistema

1. O repositório (clone local), lido arquivo por arquivo.
2. A foto do banco, gerada no próprio repositório do sistema (`docs/banco/catalogo.json` no Trilo): tabelas, colunas, restrições, índices, políticas, funções inteiras, gatilhos, rotinas, publicações e buckets, sem dado de linha e sem segredo.

## Saídas

- `saida/<sistema>/<rodada>/` na máquina: `inventario.json` e `inventario.md`, `fichas/` (uma por objeto), `cartografo.json` (modelo, modo, custo, lote), `auditorias/` e `auditor.json`, `fluxos/` e `rastreador.json` e, na 0.2.5, `uso.json` (a conferência de uso).
- O mapa publicado (catálogo e visões geradas) vai para o repositório do sistema mapeado, em `docs/arquitetura/mapa/`, por pedido de junção.
- Uma cópia do resumo vai para o vault, na operação do sistema.

## Padrões adotados

- **Catálogo como fonte única** (como o catálogo de serviços do Backstage): um registro estruturado por objeto, com ID estável.
- **Modelo C4** para as visões: contexto, contêineres, componentes e, no último nível, as fichas.
- **BPMN** para os fluxos de negócio, com cada passo apontando para o ID do objeto que o executa.
- **ADR** para as decisões, como no Isaac.
- **Documentação como código**: tudo em Markdown e Mermaid, versionado.
