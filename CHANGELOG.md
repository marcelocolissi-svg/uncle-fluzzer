# Histórico

## 0.3.0, 12/12/2026
- **Visões interativas, sem IA** (`uncle/visoes.py`, [ADR 0008](docs/decisoes/0008-visoes-interativas-sem-ia.md)), num cartão novo do painel com duas abas.
- **Fluxos em BPMN 2.0:** os fluxos do rastreador em raias por peça, com zoom, arrastar e o cabeçalho das raias preso à esquerda. O passo abre o texto, a prova com o trecho do código (linhas marcadas, "mais contexto") e a ficha da peça, e se expande para mostrar o que a peça aciona. A falha abre o efeito no lead e o código exato, e o desenho esmaece o que vem depois dela, deixando o caminho desde o início do fluxo. Botão **Baixar .bpmn**: o fluxo em BPMN 2.0 com diagrama, falhas como eventos de erro com nota, para o Camunda Modeler ou o bpmn.io.
- **Mapa mental:** o sistema por camadas (com grupos por pasta e a cor do estado de cada peça) e a investigação de uma peça, com quem a aciona à esquerda e o que ela aciona à direita, cada nó expansível, e o botão **caminho até a origem** (entrada da frente, rotina, função chamada de fora ou algo que nada aciona). As falhas dos fluxos aparecem marcadas nas peças e levam ao fluxo.
- A peça que o rastreador escreve em texto livre é ligada ao objeto do inventário; cada falha é presa ao passo mais perto pelas linhas (no Trilo, 69 de 73; as outras 4 aparecem à parte).
- `uso.json` guarda o resultado de cada import; o painel lê o estado que vale de um só lugar (`uso.estados_efetivos`).
- Rotas novas: `/api/visao/fluxos`, `/api/visao/fluxo`, `/api/visao/fluxo.bpmn`, `/api/visao/sistema`, `/api/visao/peca` e `/api/trecho` (só lê arquivos do inventário).
- Correção: `/api/fluxo` procurava o relatório por outro nome de arquivo desde a 0.2.0, e o clique no cartão de fluxos não abria nada. Agora o clique leva ao fluxo em BPMN, e o relatório em texto continua a um clique.

## 0.2.5, 12/12/2026
- **Conferência de uso, sem IA** (`uncle/uso.py`, [ADR 0007](docs/decisoes/0007-conferencia-de-uso-sem-ia.md)). Para cada import, lê o arquivo que importa e acha a linha que desenha, chama ou passa adiante o que veio (import só de tipo, comentário, texto entre aspas e texto do JSX não contam); segue reexportação e `lazy(() => import(...))`; anda da entrada da frente (`src/main.tsx`) e de cada função do servidor só pelos usos achados. As fichas que a auditoria deixou "desconhecido" voltam a "ligado" com a linha de uso como prova, ficam "sem uso" (ninguém importa, importado sem uso, só os testes ou só peças fora do alcance usam) ou continuam "desconhecido" com o motivo (dúvida do banco ou de rotina). Fichas e auditorias não mudam; o resultado fica em `uso.json` na pasta da rodada.
- Refeita sozinha ao abrir o Uncle e no fim do cartógrafo e do auditor, e por `python -m uncle conferir-uso trilo`. Arquivo que mudou desde o inventário fica de fora (o outro fim de linha, CRLF ou LF, não conta como mudança).
- Painel: o mapa mostra o estado que vale (conferência de uso, senão auditoria, senão ficha); o cartão de divergências conta à parte as de estado resolvidas pela conferência, mostra o resultado dela em cada uma e lista onde o código discorda da auditoria ("para olhar", sem mudar o estado); a gaveta mostra a prova e o caminho desde a entrada.
- No Trilo (rodada de 11/12, auditoria de 12/12): das 91 fichas desconhecidas, 68 voltam a ligado, 2 ficam sem uso e 21 continuam desconhecidas; as divergências de estado caem de 116 para 53. Validação: nas 2.564 ligações por import estático, o leitor concordou em todas com o que o TypeScript 5.9 apaga ao compilar.

