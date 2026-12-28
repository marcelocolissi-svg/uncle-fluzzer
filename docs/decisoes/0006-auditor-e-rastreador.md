# 0006. Auditor por ficha e rastreador com ferramentas

Data: 11/12/2026. Estado: aceita.

## Contexto

O cartógrafo escreve uma ficha por objeto com prova de arquivo e linha, e o código confere se cada prova existe. Isso garante que a linha citada existe, não que ela diga o que a ficha afirma. A rodada de 11/12 do Trilo mostrou o tamanho do risco: 21 fichas saíram com o estado errado por causa de ligações que o inventário não via, e só uma releitura apontou. Além disso, ficha por objeto não responde à pergunta de negócio ("a mensagem do lead chega até a resposta?"), que atravessa várias peças.

## Decisão

1. **Auditor (segunda passada).** Recebe o mesmo contexto que o cartógrafo leu e a ficha numerada item por item, com um pedido que manda desconfiar. Devolve um veredito por item (confirmado, corrigido, sem prova, falso) sempre com a linha que prova, o veredito do estado com o valor certo, e até cinco coisas importantes que faltaram. As provas do auditor passam pela mesma conferência mecânica. Cada auditoria guarda o sha da ficha que leu: se a ficha muda, a auditoria deixa de valer e a ficha volta para a fila. Na herança entre rodadas, a auditoria vai junto com a ficha quando a ficha é a mesma. Roda direto ou em lote, com estimativa e teto, como o cartógrafo (a classe herda dele).
2. **Rastreador (terceira passada).** Um laço de ferramentas pela API (ADR 0002), sem Agent SDK: `ler_arquivo`, `buscar`, `ficha`, `ligacoes`, `definicao_banco` e `entregar_relatorio`, cujo esquema é o relatório (caminho passo a passo, pontos de falha com efeito no lead e rótulo de fato ou inferência, divergências com as fichas, dúvidas). Os fluxos ficam no arquivo do sistema (`[[fluxos]]` em `sistemas/trilo.toml`). Cache de prompt no texto do sistema e na última mensagem, para não pagar de novo a conversa inteira a cada passo; o custo conta a gravação no cache (1,25 vez a entrada) e a leitura (0,1 vez). Limite de 40 passos, com a entrega obrigatória nos dois últimos, e teto em dólares que para no meio do fluxo. As ferramentas só leem dentro do clone.
3. **Divergência não se resolve sozinha.** O painel mostra as divergências do auditor (estado errado e falsos primeiro) e os pontos de falha dos fluxos; quem decide o que vira correção ou backlog é uma pessoa.

## Consequências

O auditor custa perto do cartógrafo por ficha (lê o mesmo contexto e escreve menos); a primeira rodada recomendada é uma amostra de 20. O rastreador tem custo por faixa, porque depende de quanto código cada fluxo pede para abrir; o primeiro passo recomendado é um fluxo só. O auditor ainda é o mesmo modelo que escreveu a ficha quando o mesmo modelo é escolhido; usar um modelo diferente nas duas passadas é a opção mais forte e fica a critério de quem roda.
