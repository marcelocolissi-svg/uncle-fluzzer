"""Herança de fichas entre rodadas: uma ficha vale na rodada nova quando o contexto que a IA leu é idêntico.

Idêntico quer dizer: os mesmos arquivos e o mesmo texto de contexto montado pelo cartógrafo
(ligações de entrada e saída, avisos, definição no banco e definições das peças ligadas). Assim uma correção
no inventário ou um commit novo refaz só as fichas que mudaram, e o resto é copiado com a origem anotada."""

from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

from .auditor import sha_ficha
from .cartografo import alvos_com_ia, chave_objeto, contexto, indexar


def sha_contexto(texto: str) -> str:
    return hashlib.sha1(texto.encode("utf-8")).hexdigest()[:16]


def _arquivos(o: dict) -> list[str]:
    # Só os caminhos: o texto de cada arquivo já está no contexto comparado abaixo, e o sha muda com a
    # quebra de linha do sistema (CRLF no Windows), o que barraria fichas idênticas.
    return sorted(a["caminho"] for a in o.get("arquivos", []))


def herdar(pasta_nova: Path, pasta_antiga: Path, repo: Path, sistema_txt: str, tipos: list[str]) -> dict:
    nova = json.loads((pasta_nova / "inventario.json").read_text(encoding="utf-8"))
    antiga = json.loads((pasta_antiga / "inventario.json").read_text(encoding="utf-8"))
    ind_n, ind_a = indexar(nova), indexar(antiga)
    (pasta_nova / "fichas").mkdir(exist_ok=True)
    herdadas, mudaram, sem_ficha, auditorias = [], [], [], []
    for oid in alvos_com_ia(nova, tipos):
        origem = pasta_antiga / "fichas" / f"{chave_objeto(oid)}.json"
        destino = pasta_nova / "fichas" / origem.name
        if destino.exists():
            continue
        if not origem.exists() or oid not in antiga["objetos"]:
            sem_ficha.append(oid)
            continue
        if _arquivos(nova["objetos"][oid]) != _arquivos(antiga["objetos"][oid]):
            mudaram.append(oid)
            continue
        cn = contexto(oid, nova, repo, sistema_txt, ind_n)
        ca = contexto(oid, antiga, repo, sistema_txt, ind_a)
        if cn != ca:
            mudaram.append(oid)
            continue
        r = json.loads(origem.read_text(encoding="utf-8"))
        r.setdefault("contexto_sha", sha_contexto(cn))
        r["herdada_de"] = r.get("herdada_de") or pasta_antiga.name
        destino.write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
        herdadas.append(oid)
        # a auditoria vale enquanto a ficha for a mesma (o auditor leu o mesmo contexto e a mesma ficha)
        aud = pasta_antiga / "auditorias" / origem.name
        if aud.exists():
            a = json.loads(aud.read_text(encoding="utf-8"))
            if a.get("ficha_sha") == sha_ficha(r["ficha"]):
                (pasta_nova / "auditorias").mkdir(exist_ok=True)
                a["herdada_de"] = a.get("herdada_de") or pasta_antiga.name
                (pasta_nova / "auditorias" / origem.name).write_text(json.dumps(a, ensure_ascii=False, indent=1), encoding="utf-8")
                auditorias.append(oid)
    resumo = {"de": pasta_antiga.name, "herdadas": len(herdadas), "auditorias_herdadas": len(auditorias),
              "mudaram": mudaram, "sem_ficha_antes": len(sem_ficha)}
    (pasta_nova / "heranca.json").write_text(json.dumps(resumo, ensure_ascii=False, indent=1), encoding="utf-8")
    return resumo


def rodada_com_fichas_anterior(pasta_nova: Path) -> Path | None:
    irmas = sorted(p for p in pasta_nova.parent.iterdir() if p.is_dir() and p.name < pasta_nova.name)
    for p in reversed(irmas):
        if (p / "fichas").exists() and any((p / "fichas").glob("*.json")):
            return p
    return None
