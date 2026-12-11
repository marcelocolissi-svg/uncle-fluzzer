# ADR 0001: ferramenta separada, inventário sem IA, três passadas e catálogo como fonte única

- Estado: aceita
- Data: 11/12/2026, 00h08
- Decidiu: Marcelo
- Fonte: chat da operação do Trilo, de 10/12, 23h45, a 11/12, 00h09

## Contexto
O Trilo acumulava defeitos que ninguém via (ver [origem](../origem.md)). O Marcelo pediu um mapeamento completo, repetível, com painel visual, rodando no computador dele, e que a primeira rodada fosse tripla.

## Decisão
- Ferramenta separada do Isaac Fluzzer, com repositório e painel próprios, reaproveitando dele o visual, o ícone sem janela de comando e a proteção de versão. Se uma travar, a outra segue.
- Inventário sem IA como base e como medida de cobertura.
- Três passadas com métodos diferentes (cartógrafo, auditor e rastreador) na primeira rodada; nas seguintes, só o que mudou, sempre com auditor.
- Catálogo estruturado como fonte única; páginas, C4 e diagramas gerados.
- Roda no computador do Marcelo por enquanto, numa pasta da área de trabalho.

## Consequências
- O mapa só é dado como completo quando a cobertura mecânica fecha, e isso não depende de memória de ninguém.
- A foto do banco precisa morar no repositório do sistema; no Trilo, ela veio de uma ficha do Lovable em 11/12.
- O custo da primeira rodada é o maior; as seguintes custam o tamanho da mudança.

## Alternativas consideradas
- Fluxo dentro do Isaac. Recusado pelo Marcelo: o mapeador não pode depender da estabilidade do Isaac.
- Claude Code com chave de API, rodado à mão. Mais simples, mas não repete sozinho nem tem painel.
