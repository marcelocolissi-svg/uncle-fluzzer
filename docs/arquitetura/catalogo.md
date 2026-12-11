# O catálogo

O catálogo é a fonte única do mapa. Tudo o que é lido por gente (páginas, diagramas, painel) é gerado dele.

## IDs

Cada objeto tem um ID estável no formato `tipo.nome`, que não muda entre rodadas enquanto o objeto existir:

| Tipo | Exemplo | De onde vem |
|---|---|---|
| `servidor` | `servidor.ai-reply` | pasta de função do servidor com `index.ts` |
| `compartilhado` | `compartilhado.negocio.ts` | módulo em `supabase/functions/_shared` |
| `tela`, `componente`, `componente_base`, `hook`, `contexto`, `lib`, `integracao`, `config` | `hook.useReports.ts` | arquivo em `src/` |
| `teste`, `migracao`, `config_raiz`, `arquivo` | `migracao.drizzle/migrations/0006_origem_imersao_curitiba.sql` | o resto do repositório |
| `tabela`, `view`, `funcao_banco`, `gatilho`, `politica`, `rotina`, `tipo_banco`, `bucket`, `publicacao`, `extensao`, `sequencia` | `gatilho.public.deals.trg_log_deal_change` | foto do banco |

Um objeto que só aparece como referência no código (por exemplo uma tabela citada num `.from(...)` antes de a foto do banco existir) fica marcado `referenciado_no_codigo` e não conta como mapeado.

## Ligações

Cada ligação tem `de`, `para`, `tipo` e `prova` (arquivo e linha). Tipos do inventário mecânico: `acessa_tabela`, `chama_rpc`, `chama_servidor`, `chama_servidor_por_url`, `importa`, `usa_bucket`. A foto do banco acrescenta, com a prova `catalogo:<id>`: `vigia_tabela` e `dispara_funcao` (gatilhos), `chama_funcao`, `grava_tabela`, `le_tabela` e `chama_servidor_pelo_banco` (funções do banco), `agenda_funcao` e `agenda_servidor` (rotinas do pg_cron) e `publica_tabela` (realtime). Gatilhos do próprio Supabase viram `gatilho_plataforma`.

## Ficha (a partir da 0.1)

Cada objeto com ficha de IA ([ADR 0004](../decisoes/0004-escopo-da-ia-e-conferencia-das-provas.md)) ganha um arquivo em `fichas/` com o registro:

- `id`, `modelo`, `lote`, `escrita_em` e `uso` (tokens lidos e escritos);
- `ficha`, no esquema que a API devolve (`uncle/cartografo/__init__.py`, `ESQUEMA`):
  - `faz`: o que o objeto faz, em uma a três frases;
  - `estado`: `ligado`, `desligado`, `quebrado`, `sem_uso` ou `desconhecido`, com motivo e prova;
  - `dispara` e `e_disparado_por`: ligações que só a leitura encontra, cada uma com prova;
  - `riscos`: risco, efeito no lead ou na operação, e prova;
  - `afirmacoes`: cada frase com prova e rótulo (`fato` ou `inferencia`);
  - `duvidas`: o que faltou no contexto;
- `conferencia_mecanica`: provas que não apontam para arquivo e linha existentes e IDs que não existem no inventário.

Formato de prova: `caminho/do/arquivo.ts:123`, `caminho/do/arquivo.ts:120-140` ou `catalogo:<id>`. Coisa fora do sistema vira `externo:<nome>`.

Na 0.2 o auditor acrescenta `conferencia`: o resultado de cada afirmação (confirmada, corrigida, sem prova).
