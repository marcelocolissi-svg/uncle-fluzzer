# 0008. Visões interativas geradas sem IA: fluxos em BPMN 2.0 e mapa mental

Data: 12/12/2026. Estado: aceita (pedido do Marcelo em 12/12, 14h44: "esses fluxos devem ser expansíveis e interativos para que eu possa investigar as falhas a fundo desde a origem").

## Contexto

Depois da auditoria e da conferência de uso, o Uncle sabe o que cada peça faz, quem a aciona e onde os seis fluxos de negócio falham, mas tudo isso aparecia em listas e textos. O Marcelo pediu uma visão mais visual, em BPMN ou como mapa mental, em que desse para partir de uma falha e chegar até a origem dela. O roteiro já previa visões geradas na 0.3.

## Decisão

1. **Tudo sai do disco, sem IA e sem custo** (`uncle/visoes.py`): inventário, estados (ficha, auditoria e conferência de uso), imports usados de verdade (`uso.json`, que passa a guardar o resultado de cada import) e os relatórios do rastreador.
2. **Fluxo em BPMN 2.0.** Cada passo do rastreador vira uma tarefa, numa raia por peça; início e fim são eventos. A peça que o rastreador escreveu em texto livre ("servidor.x (autorização)", um caminho de arquivo, uma frase) é ligada ao objeto do inventário pelo primeiro id, arquivo ou nome único que ela cita, ou, sem isso, pela prova. Cada ponto de falha é preso ao passo da mesma peça cujas linhas estão mais perto; sem peça em comum, ao passo que cita o mesmo arquivo; sem nada, fica "sem passo certo" e aparece à parte. No arquivo `.bpmn`, a falha é um evento de erro de borda na tarefa, com nota; o arquivo traz o diagrama (posições) e abre no Camunda Modeler e no bpmn.io.
3. **No painel, desenho próprio em SVG**, sem biblioteca de fora (o painel continua só com a biblioteca padrão do lado do servidor e sem internet). Zoom, arrastar, cabeçalho das raias preso à esquerda. Cada passo abre o texto, a prova com o trecho do código e as linhas marcadas e a ficha da peça, e se expande para mostrar o que a peça aciona. Cada falha mostra o efeito no lead, o código exato e esmaece o que vem depois dela, deixando à vista o caminho desde o início do fluxo.
4. **Mapa mental.** Modo sistema: camadas (telas, componentes, hooks, bibliotecas, funções do servidor, código compartilhado, tabelas, funções do banco, gatilhos, rotinas, buckets), com grupos por pasta onde a camada é grande e cada peça na cor do estado; testes e migrações ficam fora. Modo peça: quem aciona a peça à esquerda e o que ela aciona à direita, cada nó expansível, import só de tipo ou sem uso em linha tracejada, testes escondidos por padrão.
5. **Origem**, calculada por busca em largura de trás para a frente, só por ligações que acionam de verdade: a entrada da frente (`main.tsx`), uma rotina agendada, uma função do servidor chamada de fora (sem verificação de JWT ou com webhook, callback ou inbound no nome) ou algo que nada aciona. Até quatro caminhos, os mais curtos; o painel abre o mapa ao longo deles e os pinta de branco. A tabela aciona os gatilhos e as publicações dela (o sentido do inventário é invertido nessas duas ligações).
6. **Trecho de código** por uma rota que só lê arquivos do inventário, no clone da rodada, e avisa quando o arquivo mudou desde o inventário.
7. A rota `/api/fluxo` procurava o relatório por outro nome de arquivo desde a 0.2.0 e não achava; foi corrigida.

## Consequências

Nos seis fluxos do Trilo, todas as peças dos passos foram ligadas a objetos do inventário e 69 das 73 falhas ficaram presas a um passo; as outras 4 aparecem como "sem passo certo". Os seis arquivos `.bpmn` passaram pelo leitor do bpmn.io (bpmn-moddle) sem aviso e foram desenhados pelo bpmn-js; essas duas ferramentas só rodaram no desenvolvimento, como verificação. A regra de origem por nome de função é uma heurística, dita na tela como "função chamada de fora".

## Alternativas

- **bpmn-js no painel.** Desenha BPMN padrão, mas exigiria biblioteca de fora ou internet e não deixa expandir o que a peça aciona nem ligar ao código e às fichas.
- **Mermaid.** Bom para documentação estática, ruim para expandir, investigar e abrir o código.
- **Uma passada de IA para desenhar os fluxos.** Caro e desnecessário: o rastreador já entregou os passos e as falhas com prova.
