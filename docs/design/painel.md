# Design do painel

Última revisão: 12/12/2026, versão 0.3.0. Segue a linguagem do painel do Isaac, aprovada pelo Marcelo em 09/12 no Claude Design ([ADR 0003](../decisoes/0003-painel-na-linha-do-isaac.md)).

## Princípios

- **Cada cartão responde a uma pergunta.** A rodada está em que passo? Quanto do sistema já tem ficha? O que o inventário já achou de errado sem IA? O que é cada peça e quem a chama?
- **A cor é estado.** Verde é feito ou ligado, amarelo é rodando agora ou desligado de propósito, azul é esperando (o banco, ou o estado desconhecido), laranja é pausado, vermelho é falha, quebrado ou prova que não confere. Violeta só na marca.
- **Nada pago sem teto.** O botão do cartógrafo mostra a estimativa por modelo e só roda com um teto em dólares que cubra a estimativa; no modo direto ele para sozinho ao chegar no teto.
- **Toda afirmação mostra a prova**, com "confere" ou "prova não confere" ao lado.

## Cores e tipografia

As mesmas do Isaac: fundo `#0B0F14`, cartões `#121821`, linhas `#1F2A38`, texto `#E6EDF3`, apoio `#8B98A7`; marca `#A78BFA`; agora `#FBBF24`, feito `#34D399`, esperando `#60A5FA`, pausado `#FB923C`, falha `#F87171`. Títulos e números em Space Grotesk, texto em Inter, embutidas em `uncle/painel/fontes/` com as licenças OFL.

## Estrutura da tela

1. **Topo:** marca, versão, escolha da rodada, a situação do repositório (commit do clone), da foto do banco e da chave da API, o selo AO VIVO e o botão Desligar. Uma faixa amarela avisa quando falta a chave ou quando o clone andou depois da rodada.
2. **Rodada:** os cinco passos (inventário, cobertura, cartógrafo, auditor e rastreador, os dois últimos na 0.2), os botões e o andamento do cartógrafo (fichas, custo real contra o teto, tokens, provas a conferir, situação do lote).
3. **Cobertura:** anel com o percentual das fichas obrigatórias, por que a rodada não fecha e uma barra por tipo de objeto.
4. **Mapa:** todos os objetos com busca, filtro por tipo e por situação, quantos chegam e quantos saem; o clique abre a gaveta com a ficha, as provas, as ligações (navegáveis) e os arquivos.
5. **Divergências do auditor:** vereditos, estado errado (com as resolvidas pela conferência de uso contadas à parte), o resumo da conferência de uso, a lista "para olhar" (onde o código discorda da auditoria) e as divergências, as de estado primeiro. Na gaveta, o resultado da conferência de uso aparece abaixo do veredito do auditor, com a prova e o caminho desde a entrada; a borda segue a cor do estado (verde ligado, cinza sem uso, azul desconhecido).
6. **Visões** (0.3.0): duas abas. Fluxos em BPMN, com raias por peça (cabeçalho preso à esquerda), tarefas com a barra da cor do estado da peça, falhas como círculos vermelhos numerados na borda da tarefa e, ao selecionar, o que vem depois esmaecido; painel lateral com a falha, o código com as linhas marcadas e o caminho desde o início. Mapa mental, em pílulas com a bolinha do estado e o selo vermelho de falhas, curvas finas entre os nós, tracejado para import sem uso e branco para o caminho até a origem. Nenhuma cor nova: a mesma regra (verde ligado, azul desconhecido, cinza sem uso, vermelho falha).
7. **Avisos mecânicos** e **Acontecimentos**.
