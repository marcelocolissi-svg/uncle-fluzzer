"""Leitura da foto do banco (catálogo gerado a partir da produção, `docs/banco/catalogo.json`).

Formato: o do montador do Trilo (11/12/2026): listas `tabelas`, `views`, `funcoes`, `gatilhos`, `tipos`,
`extensoes`, mais `storage.buckets`, `realtime.publicacoes` e `rotinas_pg_cron.rotinas`. Cada objeto vira um
objeto do inventário com o ID que o código usa (o schema `public` some: `tabela.deals`,
`funcao_banco.mover_negocio`), e as ligações que só o banco mostra viram arestas com a prova `catalogo:<id>`.

Onde procurar a foto: primeiro no repositório do sistema; se não estiver lá, na pasta `fotos/<sistema>/`
do Uncle (a foto pode ser gerada fora do repositório, como em 11/12/2026). Sem foto, o inventário sai marcado
como incompleto."""

from __future__ import annotations

import json
import re
from pathlib import Path

from ..config import RAIZ, Sistema


def _sem_public(nome: str) -> str:
    return nome[7:] if nome.startswith("public.") else nome


def caminho(sistema: Sistema) -> Path | None:
    for c in (sistema.repositorio / sistema.catalogo_banco, RAIZ / "fotos" / sistema.nome / "catalogo.json"):
        if c.exists():
            return c
    return None


def ler(sistema: Sistema) -> dict:
    arq = caminho(sistema)
    if not arq:
        return {"estado": "ausente", "caminho": sistema.catalogo_banco, "objetos": {}, "arestas": []}
    c = json.loads(arq.read_text(encoding="utf-8"))
    objetos: dict[str, dict] = {}
    arestas: list[dict] = []

    def novo(tipo: str, nome: str, dados: dict, **extra) -> str:
        oid = f"{tipo}.{nome}"
        objetos[oid] = {"id": oid, "tipo": tipo, "nome": nome, "origem": "catalogo_do_banco", "dados": dados,
                        "arquivos": [], "linhas": 0, **extra}
        return oid

    def liga(de: str, para: str, tipo: str) -> None:
        arestas.append({"de": de, "para": para, "tipo": tipo, "prova": f"catalogo:{de}"})

    for t in c.get("tabelas", []):
        novo("tabela", _sem_public(t["id"]), t, linhas_no_banco=t.get("linhas"))
    for v in c.get("views", []):
        novo("view", _sem_public(v["id"]), v)
    for t in c.get("tipos", []):
        novo("tipo_banco", _sem_public(t["id"]), t)
    for e in c.get("extensoes", []):
        novo("extensao", e["id"], e)
    for b in c.get("storage", {}).get("buckets", []):
        novo("bucket", b["id"], b)
    for p in c.get("realtime", {}).get("publicacoes", []):
        novo("publicacao", p["id"], p)
        for t in p.get("tabelas") or []:
            liga(f"publicacao.{p['id']}", f"tabela.{_sem_public(t)}", "publica_tabela")

    # Funções: uma por nome, como o código as chama (.rpc("nome")); sobrecargas ficam juntas no mesmo objeto.
    por_id: dict[str, str] = {}
    grupos: dict[str, list[dict]] = {}
    for f in c.get("funcoes", []):
        nome = _sem_public(f["id"].split("(")[0])
        grupos.setdefault(nome, []).append(f)
        por_id[f["id"]] = f"funcao_banco.{nome}"
    for nome, fs in grupos.items():
        novo("funcao_banco", nome, fs[0] if len(fs) == 1 else {"sobrecargas": fs})
    tabela_id = lambda t: f"tabela.{_sem_public(t)}" if f"tabela.{_sem_public(t)}" in objetos else (  # noqa: E731
        f"view.{_sem_public(t)}" if f"view.{_sem_public(t)}" in objetos else None)
    for f in c.get("funcoes", []):
        de = por_id[f["id"]]
        for alvo in f.get("chama", []):
            if por_id.get(alvo) and por_id[alvo] != de:
                liga(de, por_id[alvo], "chama_funcao")
        for t in f.get("escreve_em", []):
            if tabela_id(t):
                liga(de, tabela_id(t), "grava_tabela")
        for t in f.get("le_de", []):
            if tabela_id(t) and t not in f.get("escreve_em", []):
                liga(de, tabela_id(t), "le_tabela")
        for n in f.get("pg_net", []):
            if n.get("edge_function"):
                liga(de, f"servidor.{n['edge_function']}", "chama_servidor_pelo_banco")

    # Gatilhos da aplicação viram objetos; os da plataforma (auth, storage, realtime) entram como gatilho_plataforma.
    for g in c.get("gatilhos", []):
        aplicacao = g.get("origem") == "aplicacao"
        oid = novo("gatilho" if aplicacao else "gatilho_plataforma", _sem_public(g["id"]), g)
        alvo_tabela = tabela_id(g["tabela"])
        if alvo_tabela:
            liga(oid, alvo_tabela, "vigia_tabela")
        if g.get("funcao_id") in por_id:
            liga(oid, por_id[g["funcao_id"]], "dispara_funcao")

    rotinas = c.get("rotinas_pg_cron", {})
    for r in rotinas.get("rotinas", []):
        oid = novo("rotina", r["jobname"], {**r, "fonte": rotinas.get("fonte")})
        chama = r.get("chama", "")
        m = re.search(r"edge function \(?(?:provavelmente )?([A-Za-z0-9_-]+)", chama)
        if m:
            liga(oid, f"servidor.{m.group(1)}", "agenda_servidor")
        if chama.startswith("public.") and "(" in chama:
            liga(oid, f"funcao_banco.{_sem_public(chama.split('(')[0])}", "agenda_funcao")

    return {
        "estado": "lido",
        "caminho": str(arq),
        "objetos": objetos,
        "arestas": arestas,
        "lido_em": c.get("origem", {}).get("lido_em"),
        "achados": c.get("achados", {}),
        "totais": c.get("totais", {}),
    }
