"""Refaz, sem IA, a conferência mecânica das fichas, auditorias e fluxos de uma rodada.

Serve quando a regra da conferência muda (por exemplo na 0.2.2, que passou a aceitar várias provas separadas por
vírgula): o que a IA escreveu não muda, só o carimbo de "prova confere"."""

from __future__ import annotations

import json
from pathlib import Path

from .auditor import prova_valida
from .cartografo import conferir


def _gravar(f: Path, r: dict) -> None:
    f.write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")


def reconferir(pasta: Path, repo: Path) -> dict:
    inv = json.loads((pasta / "inventario.json").read_text(encoding="utf-8"))
    cache: dict = {}
    mudou = {"fichas": 0, "auditorias": 0, "fluxos": 0}
    antes_ruins = depois_ruins = 0
    for f in sorted((pasta / "fichas").glob("*.json")) if (pasta / "fichas").exists() else []:
        r = json.loads(f.read_text(encoding="utf-8"))
        novo = conferir(r["ficha"], inv, repo, cache)
        antes_ruins += len(r["conferencia_mecanica"].get("provas_ruins", []))
        depois_ruins += len(novo["provas_ruins"])
        if novo != r["conferencia_mecanica"]:
            r["conferencia_mecanica"] = novo
            _gravar(f, r)
            mudou["fichas"] += 1
    for f in sorted((pasta / "auditorias").glob("*.json")) if (pasta / "auditorias").exists() else []:
        r = json.loads(f.read_text(encoding="utf-8"))
        a = r["auditoria"]
        provas = [a["estado"].get("prova", "")] + [x["prova"] for x in a.get("itens", [])] + [x["prova"] for x in a.get("faltou", [])]
        ruins = sorted({p for p in provas if not prova_valida(p, inv, repo, cache)})
        novo = {"provas": len(provas), "provas_ruins": ruins, "ok": not ruins}
        if novo != r["conferencia_mecanica"]:
            r["conferencia_mecanica"] = novo
            _gravar(f, r)
            mudou["auditorias"] += 1
    for f in sorted((pasta / "fluxos").glob("*.json")) if (pasta / "fluxos").exists() else []:
        r = json.loads(f.read_text(encoding="utf-8"))
        rel = r["relatorio"]
        provas = [x["prova"] for k in ("passos", "pontos_de_falha", "divergencias_com_fichas") for x in rel.get(k, [])]
        ruins = sorted({p for p in provas if not prova_valida(p, inv, repo, cache)})
        novo = {"provas": len(provas), "provas_ruins": ruins, "ok": not ruins}
        if novo != r["conferencia_mecanica"]:
            r["conferencia_mecanica"] = novo
            _gravar(f, r)
            mudou["fluxos"] += 1
    return {"mudaram": mudou, "provas_ruins_nas_fichas_antes": antes_ruins, "depois": depois_ruins}
