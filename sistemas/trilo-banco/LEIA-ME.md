# Foto do banco do Trilo: como refazer

A foto do banco (`catalogo.json`) é a estrutura inteira do banco de produção do Trilo: tabelas, colunas, políticas, funções inteiras, gatilhos, rotinas, buckets e publicações, sem dado de linha e sem segredo. O Uncle procura a foto primeiro no repositório do Trilo (`docs/banco/catalogo.json`) e, se não achar, em `fotos/trilo/` dentro da pasta dele.

## De onde veio

As consultas de `exportar.sql` foram escritas pelo agente do Lovable em 11/12/2026, num rascunho que parou antes de gravar o catálogo. Em 11/12/2026, às 01h24, elas rodaram na produção pelo conector do banco, cada uma devolvendo também o md5 do jsonb de cada objeto calculado no próprio banco. Nove categorias bateram exatamente com as somas que o Lovable tinha calculado às 03h05 (UTC); tabelas, funções e gatilhos mudaram só pelo que a parte 1 do pipeline novo acrescentou depois.

## Refazer

1. Rodar cada consulta de `exportar.sql` na produção (só SELECT), embrulhada assim, e guardar a resposta em `dados/<categoria>.json` e os md5 em `dados/md5_*.json`:
   `with tudo as (select '<categoria>' k, dados from (<consulta>) x) select k, (select jsonb_object_agg(e->>'id', md5(e::text)) from jsonb_array_elements(tudo.dados) e) as md5s, dados from tudo`
2. Guardar em `dados/producao.json` a prova de origem, as contagens de linhas, os arquivos por bucket e as rotinas (só nome, horário e ativa; nunca o comando).
3. `python3 montar.py dados ../../fotos/trilo`. O montador para sem gravar nada se algum objeto não bater com o md5 do banco (`jsonbtxt.py` reproduz o texto do jsonb).

Na 0.4 do roteiro isso vira rotina por noite.