## 0.2.4, 12/12/2026
- Auditor por parte do sistema: tudo, só o back-end (servidor, banco, rotinas, tabelas e código compartilhado) ou só o front-end (telas, componentes, hooks e bibliotecas), com a contagem de fichas de cada parte no diálogo. Pedido do Marcelo: back-end agora, direto; front-end depois, em lote.
- Estimativas com 2,2 caracteres por token em vez de 3: medida contra as 20 auditorias reais, a conta antiga subestimava a entrada em cerca de 35% (o mesmo motivo de o cartógrafo ter saído acima do previsto em 11/12).

## 0.2.3, 12/12/2026
- Conferência das provas lê os formatos que o rastreador usou nos cinco fluxos de 12/12: ponto e vírgula entre provas, trecho solto do mesmo arquivo ("x.ts:191-215, 287-331", "x.ts:441 e :486"), observação entre parênteses e caminho sem a pasta de cima ("zernio-webhook/index.ts:30"). Refeita sozinha ao abrir o Uncle.
- Estimativa do auditor com 4.000 tokens de saída por ficha (a amostra de 20 saiu com cerca de 3.800 e custou quase o dobro do previsto).

## 0.2.2, 11/12/2026
- Conferência mecânica aceita várias provas no mesmo campo, separadas por vírgula, e exige que todas confiram. No primeiro fluxo rastreado, as 16 "provas que não conferem" eram todas desse formato.
- Fluxo da resposta da Júlia começa pelo `zernio-webhook`, pelo `ai-reply` e pelos balões; o `zernio-send-message` saiu (só serve ao envio manual da tela, achado pelo próprio rastreador).
- `python -m uncle reconferir trilo` refaz a conferência das fichas, auditorias e fluxos da rodada mais nova, sem IA.

## 0.2.1, 11/12/2026
- Painel: o cartão da rodada mostra a passada que está rodando (cartógrafo, auditor ou rastreador), e não só o cartógrafo; sem tarefa, mostra a última. No rastreador, mostra o fluxo e o passo atuais e os tokens lidos do cache. Achado pelo Marcelo na primeira rodada do rastreador.
- O rastreador grava o custo e os tokens a cada passo, e não só no fim de cada fluxo.

## 0.2.0, 11/12/2026
- **Auditor** (segunda passada, `uncle/auditor.py`): confere cada ficha item por item contra o mesmo contexto do cartógrafo, com veredito (confirmado, corrigido, sem prova, falso) e prova por item, o estado certo e o que faltou. Direto ou em lote, com estimativa e teto. Auditoria vale só para a ficha que leu (sha) e é herdada com ela entre rodadas (ADR 0006).
- **Rastreador** (terceira passada, `uncle/rastreador.py`): segue fluxos de negócio de ponta a ponta com ferramentas próprias (ler arquivo, buscar, ficha, ligações, definição do banco) e entrega caminho, pontos de falha e onde as fichas erraram. Cache de prompt, limite de passos e teto. Seis fluxos do Trilo em `sistemas/trilo.toml`: resposta, lead novo, funil, mensagem programada, follow-up e passagem para humano.
- Custo conta o cache de prompt (`precos.custo_uso`).
- Painel: botões Rodar o auditor e Rastrear fluxos, cartão de divergências (estado errado e falsos primeiro), cartão de fluxos com o relatório na gaveta, veredito do auditor ao lado de cada item da ficha, filtro "com divergência" no mapa e passos da rodada com as três passadas.
- O cartógrafo virou molde das passadas por objeto (nome, pasta, arquivo de estado, pedido e gravação trocáveis).

## 0.1.4, 11/12/2026
- Chamadas de função do servidor que o inventário perdia: `invoke` com tipo genérico (`invoke<Resposta>("x")`) e com quebra de linha entre `functions` e `.invoke`; nome da função escrito como texto fora de teste e de comentário (wrapper como `chamarFunction("x")`, escolha num `?:`, endereço montado) entra como `cita_nome_da_funcao`. No Trilo, 11 das 17 funções "sem chamador" eram chamadas pela tela.
- Rotina do pg_cron cujo destino a foto traz como "provavelmente x" liga à função x (conferido em `cron_dispatchers` em 11/12).
- Resultado no Trilo: sobram 6 funções sem chamador nenhum (os disparadores de compromissos, automações, notificações, NPS, sequências e campanhas de voz) e 2 chamadas só pelo banco (follow-up e mensagens programadas).

