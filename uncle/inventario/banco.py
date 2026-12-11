"""Leitura da foto do banco (catálogo gerado no repositório do sistema).

O formato exato vem do exportador do próprio sistema; este leitor aceita
uma lista de objetos com "tipo" e "nome" (ou um dicionário por tipo) e
transforma cada um num objeto do inventário. Sem foto, o inventário sai
marcado como incompleto: a cobertura do banco não pode ser dada como feita."""

from __future__ import annotations

import json
from pathlib import Path

from ..config import Sistema

# Nome do tipo no catálogo do sistema -> tipo no inventário.
TIPOS = {
    "tabela": "tabela", "tabelas": "tabela", "table": "tabela", "tables": "tabela",
    "view": "view", "views": "view", "materialized_view": "view",
    "funcao": "funcao_banco", "funcoes": "funcao_banco", "function": "funcao_banco", "functions": "funcao_banco",
    "gatilho": "gatilho", "gatilhos": "gatilho", "trigger": "gatilho", "triggers": "gatilho",
    "politica": "politica", "politicas": "politica", "policy": "politica", "policies": "politica",
    "rotina": "rotina", "rotinas": "rotina", "cron": "rotina", "cron_jobs": "rotina",
    "tipo": "tipo_banco", "tipos": "tipo_banco", "enum": "tipo_banco", "enums": "tipo_banco",
    "bucket": "bucket", "buckets": "bucket",
    "extensao": "extensao", "extensoes": "extensao", "extensions": "extensao",
    "sequencia": "sequencia", "sequencias": "sequencia", "sequences": "sequencia",
    "publicacao": "publicacao", "publicacoes": "publicacao",
}


def _nome(entrada: dict) -> str | None:
    for chave in ("id", "nome", "name", "jobname", "identidade"):
        if entrada.get(chave):
            return str(entrada[chave])
    if entrada.get("tabela") and entrada.get("gatilho"):
        return f"{entrada['tabela']}.{entrada['gatilho']}"
    return None


def ler(sistema: Sistema) -> dict:
    caminho: Path = sistema.repositorio / sistema.catalogo_banco
    if not caminho.exists():
        return {"estado": "ausente", "caminho": sistema.catalogo_banco, "objetos": {}}
    dados = json.loads(caminho.read_text(encoding="utf-8"))
    entradas: list[tuple[str, dict]] = []
    if isinstance(dados, dict) and isinstance(dados.get("objetos"), list):
        entradas = [(str(e.get("tipo", "")), e) for e in dados["objetos"] if isinstance(e, dict)]
    elif isinstance(dados, dict):
        for chave, valor in dados.items():
            if isinstance(valor, list):
                entradas += [(chave, e) for e in valor if isinstance(e, dict)]
    objetos: dict[str, dict] = {}
    desconhecidos: dict[str, int] = {}
    for tipo_origem, e in entradas:
        tipo = TIPOS.get(tipo_origem.lower()) or TIPOS.get(str(e.get("tipo", "")).lower())
        nome = _nome(e)
        if not tipo or not nome:
            desconhecidos[tipo_origem] = desconhecidos.get(tipo_origem, 0) + 1
            continue
        oid = f"{tipo}.{nome}"
        objetos[oid] = {"id": oid, "tipo": tipo, "nome": nome, "origem": "catalogo_do_banco", "dados": e}
    return {
        "estado": "lido",
        "caminho": sistema.catalogo_banco,
        "objetos": objetos,
        "entradas_nao_reconhecidas": desconhecidos,
        "cabecalho": {k: v for k, v in dados.items() if not isinstance(v, list)} if isinstance(dados, dict) else {},
    }
