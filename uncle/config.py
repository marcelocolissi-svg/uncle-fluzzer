"""Configuração de cada sistema mapeado (arquivo sistemas/<nome>.toml)."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent


@dataclass
class Sistema:
    nome: str
    titulo: str
    repositorio: Path
    pasta_funcoes: str = "supabase/functions"
    pasta_compartilhada: str = "_shared"
    pasta_frente: str = "src"
    config_funcoes: str = "supabase/config.toml"
    catalogo_banco: str = "docs/banco/catalogo.json"
    ignorar: list[str] = field(default_factory=list)
    saida: Path = RAIZ / "saida"


def carregar(nome: str, repositorio: str | None = None) -> Sistema:
    arquivo = RAIZ / "sistemas" / f"{nome}.toml"
    dados = tomllib.loads(arquivo.read_text(encoding="utf-8"))
    repo = Path(repositorio or dados["repositorio"]).expanduser()
    if not repo.is_absolute():
        repo = (RAIZ / repo).resolve()
    return Sistema(
        nome=nome,
        titulo=dados.get("titulo", nome),
        repositorio=repo,
        pasta_funcoes=dados.get("pasta_funcoes", "supabase/functions"),
        pasta_compartilhada=dados.get("pasta_compartilhada", "_shared"),
        pasta_frente=dados.get("pasta_frente", "src"),
        config_funcoes=dados.get("config_funcoes", "supabase/config.toml"),
        catalogo_banco=dados.get("catalogo_banco", "docs/banco/catalogo.json"),
        ignorar=list(dados.get("ignorar", [])),
        saida=Path(dados.get("saida", RAIZ / "saida")),
    )
