# Histórico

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
