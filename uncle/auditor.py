"""Auditor (segunda passada): confere cada afirmação de cada ficha contra o mesmo contexto que o cartógrafo leu.

Recebe o contexto do objeto e a ficha, numerada item por item, e devolve um veredito por item (confirmado,
corrigido, sem_prova, falso), sempre com a linha que prova, mais o que a ficha deixou de dizer e importa.
O pedido manda desconfiar: um item só é confirmado se a linha citada, ou outra do contexto, mostra o que ele diz.
As provas do auditor passam pela mesma conferência mecânica do cartógrafo."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from . import precos
from .cartografo import (CARACTERES_POR_TOKEN, ESTADOS, Cartografo, chave_objeto, contexto, indexar,  # noqa: F401
                         prova_valida)

SECOES = ["afirmacoes", "riscos", "dispara", "e_disparado_por"]
# partes do sistema para auditar em levas separadas; o que não é back-end é front-end
BACKEND = {"servidor", "compartilhado", "funcao_banco", "gatilho", "rotina", "tabela", "view", "bucket"}
PARTES = {"backend": "back-end (servidor, banco, rotinas e código compartilhado)", "frontend": "front-end (telas, componentes, hooks e bibliotecas)"}


def da_parte(tipo: str, parte: str | None) -> bool:
    return not parte or (tipo in BACKEND) == (parte == "backend")
VEREDITOS = ["confirmado", "corrigido", "sem_prova", "falso"]
MAX_SAIDA = 12000
SAIDA_ESTIMADA = 4000  # a amostra de 11/12 saiu com cerca de 3.800 tokens por auditoria

ESQUEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["estado", "itens", "faltou"],
    "properties": {
        "estado": {"type": "object", "additionalProperties": False, "required": ["veredito", "valor_correto", "motivo", "prova"],
                   "properties": {"veredito": {"type": "string", "enum": VEREDITOS},
                                  "valor_correto": {"type": "string", "enum": ESTADOS},
                                  "motivo": {"type": "string"}, "prova": {"type": "string"}}},
        "itens": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["secao", "indice", "veredito", "correcao", "prova"],
            "properties": {"secao": {"type": "string", "enum": SECOES}, "indice": {"type": "integer"},
                           "veredito": {"type": "string", "enum": VEREDITOS},
                           "correcao": {"type": "string"}, "prova": {"type": "string"}}}},
        "faltou": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["texto", "prova"],
            "properties": {"texto": {"type": "string"}, "prova": {"type": "string"}}}},
    },
}

SISTEMA = """Você é o auditor do Uncle Fluzzer. Outro modelo (o cartógrafo) leu o contexto abaixo e escreveu a ficha \
de um objeto do sistema. Sua tarefa é conferir a ficha item por item contra o contexto, como um revisor exigente que \
foi pago para achar erro, e não para concordar.

Para cada item numerado da ficha, e para o estado, dê um veredito:
- "confirmado": a linha citada, ou outra linha do contexto, mostra o que o item diz, inteiro e sem exagero.
- "corrigido": o item tem fundo certo mas erra um detalhe (linha, alcance, efeito, nome). Escreva em "correcao" a \
versão certa, numa ou duas frases.
- "sem_prova": nem a linha citada nem o resto do contexto sustentam o item; pode até ser verdade, mas não se vê aqui.
- "falso": o contexto mostra o contrário. Diga em "correcao" o que o contexto mostra.

