"""Inventário completo de um sistema, sem IA: código mais foto do banco."""

from __future__ import annotations

import json
import subprocess
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from .. import VERSAO
from ..config import Sistema
from . import banco, codigo


def _commit(repo: Path) -> str | None:
    try:
        return subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"], capture_output=True,
                              text=True, check=True).stdout.strip()
    except Exception:
        return None


def montar(sistema: Sistema) -> dict:
    cod = codigo.inventariar(sistema)
    bd = banco.ler(sistema)
    objetos = dict(cod["objetos"])
    avisos = list(cod["avisos"])
    arestas = list(cod["arestas"])
    if bd["estado"] == "lido":
        # O inventário do código chama de "tabela" tudo o que aparece em .from("x"). Com a foto do banco dá para
        # corrigir: view com esse nome é view, e bucket chamado em linha quebrada (storage\n.from("x")) é bucket.
        for a in arestas:
            if a["tipo"] == "acessa_tabela" and a["para"] not in bd["objetos"]:
                nome = a["para"].split(".", 1)[1]
                if f"view.{nome}" in bd["objetos"]:
                    a["para"] = f"view.{nome}"
                elif f"bucket.{nome}" in bd["objetos"]:
                    a["para"], a["tipo"] = f"bucket.{nome}", "usa_bucket"
        usados = {a["para"] for a in arestas}
        for oid in [o for o, x in objetos.items() if x.get("origem") == "referenciado_no_codigo" and o not in usados]:
            del objetos[oid]
        for oid, o in bd["objetos"].items():
            if oid in objetos:
                objetos[oid] = {**objetos[oid], **o, "origem": "catalogo_do_banco"}
            else:
                objetos[oid] = o
    arestas += list(bd.get("arestas", []))
    if bd["estado"] == "lido":
        for oid, o in objetos.items():
            if o.get("origem") == "referenciado_no_codigo" and o["tipo"] in ("tabela", "funcao_banco", "bucket"):
                provas = sorted({a["prova"] for a in arestas if a["para"] == oid})[:5]
                avisos.append({"tipo": "referencia_sem_objeto_no_banco", "alvo": oid, "provas": provas,
                               "nota": "citado no código e ausente dos schemas da aplicação na foto (pode ser de vault, auth ou storage)"})
        # Com a foto, "sem chamador" passa a valer para código e banco juntos: rotina do pg_cron e pg_net também chamam.
        chamados = {a["para"] for a in arestas if a["tipo"] in ("chama_servidor", "chama_servidor_por_url", "cita_nome_da_funcao", "agenda_servidor", "chama_servidor_pelo_banco")}
        for av in avisos:
            if av["tipo"] == "funcao_sem_chamador_no_codigo":
                av["tipo"] = "funcao_sem_chamador_no_codigo_nem_no_banco" if av["alvo"] not in chamados else "funcao_chamada_so_pelo_banco"
                av["nota"] = ("pode ser chamada por webhook externo (Zernio, Cal.com, formulário) ou à mão" if av["alvo"] not in chamados
                              else "chamada por rotina do pg_cron ou por pg_net, e não pelo código")
        for oid in {a["para"] for a in bd.get("arestas", [])} - set(objetos):
            if oid.startswith("servidor."):
                avisos.append({"tipo": "banco_chama_funcao_do_servidor_inexistente", "alvo": oid})
    else:
        avisos.append({"tipo": "catalogo_do_banco_ausente", "alvo": bd["caminho"],
                       "nota": "gatilhos, políticas, rotinas e funções do banco ficam fora até a foto existir"})
    return {
        "uncle": VERSAO,
        "sistema": sistema.nome,
        "titulo": sistema.titulo,
        "commit": _commit(sistema.repositorio),
        "repositorio": str(sistema.repositorio),
        "gerado_em": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "banco": {k: v for k, v in bd.items() if k not in ("objetos", "arestas")},
        "contagem": dict(sorted(Counter(o["tipo"] for o in objetos.values()
                                        if o.get("origem") != "referenciado_no_codigo").items())),
        "contagem_so_referenciados": dict(sorted(Counter(o["tipo"] for o in objetos.values()
                                                         if o.get("origem") == "referenciado_no_codigo").items())),
        "contagem_arestas": dict(sorted(Counter(a["tipo"] for a in arestas).items())),
        "contagem_avisos": dict(sorted(Counter(a["tipo"] for a in avisos).items())),
        "arquivos_lidos": cod["arquivos_lidos"],
        "objetos": dict(sorted(objetos.items())),
        "arestas": arestas,
        "avisos": avisos,
    }


def resumo_md(inv: dict) -> str:
    l = [f"# Inventário de {inv['titulo']}", "",
         f"Gerado em {inv['gerado_em']} pelo Uncle Fluzzer {inv['uncle']}, commit `{(inv['commit'] or '?')[:12]}`, "
         f"{inv['arquivos_lidos']} arquivos de código lidos. Inventário mecânico, sem IA: cada aresta tem arquivo e linha.", "",
         f"Foto do banco: **{inv['banco']['estado']}** (`{inv['banco']['caminho']}`).", "",
         "## Objetos por tipo", "", "| Tipo | Quantidade |", "|---|---|"]
    l += [f"| {t} | {n} |" for t, n in inv["contagem"].items()]
    l += ["", "Referenciados no código mas sem definição lida (tabelas e funções do banco esperam a foto do banco):", "",
          "| Tipo | Quantidade |", "|---|---|"]
    l += [f"| {t} | {n} |" for t, n in inv["contagem_so_referenciados"].items()]
    l += ["", "## Ligações encontradas no código", "", "| Tipo | Quantidade |", "|---|---|"]
    l += [f"| {t} | {n} |" for t, n in inv["contagem_arestas"].items()]
    l += ["", "## Avisos mecânicos", "", "| Aviso | Quantidade |", "|---|---|"]
    l += [f"| {t} | {n} |" for t, n in inv["contagem_avisos"].items()]
    for tipo in ("chamada_para_funcao_inexistente", "banco_chama_funcao_do_servidor_inexistente", "referencia_sem_objeto_no_banco",
                 "import_sem_arquivo", "catalogo_do_banco_ausente", "pasta_de_funcao_sem_index", "modulo_compartilhado_sem_import",
                 "funcao_sem_chamador_no_codigo_nem_no_banco", "funcao_chamada_so_pelo_banco"):
        itens = [a for a in inv["avisos"] if a["tipo"] == tipo]
        if itens:
            l += ["", f"### {tipo}", ""]
            for a in itens:
                extra = ", ".join(a.get("provas", [])[:3]) or a.get("prova", "") or a.get("nota", "")
                l.append(f"- `{a['alvo']}`" + (f" ({extra})" if extra else ""))
    return "\n".join(l) + "\n"


def gravar(inv: dict, sistema: Sistema) -> Path:
    pasta = sistema.saida / sistema.nome / inv["gerado_em"].replace(":", "").replace("+0000", "")
    pasta.mkdir(parents=True, exist_ok=True)
    (pasta / "inventario.json").write_text(json.dumps(inv, ensure_ascii=False, indent=1), encoding="utf-8")
    (pasta / "inventario.md").write_text(resumo_md(inv), encoding="utf-8")
    return pasta
