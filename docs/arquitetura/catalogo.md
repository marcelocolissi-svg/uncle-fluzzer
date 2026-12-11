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

Cada ligação tem `de`, `para`, `tipo` e `prova` (arquivo e linha). Tipos do inventário mecânico: `acessa_tabela`, `chama_rpc`, `chama_servidor`, `chama_servidor_por_url`, `importa`, `usa_bucket`. A foto do banco acrescenta as ligações de gatilho para função e de função para tabela.

## Ficha (a partir da 0.1)

Cada objeto ganha uma ficha com:

- `faz`: o que o objeto faz, em uma a três frases;
- `estado`: `ligado`, `desligado`, `quebrado`, `sem_uso` ou `desconhecido`, com o motivo;
- `dispara` e `e_disparado_por`: ligações que só a leitura encontra (por exemplo, um gatilho que chama uma função que grava em outra tabela);
- `riscos`: o que pode dar errado e o efeito no lead ou na operação;
- `afirmacoes`: cada frase acima com a sua prova e o rótulo (fato, inferência);
- `conferencia`: o resultado do auditor para cada afirmação (confirmada, corrigida, sem prova).
