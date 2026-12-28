"""Cobertura: compara o inventário com as fichas. Uma rodada só fecha com todo objeto obrigatório fichado."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from .cartografo import precisa_ia


def medir(pasta: Path, tipos_com_ia: list[str]) -> dict:
    inv = json.loads((pasta / "inventario.json").read_text(encoding="utf-8"))
    fichas: dict[str, dict] = {}
    for f in (pasta / "fichas").glob("*.json") if (pasta / "fichas").exists() else []:
        try:
            r = json.loads(f.read_text(encoding="utf-8"))
            fichas[r["id"]] = r
        except Exception:
            continue
    por_tipo: dict[str, Counter] = {}
    faltam: list[str] = []
    for oid, o in inv["objetos"].items():
        c = por_tipo.setdefault(o["tipo"], Counter())
        if o.get("origem") == "referenciado_no_codigo":
            # sem foto, espera a foto; com foto, é referência sem definição (aviso mecânico), e não trava a rodada
            c["esperando_banco" if inv["banco"]["estado"] != "lido" else "sem_definicao"] += 1
        elif not precisa_ia(o, tipos_com_ia):
            c["mecanica"] += 1
        elif oid in fichas:
            c["com_ficha"] += 1
            if not fichas[oid]["conferencia_mecanica"]["ok"]:
                c["prova_ruim"] += 1
        else:
            c["sem_ficha"] += 1
            faltam.append(oid)
    obrigatorios = sum(c["com_ficha"] + c["sem_ficha"] for c in por_tipo.values())
    feitos = sum(c["com_ficha"] for c in por_tipo.values())
    esperando = sum(c["esperando_banco"] for c in por_tipo.values())
    estados = Counter(r["ficha"]["estado"]["valor"] for r in fichas.values())
    return {
        "obrigatorios": obrigatorios,
        "com_ficha": feitos,
        "percentual": round(100 * feitos / obrigatorios, 1) if obrigatorios else 0.0,
        "faltam": faltam,
        "esperando_banco": esperando,
        "sem_definicao": sum(c["sem_definicao"] for c in por_tipo.values()),
        "prova_ruim": sum(c["prova_ruim"] for c in por_tipo.values()),
        "estados": dict(estados),
        "por_tipo": {t: dict(c) for t, c in sorted(por_tipo.items())},
        "fecha": obrigatorios > 0 and feitos == obrigatorios and esperando == 0 and inv["banco"]["estado"] == "lido",
        "por_que_nao_fecha": [m for m, cond in [
            ("faltam fichas", feitos < obrigatorios),
            ("foto do banco ausente", inv["banco"]["estado"] != "lido"),
            ("objetos citados no código esperando a foto do banco", esperando > 0),
        ] if cond],
    }
