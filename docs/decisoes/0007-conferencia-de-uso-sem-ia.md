# 0007. Conferência de uso, sem IA, para as fichas que a auditoria deixou "desconhecido"

Data: 12/12/2026. Estado: aceita (pedido do Marcelo em 12/12, 14h09).

## Contexto

A auditoria completa do Trilo (12/12) mudou o estado de 81 fichas, e 73 dessas mudanças foram do mesmo tipo: de "ligado" para "desconhecido", com o motivo de que o contexto só mostrava o import da peça e não a linha que a desenha ou chama. O auditor estava certo em não aceitar o import como prova de uso, mas a dúvida é mecânica: basta abrir o arquivo que importa e procurar o nome. Pagar outra passada de IA para isso seria caro e, pior, colocaria uma leitura de modelo onde uma leitura de código dá a resposta certa toda vez.

## Decisão

1. **Uma conferência mecânica nova, `uncle/uso.py`.** Para cada import do inventário, ela lê o arquivo que importa, separa código de texto entre aspas e de comentário (um leitor simples, sem árvore sintática, que só depende da biblioteca padrão), acha os nomes que o import traz e procura a linha em que algum deles é desenhado no JSX, chamado, acessado (`Nome.x`) ou passado adiante (valor de objeto, argumento, atributo, ternário). Não conta como uso: import só de tipo, nome usado só em posição de tipo, nome em comentário, em texto entre aspas ou em texto do JSX. Reexportação (`export * from`, `export { a } from`) é seguida até quem usa o nome, e `lazy(() => import(...))` liga a rota à tela.
2. **Alcance a partir das entradas.** A frente tem uma entrada (`src/main.tsx`); cada função do servidor é a entrada do código compartilhado que ela usa. A conferência anda das entradas só pelas ligações em que o uso apareceu.
3. **Só as fichas "desconhecido" ganham estado novo**, e só por estas regras:
   - **ligado** quando a entrada da frente alcança a peça, ou quando uma função do servidor que a auditoria deu como ligada a alcança, ou quando uma linha de código alcançada usa a tabela, o bucket ou a função (prova: a linha do uso, que passa pela mesma conferência de prova das fichas);
   - **sem uso** para arquivo da frente ou código compartilhado que ninguém importa, que é importado sem uso, que só os testes usam ou que só peças fora do alcance usam, e só quando toda a cadeia de imports até ele foi lida;
   - **continua desconhecido** quando a dúvida é do banco ou de rotina (função do banco chamada por gatilho, função do servidor chamada por cron), quando a peça só roda numa função de estado desconhecido, ou quando algum arquivo mudou desde o inventário.
4. **Nada da IA é reescrito.** O resultado fica em `uso.json`, na pasta da rodada. O painel mostra o estado que vale (conferência de uso, senão auditoria, senão ficha), conta à parte as divergências de estado resolvidas pela conferência e mostra a prova e o caminho na gaveta. Onde o código discorda de um estado que a auditoria deu (ligado sem ninguém usar, ou sem uso com alguém usando), a conferência só aponta "para olhar", sem mudar nada.
5. **Refeita sozinha**, em segundos: ao abrir o Uncle e no fim de cada passada do cartógrafo ou do auditor. Também por linha de comando (`python -m uncle conferir-uso trilo`). Cada arquivo é comparado com o sha do inventário (aceitando o outro fim de linha, porque o clone do Windows tem CRLF); arquivo diferente não entra.

## Consequências

No Trilo, das 91 fichas que a auditoria deixou "desconhecido", 68 voltaram a "ligado" com a linha de uso, 2 ficaram "sem uso" (um diálogo importado e nunca desenhado e um componente que ninguém importa) e 21 continuam "desconhecido", todas com a dúvida no banco ou em rotina. As divergências de estado do painel caem de 116 para 53. Para validar o leitor, as 2.564 ligações por import estático do Trilo foram comparadas com o que o próprio TypeScript 5.9 apaga ao compilar cada arquivo isolado (ele apaga o import cujo nome não é usado como valor): as duas leituras concordaram em todas (2.458 usadas, 103 só de tipo, 3 sem uso).

O leitor tem limites conhecidos: apóstrofo em texto do JSX ou `//` dentro de texto do JSX podem esconder o resto daquela linha; uso só dentro de uma função nunca chamada do arquivo conta como uso; e uma bandeira que desliga a peça não é vista (isso continua sendo da IA, como "desligado").

## Alternativas

- **Outra passada de IA só para as 73.** Mais cara, e a resposta continuaria sendo uma leitura de modelo para uma pergunta que o código responde.
- **Usar o compilador do TypeScript.** Exigiria Node na máquina do Marcelo e as dependências do Trilo; ficou como verificação de desenvolvimento, não como peça do Uncle.
- **Aceitar o import como prova de uso.** Foi o que o cartógrafo fez, e a conferência achou 1 import sem uso entre as 73 fichas e outras 3 peças dadas como ligadas que nada alcança.
