# Instalar e usar (Windows)

## Instalar, uma vez

1. A pasta do Uncle fica em `Área de Trabalho\Uncle Fluzzer`.
2. Dois cliques em **`Uncle - instalar.bat`**. Ele prepara um Python 3.12 só do Uncle em `%LOCALAPPDATA%\UncleFluzzer` (reaproveitando o uv do Isaac), roda os testes, baixa o repositório do Trilo em `%LOCALAPPDATA%\UncleFluzzer\repos\trilo` (fora do OneDrive; se o GitHub pedir login, é a conta `marcelocolissi-svg`), cria o ícone **Uncle Fluzzer** na área de trabalho e no menu Iniciar e abre o painel.
3. Para o cartógrafo, a variável de usuário `ANTHROPIC_API_KEY` precisa existir no Windows. O Uncle lê a chave dali, nunca a grava e nunca a mostra. O inventário roda sem ela.

## Usar

- Abra pelo ícone. O painel abre numa janela própria; fechar a janela não desliga nada, e o botão **Desligar** desliga.
- **Atualizar e inventariar** puxa o que mudou no repositório (`git pull`, só leitura do sistema) e faz um inventário novo, sem IA e sem custo.
- **Rodar o cartógrafo** abre a escolha: amostra de 12 objetos (recomendada antes da primeira rodada completa, para conferir a qualidade), tudo em lote (metade do preço, volta em até 24 horas, quase sempre em menos de uma) ou tudo direto; e o modelo (Haiku 5.5, Sonnet 5.5 ou Opus 5.5). O painel mostra a estimativa e só roda com um teto que a cubra. Só objetos ainda sem ficha entram, então dá para rodar em partes.
- Um lote enviado continua na Anthropic mesmo com o Uncle desligado; quando o Uncle abre de novo, ele retoma e recolhe as fichas.
- O cartão **Visões** tem duas abas. Em **Fluxos em BPMN**, escolha o fluxo; clique num passo para ver o que acontece, o código e a ficha da peça, no **+** do passo para ver o que a peça aciona e num círculo vermelho para ver a falha, o código exato e o caminho desde o início. **Baixar .bpmn** salva o fluxo para abrir no Camunda Modeler ou no bpmn.io. Em **Mapa mental**, abra as camadas do sistema e clique numa peça para investigá-la: quem a aciona fica à esquerda e o que ela aciona à direita; **mostrar o caminho até a origem** abre o mapa até a entrada que a aciona. Roda do mouse aproxima, arrastar move, **Ajustar** mostra tudo.
- A **conferência de uso** (sem IA, segundos) roda sozinha ao abrir o Uncle e no fim do cartógrafo e do auditor. Ela decide as fichas que a auditoria deixou "desconhecido" pela linha de código que usa cada peça; o resultado aparece no mapa, na gaveta de cada objeto e no cartão de divergências, e o aviso sai em Acontecimentos.

## Onde ficam as coisas

| O quê | Onde |
|---|---|
| Rodadas (inventário, fichas, auditorias, fluxos, conferência de uso em `uso.json`) | `saida\trilo\<data>\` dentro da pasta do Uncle |
| Acontecimentos | `saida\trilo\eventos.jsonl` |
| Preferências da máquina (outro clone escolhido) | `estado\trilo.json` |
| Registro do servidor | `estado\uncle-servidor.log` |
| Python e clone do Trilo | `%LOCALAPPDATA%\UncleFluzzer` |

## Linha de comando (para quem desenvolve)

```
python -m uncle servir                 painel neste console
python -m uncle inventario trilo [--repositorio CAMINHO]
python -m uncle estimar trilo [--amostra 12]
python -m uncle cobertura trilo
python -m uncle reconferir trilo         refaz a conferência das provas, sem IA
python -m uncle conferir-uso trilo [--rodada NOME]   conferência de uso, sem IA
python -m uncle desligar
```
