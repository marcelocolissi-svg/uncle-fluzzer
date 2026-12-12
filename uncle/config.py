"""Configuração de cada sistema mapeado (arquivo sistemas/<nome>.toml) e da máquina."""

from __future__ import annotations

import json
import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
# Preferências desta máquina (caminho do clone, por exemplo). Nunca vai para o repositório.
ESTADO = RAIZ / "estado"
HOST = os.environ.get("UNCLE_HOST", "127.0.0.1")
PORTA = int(os.environ.get("UNCLE_PORTA", "8766"))  # o Isaac usa a 8765

# Tipos que recebem ficha escrita pela IA. Os outros ficam com a ficha mecânica do inventário
# (testes, componentes de biblioteca, migrações e arquivos soltos), para não gastar onde a leitura não muda nada.
TIPOS_COM_IA = [
    "servidor", "compartilhado", "tela", "componente", "hook", "contexto", "lib", "integracao", "config",
    "tabela", "view", "funcao_banco", "gatilho", "rotina", "bucket",
]
# Fora da IA de propósito: gatilho_plataforma (do Supabase, não do Trilo), tipo_banco, extensao e publicacao
# (a definição já diz tudo), e as políticas, que ficam dentro da ficha da tabela.


@dataclass
class Sistema:
    nome: str
    titulo: str
    repositorio: Path
    remoto: str | None = None
    descricao: str = ""
    pasta_funcoes: str = "supabase/functions"
    pasta_compartilhada: str = "_shared"
    pasta_frente: str = "src"
    config_funcoes: str = "supabase/config.toml"
    catalogo_banco: str = "docs/banco/catalogo.json"
    ignorar: list[str] = field(default_factory=list)
    tipos_com_ia: list[str] = field(default_factory=lambda: list(TIPOS_COM_IA))
    saida: Path = RAIZ / "saida"


def _local(nome: str) -> dict:
    arq = ESTADO / f"{nome}.json"
    try:
        return json.loads(arq.read_text(encoding="utf-8"))
    except Exception:
        return {}


def guardar_local(nome: str, **valores) -> None:
    ESTADO.mkdir(parents=True, exist_ok=True)
    dados = _local(nome)
    dados.update({k: v for k, v in valores.items() if v is not None})
    (ESTADO / f"{nome}.json").write_text(json.dumps(dados, ensure_ascii=False, indent=1), encoding="utf-8")


# Dados da máquina fora do OneDrive (a pasta do Uncle fica na área de trabalho, que o OneDrive sincroniza,
# e clone de Git dentro do OneDrive dá conflito de arquivo travado).
DADOS = Path(os.environ["LOCALAPPDATA"]) / "UncleFluzzer" if os.name == "nt" and os.environ.get("LOCALAPPDATA") else RAIZ


def clone_padrao(nome: str) -> Path:
    """Onde o Uncle guarda o clone do sistema quando ninguém indicou outro lugar."""
    return DADOS / "repos" / nome


def sistemas() -> list[str]:
    return sorted(p.stem for p in (RAIZ / "sistemas").glob("*.toml"))


def carregar(nome: str, repositorio: str | None = None) -> Sistema:
    arquivo = RAIZ / "sistemas" / f"{nome}.toml"
    dados = tomllib.loads(arquivo.read_text(encoding="utf-8"))
    local = _local(nome)
    escolhido = repositorio or local.get("repositorio") or dados.get("repositorio")
    repo = Path(escolhido).expanduser() if escolhido else clone_padrao(nome)
    if not repo.is_absolute():
        repo = (RAIZ / repo).resolve()
    if not repo.exists() and not repositorio and not local.get("repositorio"):
        repo = clone_padrao(nome)
    return Sistema(
        nome=nome,
        titulo=dados.get("titulo", nome),
        repositorio=repo,
        remoto=dados.get("remoto"),
        descricao=dados.get("descricao", ""),
        pasta_funcoes=dados.get("pasta_funcoes", "supabase/functions"),
        pasta_compartilhada=dados.get("pasta_compartilhada", "_shared"),
        pasta_frente=dados.get("pasta_frente", "src"),
        config_funcoes=dados.get("config_funcoes", "supabase/config.toml"),
        catalogo_banco=dados.get("catalogo_banco", "docs/banco/catalogo.json"),
        ignorar=list(dados.get("ignorar", [])),
        tipos_com_ia=list(dados.get("tipos_com_ia", TIPOS_COM_IA)),
        saida=Path(dados.get("saida", RAIZ / "saida")),
    )
