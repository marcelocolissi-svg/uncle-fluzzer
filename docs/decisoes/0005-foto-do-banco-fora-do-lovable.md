# ADR 0005: foto do banco gerada pelo conector do banco e guardada no Uncle

- Estado: aceita (a parte de onde a foto mora fica à espera do Marcelo)
- Data: 11/12/2026, 01h20 (pedido do Marcelo para destravar a foto)
- Decidiu: Marcelo (destravar); Claude (o caminho)

## Contexto
Em 10/12, às 23h55, o agente do Lovable recebeu o pedido de exportar a estrutura inteira do banco para `docs/banco/` do Trilo, num rascunho. Ele escreveu as consultas, o montador e conferiu tudo com a produção por md5, mas parou numa confirmação de continuidade que só se responde no editor, depois de 20,2 créditos, e o commit que gravou (c92b06e) não tem o `catalogo.json` nem o `schema_completo.sql`.

## Decisão
- Rodar as mesmas consultas (só SELECT nos catálogos) pelo conector do banco, sem crédito do Lovable, com cada objeto conferido pelo md5 do jsonb calculado no próprio banco, e montar o catálogo com a mesma análise e a mesma varredura de segredos do montador do Lovable (`sistemas/trilo-banco/`).
- Guardar a foto em `fotos/trilo/` na pasta do Uncle, fora do Git, porque ela traz o código das funções do banco. O Uncle procura primeiro no repositório do Trilo e depois ali.
- Levar a foto para `docs/banco/` do Trilo é mudança no repositório do sistema e espera o sim do Marcelo.

## Consequências
- A foto ficou mais nova que a do Lovable (inclui a parte 1 do pipeline) e não custou crédito.
- O rascunho do Lovable fica parado; fechá-lo ou não é decisão do Marcelo.
- Refazer a foto é manual até a 0.4 do roteiro.
