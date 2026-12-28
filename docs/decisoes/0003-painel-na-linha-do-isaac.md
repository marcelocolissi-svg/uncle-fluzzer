# ADR 0003: painel local na linha do Isaac, aberto pelo ícone

- Estado: aceita
- Data: 11/12/2026, 01h00
- Decidiu: Marcelo (o desenho e o pedido de tela em vez de janela de comando, em 10/12 às 23h57); Claude (a forma)

## Contexto
O Marcelo pediu uma tela que mostre o que está acontecendo, como no Isaac, e não só a janela de comando. Perguntado se o painel seria desenhado antes no Claude Design ou seguiria o desenho do Isaac, aprovado em 09/12, ele escolheu o do Isaac.

## Decisão
- O painel reaproveita a linguagem do painel do Isaac ([design do Isaac](https://github.com/marcelocolissi-svg/isaac-fluzzer/blob/main/docs/design/painel.md)): fundo escuro, cor como estado, Space Grotesk e Inter embutidas, selo AO VIVO. A marca é o U no quadrado violeta. Detalhe em [design/painel.md](../design/painel.md).
- O ícone Uncle Fluzzer roda `pythonw -m uncle app`, que liga o servidor em segundo plano (se ainda não estiver ligado) e abre o painel numa janela própria do Edge ou do Chrome. Fechar a janela não desliga nada; o botão Desligar desliga.
- O servidor atende só em 127.0.0.1, na porta 8766 (o Isaac usa a 8765), e usa só a biblioteca padrão do Python.

## Consequências
- Instalação de uma vez só e depois só o ícone ([operação](../operacao/instalar-e-usar.md)).
- O que o servidor escreveria na tela vai para `estado/uncle-servidor.log`.
- Se um dia houver design system definitivo da Fluzzer, o painel herda tipografia e espaçamento e mantém as cores de estado, como o do Isaac.

## Alternativas consideradas
- Desenhar antes no Claude Design: tela sob medida, mas o painel esperaria o desenho. Fica para quando o mapa navegável crescer (visões C4 e fluxos, na 0.3).
- FastAPI e uvicorn, como no Isaac: o Uncle não precisa de banco nem de muitas rotas, e a biblioteca padrão dispensa instalar pacote.