## 0.1.3, 11/12/2026
- Correção grave no inventário: as buscas eram feitas linha por linha, e todo import ou chamada quebrado em várias linhas ficava de fora. No Trilo faltavam 254 ligações (252 imports); 213 das 851 fichas da rodada de 11/12 foram escritas sem elas, e 21 saíram com o estado errado ("sem uso" ou "desconhecido" para peças em uso). Agora a busca é no texto inteiro e a prova aponta a linha do nome. Teste novo trava o caso.
- Herança de fichas: depois de cada inventário, o Uncle copia da rodada anterior as fichas cujo contexto não mudou (`uncle/heranca.py`, `python -m uncle herdar trilo`); só o que mudou volta para o cartógrafo. Cada ficha nova guarda o sha do contexto.
- O contexto lista as provas em ordem estável, para não mudar só pela ordem de leitura.

## 0.1.2, 11/12/2026
- Primeira amostra real (12 objetos, Sonnet 5.5): 8 fichas com todas as 128 provas conferindo e 4 cortadas no limite de 4.000 tokens de saída. O limite subiu para 16.000 e o pedido pede listas enxutas.
- Resposta cortada agora entra no custo: a primeira amostra mostrou US$ 0,30 sem contar as 4 cortadas.
- O contexto de cada objeto traz a definição, na foto do banco, das peças ligadas a ele (função do gatilho, gatilhos da função, resumo das tabelas).
- Código gerado por ferramenta (`integrations/supabase/types.ts`, `.d.ts`) fica com a ficha mecânica.
- Painel: cartão "Próximo passo" no topo, com o botão da ação, e aviso quando uma tarefa começa e termina.
- Estimativa com 2.500 tokens de saída por ficha (a amostra real deu 2.140).

## 0.1.1, 11/12/2026
- Lê a foto do banco do Trilo no formato do montador (tabelas, views, funções inteiras, gatilhos, rotinas, buckets, publicações), procurando primeiro no repositório do Trilo e depois em `fotos/trilo/` (ADR 0005).
- Ligações que só o banco mostra entram no mapa com a prova `catalogo:<id>`: gatilho que vigia tabela e dispara função, função que chama função, grava e lê tabela, rotina do pg_cron que agenda função ou função do servidor, e pg_net.
- Com a foto, `.from("x")` que é view vira view, e bucket chamado em linha quebrada vira bucket; "sem chamador" passa a olhar código e banco juntos; referência sem definição vira aviso e não trava a rodada.
- Gaveta do painel mostra a definição do banco, as linhas de cada tabela e como cada função roda.
- `sistemas/trilo-banco/`: as consultas, o montador e a conferência por md5 para refazer a foto.

## 0.1.0, 11/12/2026
- Instalador (`Uncle - instalar.bat`) e ícone no Windows, como no Isaac: Python 3.12 próprio em `%LOCALAPPDATA%\UncleFluzzer`, testes na instalação e clone do Trilo fora do OneDrive.
- Painel local na linha do Isaac (ADR 0003): rodada com os passos, cobertura por tipo, mapa navegável com a ficha e as provas de cada objeto, avisos mecânicos e acontecimentos; abre pelo ícone, sem janela de comando.
- Cartógrafo pela API da Anthropic (ADR 0002 aceita): contexto montado pelo código, resposta em esquema JSON, direto ou em lote (metade do preço), estimativa por modelo antes de rodar, teto de gasto e retomada do lote depois de reiniciar.
- Conferência mecânica das provas e lista de tipos que recebem ficha da IA (ADR 0004); medida de cobertura que só fecha a rodada com tudo fichado e a foto do banco lida.
- O inventário grava o caminho do clone que leu; o painel avisa quando o clone andou depois da rodada.
- Só a biblioteca padrão do Python: nada para instalar além do Python.

## 0.0.1, 11/12/2026
- Inventário mecânico (sem IA) de um sistema: objetos do repositório classificados por tipo, ligações literais com arquivo e linha (tabelas, funções do banco, funções do servidor, imports, buckets) e avisos mecânicos (chamada para função inexistente, função sem chamador no código, módulo sem import, import sem arquivo, foto do banco ausente).
- Leitor da foto do banco, à espera do formato final do catálogo do Trilo.
- Configuração do Trilo em `sistemas/trilo.toml`.
- Documentação inicial: origem, visão geral, catálogo, ADRs 0001 e 0002, roteiro.