Regras:
1. Leia a linha citada de verdade antes de julgar. Prova que aponta para linha que não diz aquilo não é prova.
2. Toda "prova" sua segue o formato "caminho/do/arquivo.ts:123", "caminho:120-140" ou "catalogo:<id>", com caminho \
e linha exatamente como aparecem no contexto. Em "confirmado", a prova é a linha que confirma.
3. Julgue todos os itens, um por um, usando "secao" e "indice" exatamente como numerados na ficha.
4. Em "faltou", no máximo 5 coisas importantes que a ficha deixou de dizer (um risco real, um chamador, um efeito \
no lead), cada uma com prova. Sem prova, não entra.
5. Português do Brasil, frases inteiras, sem travessão. "correcao" vazia quando o veredito é "confirmado"."""


def sha_ficha(ficha: dict) -> str:
    return hashlib.sha1(json.dumps(ficha, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:16]


def ficha_numerada(ficha: dict) -> str:
    linhas = [f"faz: {ficha.get('faz', '')}",
              f"estado: {ficha['estado']['valor']} | motivo: {ficha['estado']['motivo']} | prova: {ficha['estado']['prova']}"]
    for s in SECOES:
        for i, x in enumerate(ficha.get(s, [])):
            corpo = " | ".join(f"{k}: {v}" for k, v in x.items() if k != "prova")
            linhas.append(f"[{s} {i}] {corpo} | prova: {x.get('prova', '')}")
    for d in ficha.get("duvidas", []):
        linhas.append(f"dúvida do cartógrafo: {d}")
    return "\n".join(linhas)


def parametros(modelo: str, texto_contexto: str, ficha: dict) -> dict:
    return {
        "model": modelo,
        "max_tokens": MAX_SAIDA,
        "system": SISTEMA,
        "messages": [{"role": "user", "content": texto_contexto + "\n\n# Ficha a auditar\n" + ficha_numerada(ficha)
                      + "\n\nAudite a ficha item por item."}],
        "output_config": {"format": {"type": "json_schema", "schema": ESQUEMA}},
    }


def ler_ficha(pasta: Path, oid: str) -> dict | None:
    f = pasta / "fichas" / f"{chave_objeto(oid)}.json"
    try:
        return json.loads(f.read_text(encoding="utf-8"))
    except Exception:
        return None


def ler_auditoria(pasta: Path, oid: str) -> dict | None:
    f = pasta / "auditorias" / f"{chave_objeto(oid)}.json"
    try:
        return json.loads(f.read_text(encoding="utf-8"))
    except Exception:
        return None


def pendentes(pasta: Path) -> list[str]:
    """Objetos com ficha e sem auditoria válida (auditoria de outra versão da ficha não vale)."""
    ids = []
    for f in sorted((pasta / "fichas").glob("*.json")) if (pasta / "fichas").exists() else []:
        try:
            r = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        a = ler_auditoria(pasta, r["id"])
        if not a or a.get("ficha_sha") != sha_ficha(r["ficha"]):
            ids.append(r["id"])
    return ids


def estimar(pasta: Path, inv: dict, repo: Path, sistema_txt: str, ids: list[str]) -> dict:
    indice = indexar(inv)
    entrada = 0
    for oid in ids:
        r = ler_ficha(pasta, oid)
        texto = contexto(oid, inv, repo, sistema_txt, indice) + ficha_numerada(r["ficha"]) if r else ""
        entrada += int((len(texto) + len(SISTEMA) + len(json.dumps(ESQUEMA))) / CARACTERES_POR_TOKEN) + 300
    saida = SAIDA_ESTIMADA * len(ids)
    por_modelo = {m: {"nome": p["nome"], "lote": round(precos.custo(m, entrada, saida, True), 2),
                      "direto": round(precos.custo(m, entrada, saida, False), 2)} for m, p in precos.MODELOS.items()}
    return {"objetos": len(ids), "tokens_entrada": entrada, "tokens_saida": saida, "por_modelo": por_modelo,
            "nota": "estimativa conservadora (2,2 caracteres por token, 4.000 tokens de saída por auditoria)"}


def resumo(auditoria: dict, ficha: dict) -> dict:
    """Contagem por veredito e os itens da ficha que o auditor deixou sem julgar."""
    cont = {v: 0 for v in VEREDITOS}
    julgados = set()
    for it in auditoria.get("itens", []):
        cont[it["veredito"]] = cont.get(it["veredito"], 0) + 1
        julgados.add((it["secao"], it["indice"]))
    todos = {(s, i) for s in SECOES for i in range(len(ficha.get(s, [])))}
    return {**cont, "estado": auditoria["estado"]["veredito"], "itens_da_ficha": len(todos),
            "nao_julgados": sorted(f"{s} {i}" for s, i in todos - julgados),
            "divergencias": sum(cont[v] for v in ("corrigido", "sem_prova", "falso"))
                            + (auditoria["estado"]["veredito"] != "confirmado")}


class Auditor(Cartografo):
    NOME = "auditor"
    DIR = "auditorias"
    ESTADO_ARQ = "auditor.json"

    def pedido(self, oid: str, indice: dict, modelo: str) -> dict:
        r = ler_ficha(self.pasta, oid)
        return parametros(modelo, contexto(oid, self.inv, self.repo, self.sistema_txt, indice), r["ficha"])

    def guardar(self, oid: str, resultado: dict, uso: dict, modelo: str, lote: bool, cache: dict) -> dict:
        r = ler_ficha(self.pasta, oid)
        provas = [resultado["estado"].get("prova", "")] + [x["prova"] for x in resultado.get("itens", [])] \
            + [x["prova"] for x in resultado.get("faltou", [])]
        ruins = sorted({p for p in provas if not prova_valida(p, self.inv, self.repo, cache)})
        conf = {"provas": len(provas), "provas_ruins": ruins, "ok": not ruins}
        registro = {"id": oid, "modelo": modelo, "lote": lote, "ficha_sha": sha_ficha(r["ficha"]),
                    "modelo_da_ficha": r.get("modelo"),
                    "escrita_em": datetime.now(timezone.utc).isoformat(timespec="seconds"), "uso": uso,
                    "conferencia_mecanica": conf, "resumo": resumo(resultado, r["ficha"]), "auditoria": resultado}
        (self.dir_fichas / f"{chave_objeto(oid)}.json").write_text(json.dumps(registro, ensure_ascii=False, indent=1), encoding="utf-8")
        return conf
