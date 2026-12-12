# Decisões (ADR)

Cada decisão de arquitetura é um registro curto: contexto, decisão, consequências e alternativas. Registro aceito não é editado; se a decisão mudar, um registro novo substitui o antigo.

| Nº | Decisão | Estado |
|---|---|---|
| [0001](0001-ferramenta-separada-e-desenho.md) | Ferramenta separada do Isaac, inventário sem IA, três passadas e catálogo como fonte única | aceita |
| [0002](0002-api-direta-em-vez-do-agent-sdk.md) | Passadas pela API da Anthropic com contexto montado pelo código, e não pelo Agent SDK | aceita em 11/12 |
| [0003](0003-painel-na-linha-do-isaac.md) | Painel local na linha do Isaac, aberto pelo ícone, só com a biblioteca padrão | aceita em 11/12 |
| [0004](0004-escopo-da-ia-e-conferencia-das-provas.md) | O que recebe ficha da IA e a conferência mecânica das provas | aceita em 11/12 |
| [0005](0005-foto-do-banco-fora-do-lovable.md) | Foto do banco gerada pelo conector do banco, conferida por md5, guardada fora do repositório do Trilo até decisão | aceita em 11/12 |
| [0006](0006-auditor-e-rastreador.md) | Auditor por ficha (veredito e prova por item, vale só para a ficha que leu) e rastreador com ferramentas pela API, cache e teto, por fluxo de negócio | aceita em 11/12 |
| [0007](0007-conferencia-de-uso-sem-ia.md) | Conferência de uso sem IA: a linha que usa cada import e o alcance a partir das entradas decidem as fichas que a auditoria deixou "desconhecido" | aceita em 12/12 |
| [0008](0008-visoes-interativas-sem-ia.md) | Visões interativas sem IA: fluxos do rastreador em BPMN 2.0 (painel e arquivo .bpmn), mapa mental do sistema e de cada peça, caminho até a origem e trecho do código | aceita em 12/12 |
