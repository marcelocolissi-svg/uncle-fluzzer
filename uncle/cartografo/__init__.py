"""Cartógrafo: escreve a ficha de cada objeto pela API da Anthropic (ADR 0002).

O contexto de cada objeto é montado pelo código a partir do inventário (o próprio código com as linhas
numeradas, quem o chama, o que ele toca, a definição no banco), para que o mesmo objeto receba sempre
o mesmo contexto. A resposta vem em formato estruturado e passa por uma conferência mecânica das provas
antes de valer: prova que não existe no repositório ou ID que não existe no inventário fica marcado."""

from __future__ import annotations

import hashlib
import json
import re
import threading
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

from .. import precos

LIMITE_CONTEXTO = 180_000  # caracteres; perto de 55 mil tokens, longe da faixa cara do Haiku
MAX_SAIDA = 16000  # 4000 cortou as peças grandes na primeira amostra real (11/12)
SAIDA_ESTIMADA = 2500  # tokens por ficha, para a estimativa; a amostra real de 11/12 deu 2.140 em média
CARACTERES_POR_TOKEN = 2.2  # medido em 12/12 contra 20 auditorias reais: a conta com 3 subestimava a entrada em cerca de 35%

ESTADOS = ["ligado", "desligado", "quebrado", "sem_uso", "desconhecido"]


class Cortada(Exception):
    """Resposta cortada no limite de tokens: guarda o uso, porque o pedido foi cobrado mesmo assim."""
    def __init__(self, uso: dict):
        super().__init__("resposta cortada no limite de tokens")
        self.uso = uso

ESQUEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["faz", "estado", "dispara", "e_disparado_por", "riscos", "afirmacoes", "duvidas"],
    "properties": {
        "faz": {"type": "string"},
        "estado": {"type": "object", "additionalProperties": False, "required": ["valor", "motivo", "prova"],
                   "properties": {"valor": {"type": "string", "enum": ESTADOS},
                                  "motivo": {"type": "string"}, "prova": {"type": "string"}}},
        "dispara": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["alvo", "como", "prova"],
            "properties": {"alvo": {"type": "string"}, "como": {"type": "string"}, "prova": {"type": "string"}}}},
        "e_disparado_por": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["origem", "como", "prova"],
            "properties": {"origem": {"type": "string"}, "como": {"type": "string"}, "prova": {"type": "string"}}}},
        "riscos": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["risco", "efeito", "prova"],
            "properties": {"risco": {"type": "string"}, "efeito": {"type": "string"}, "prova": {"type": "string"}}}},
        "afirmacoes": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["texto", "prova", "rotulo"],
            "properties": {"texto": {"type": "string"}, "prova": {"type": "string"},
                           "rotulo": {"type": "string", "enum": ["fato", "inferencia"]}}}},
        "duvidas": {"type": "array", "items": {"type": "string"}},
    },
}

SISTEMA = """Você é o cartógrafo do Uncle Fluzzer, o mapeador de arquitetura de sistemas da Fluzzer. \
Você escreve a ficha de UM objeto do sistema descrito abaixo, lendo só o contexto que recebe.

Regras, sem exceção:
1. Só afirme o que o contexto mostra. Se o contexto não basta, diga em "duvidas" e use o estado "desconhecido".
2. Toda afirmação leva prova num destes formatos: "caminho/do/arquivo.ts:123" ou "caminho/do/arquivo.ts:120-140" \
(caminho e linha exatamente como aparecem no contexto), ou "catalogo:<id do objeto>" para a definição vinda da foto do banco. \
Nada de prova vaga.
3. Rótulo "fato" quando a linha citada mostra a afirmação diretamente; "inferencia" quando você deduziu.
4. Estado: "ligado" quando algo no contexto aciona o objeto (chamador, gatilho, rotina, rota de tela, import usado); \
"desligado" quando o próprio código o desativa (bandeira, retorno antecipado, configuração); "quebrado" quando o contexto \
mostra que ele não pode funcionar (chama algo inexistente, coluna errada); "sem_uso" quando nada no contexto o aciona e o \
contexto é suficiente para dizer isso; "desconhecido" nos outros casos. Função do servidor sem chamador no código pode ser \
chamada por webhook externo ou rotina do banco: sem a foto do banco no contexto, isso é "desconhecido", não "sem_uso".
5. Em "alvo" e "origem", use os IDs exatos que aparecem no contexto (por exemplo "tabela.deals" ou "servidor.ai-reply"). \
Para algo fora do sistema use "externo:<nome>" (por exemplo "externo:Zernio" ou "externo:API da Anthropic").
6. "faz" tem de uma a três frases, para quem não programa entender. Riscos só os que o código mostra, com o efeito no \
lead ou na operação. Português do Brasil, frases inteiras, sem travessão.
7. Seja enxuto, mesmo em objeto grande: no máximo 12 afirmações, 6 riscos, 10 itens em "dispara", 10 em \
"e_disparado_por" e 5 dúvidas, escolhendo os mais importantes. Cada texto com no máximo duas frases."""


def chave_objeto(oid: str) -> str:
    return "o" + hashlib.sha1(oid.encode("utf-8")).hexdigest()[:24]


def _agrupar(arestas: list[dict], campo: str) -> list[str]:
    g: dict[tuple[str, str], list[str]] = defaultdict(list)
    for a in arestas:
        g[(a[campo], a["tipo"])].append(a["prova"])
    def chave(p: str):
        arq, _, ln = p.rpartition(":")
        return (arq, int(ln.split("-")[0])) if ln.split("-")[0].isdigit() else (p, 0)
    linhas = []
    for (alvo, tipo), provas in sorted(g.items()):
        provas = sorted(set(provas), key=chave)  # ordem estável: o contexto não depende da ordem de leitura
        extra = f" (+{len(provas) - 4})" if len(provas) > 4 else ""
        linhas.append(f"- {tipo} {alvo}: {', '.join(provas[:4])}{extra}")
    return linhas


def contexto(oid: str, inv: dict, repo: Path, sistema_txt: str, indice: dict | None = None) -> str:
    """Monta, sempre do mesmo jeito, o texto que o cartógrafo lê sobre um objeto."""
    o = inv["objetos"][oid]
    indice = indice or indexar(inv)
    saem = indice["saem"].get(oid, [])
    chegam = indice["chegam"].get(oid, [])
    partes = [f"# Sistema\n{sistema_txt}", f"# Objeto\nID: {oid}\nTipo: {o['tipo']}\nLinhas de código: {o.get('linhas', 0)}"]
    if "verify_jwt" in o:
        partes[-1] += f"\nverify_jwt no config.toml: {o['verify_jwt']} (None quer dizer padrão da plataforma)"
    if o.get("origem"):
        partes[-1] += f"\nOrigem: {o['origem']}"
    partes.append("# O que este objeto toca (inventário mecânico, com arquivo e linha)\n" + ("\n".join(_agrupar(saem, "para")) or "(nada encontrado)"))
    partes.append("# Quem chega neste objeto (inventário mecânico)\n" + ("\n".join(_agrupar(chegam, "de")) or "(nenhum chamador encontrado no código)"))
    avisos = [a for a in inv.get("avisos", []) if a.get("alvo") == oid or a.get("de") == oid]
    if avisos:
        partes.append("# Avisos mecânicos sobre ele\n" + "\n".join("- " + json.dumps(a, ensure_ascii=False) for a in avisos))
    if inv.get("banco", {}).get("estado") != "lido":
        partes.append("# Foto do banco\nAusente nesta rodada: gatilhos, rotinas, políticas e funções do banco não estão no contexto.")
    if o.get("dados"):
        partes.append(f"# Definição na foto do banco (prova: catalogo:{oid})\n" + json.dumps(o["dados"], ensure_ascii=False, indent=1)[:60_000])
    vizinhos = []
    for a in chegam + saem:
        outro = a["de"] if a["para"] == oid else a["para"]
        v = inv["objetos"].get(outro)
        if v and v.get("dados") and outro not in vizinhos and outro != oid:
            vizinhos.append(outro)
    if vizinhos:
        ordem = {"funcao_banco": 0, "gatilho": 1, "rotina": 2, "view": 3}
        vizinhos.sort(key=lambda v: ordem.get(inv["objetos"][v]["tipo"], 9))
        trechos = []
        for vid in vizinhos[:12]:
            d = inv["objetos"][vid]["dados"]
            if inv["objetos"][vid]["tipo"] == "tabela":
                texto = ("colunas: " + ", ".join(f'{c["nome"]} {c["tipo"]}' for c in d.get("colunas") or [])
                         + f'\ngatilhos: {", ".join(d.get("gatilhos") or []) or "nenhum"}; RLS: {d.get("rls")}; linhas: {d.get("linhas")}')
            else:
                texto = d.get("definicao") or ("\n\n".join(x.get("definicao") or "" for x in d.get("sobrecargas", [])) if d.get("sobrecargas") else "") \
                    or json.dumps(d, ensure_ascii=False)
            trechos.append(f"## {vid} (prova: catalogo:{vid})\n{texto[:5000]}" + ("\n[corte]" if len(texto) > 5000 else ""))
        partes.append("# Definições, na foto do banco, das peças ligadas a esta\n" + "\n\n".join(trechos))
    usado = sum(len(p) for p in partes)
    for arq in o.get("arquivos", []):
        caminho = repo / arq["caminho"]
        try:
            linhas = caminho.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            partes.append(f"=== {arq['caminho']} (não foi possível ler) ===")
            continue
        corpo, total = [], 0
        for i, l in enumerate(linhas, start=1):
            linha = f"{i:>5}| {l}"
            if usado + total + len(linha) > LIMITE_CONTEXTO:
                corpo.append(f"[corte: linhas {i} a {len(linhas)} de {arq['caminho']} ficaram fora do contexto]")
                break
            corpo.append(linha)
            total += len(linha) + 1
        partes.append(f"=== {arq['caminho']} ({len(linhas)} linhas) ===\n" + "\n".join(corpo))
        usado += total
    return "\n\n".join(partes)


def indexar(inv: dict) -> dict:
    saem, chegam = defaultdict(list), defaultdict(list)
    for a in inv.get("arestas", []):
        saem[a["de"]].append(a)
        chegam[a["para"]].append(a)
    return {"saem": saem, "chegam": chegam}


GERADOS = ("integrations/supabase/types.ts", ".d.ts")  # código gerado por ferramenta: ficha mecânica


def precisa_ia(o: dict, tipos: list[str]) -> bool:
    if o["tipo"] not in tipos or o.get("origem") == "referenciado_no_codigo":
        return False
    return not any(a["caminho"].endswith(GERADOS) for a in o.get("arquivos", []))


def alvos_com_ia(inv: dict, tipos: list[str]) -> list[str]:
    return [oid for oid, o in inv["objetos"].items() if precisa_ia(o, tipos)]


def parametros(modelo: str, texto: str) -> dict:
    return {
        "model": modelo,
        "max_tokens": MAX_SAIDA,
        "system": SISTEMA,
        "messages": [{"role": "user", "content": texto + "\n\nEscreva a ficha deste objeto."}],
        "output_config": {"format": {"type": "json_schema", "schema": ESQUEMA}},
    }


def estimar(inv: dict, repo: Path, sistema_txt: str, tipos: list[str], ids: list[str] | None = None) -> dict:
    ids = ids if ids is not None else alvos_com_ia(inv, tipos)
    indice = indexar(inv)
    entrada = 0
    for oid in ids:
        entrada += int((len(contexto(oid, inv, repo, sistema_txt, indice)) + len(SISTEMA) + len(json.dumps(ESQUEMA))) / CARACTERES_POR_TOKEN) + 300
    saida = SAIDA_ESTIMADA * len(ids)
    por_modelo = {m: {"nome": p["nome"],
                      "lote": round(precos.custo(m, entrada, saida, True), 2),
                      "direto": round(precos.custo(m, entrada, saida, False), 2)}
                  for m, p in precos.MODELOS.items()}
    return {"objetos": len(ids), "tokens_entrada": entrada, "tokens_saida": saida, "por_modelo": por_modelo,
            "nota": "estimativa conservadora (2,2 caracteres por token, 2.500 tokens de saída por ficha)"}


# ---------- conferência mecânica das provas ----------

RE_PROVA = re.compile(r"^(?P<arq>[^:\s]+):(?P<ini>\d+)(?:-(?P<fim>\d+))?$")


PREFIXOS_CURTOS = ("supabase/functions/", "src/")  # prova que cita "zernio-webhook/index.ts:30" sem a pasta de cima


def _uma_prova(p: str, inv: dict, repo: Path, linhas_cache: dict) -> tuple[bool, str | None]:
    if p.startswith("catalogo:"):
        o = inv["objetos"].get(p[9:])
        return bool(o and o.get("origem") == "catalogo_do_banco"), None
    m = RE_PROVA.match(p)
    if not m:
        return False, None
    arq = m["arq"]
    if arq not in linhas_cache:
        caminho = repo / arq
        if not caminho.is_file():
            caminho = next((repo / (pre + arq) for pre in PREFIXOS_CURTOS if (repo / (pre + arq)).is_file()), caminho)
        try:
            linhas_cache[arq] = caminho.read_text(encoding="utf-8", errors="replace").count("\n") + 1
        except OSError:
            linhas_cache[arq] = 0
    n = linhas_cache[arq]
    ini, fim = int(m["ini"]), int(m["fim"] or m["ini"])
    return 1 <= ini <= fim <= n, arq


def prova_valida(p: str, inv: dict, repo: Path, linhas_cache: dict) -> bool:
    """Prova no formato caminho:linha, caminho:ini-fim ou catalogo:<id>, apontando para algo que existe.

    Aceita várias provas no mesmo campo, separadas por vírgula ou ponto e vírgula (todas precisam conferir),
    um trecho solto depois de uma prova do mesmo arquivo ("x.ts:191-215, 287-331" ou "x.ts:441 e :486")
    e ignora observações entre parênteses."""
    p = re.sub(r"\s*\([^)]*\)", "", (p or "")).strip()
    partes = [x.strip() for x in re.split(r"[;,]|\s+e\s+", p) if x.strip()]
    if not partes:
        return False
    ultimo = None
    for parte in partes:
        if ultimo and re.fullmatch(r":?\d+(?:-\d+)?", parte):
            parte = f"{ultimo}:{parte.lstrip(':')}"
        ok, arq = _uma_prova(parte, inv, repo, linhas_cache)
        if not ok:
            return False
        ultimo = arq or ultimo
    return True


def conferir(ficha: dict, inv: dict, repo: Path, linhas_cache: dict) -> dict:
    """Confere, sem IA, se cada prova aponta para um arquivo e linha que existem e se cada ID existe."""
    objetos = inv["objetos"]

    def prova_ok(p: str) -> bool:
        return prova_valida(p, inv, repo, linhas_cache)

    def id_ok(i: str) -> bool:
        return i.startswith("externo:") or i in objetos

    provas = [ficha["estado"].get("prova", "")] + [x["prova"] for k in ("dispara", "e_disparado_por", "riscos", "afirmacoes") for x in ficha.get(k, [])]
    ruins = sorted({p for p in provas if not prova_ok(p)})
    ids = [x["alvo"] for x in ficha.get("dispara", [])] + [x["origem"] for x in ficha.get("e_disparado_por", [])]
    desconhecidos = sorted({i for i in ids if not id_ok(i)})
    return {"provas": len(provas), "provas_ruins": ruins, "ids_desconhecidos": desconhecidos,
            "ok": not ruins and not desconhecidos}


# ---------- a rodada ----------

class Cartografo:
    """Roda o cartógrafo sobre uma rodada (pasta com inventario.json) e grava uma ficha por objeto.

    Também é o molde das outras passadas por objeto (o auditor herda daqui e troca NOME, DIR, ESTADO_ARQ,
    pedido e guardar)."""

    NOME = "cartógrafo"
    DIR = "fichas"
    ESTADO_ARQ = "cartografo.json"

    def pedido(self, oid: str, indice: dict, modelo: str) -> dict:
        return parametros(modelo, contexto(oid, self.inv, self.repo, self.sistema_txt, indice))

    def guardar(self, oid: str, resultado: dict, uso: dict, modelo: str, lote: bool, cache: dict) -> dict:
        return self._guardar_ficha(oid, resultado, uso, modelo, lote, cache)

    def __init__(self, pasta: Path, repo: Path, sistema_txt: str, cliente, eventos=None):
        self.pasta = pasta
        self.repo = repo
        self.sistema_txt = sistema_txt
        self.cliente = cliente
        self.eventos = eventos or (lambda tipo, texto: None)
        self.inv = json.loads((pasta / "inventario.json").read_text(encoding="utf-8"))
        self.dir_fichas = pasta / self.DIR
        self.dir_fichas.mkdir(exist_ok=True)
        self.arq_estado = pasta / self.ESTADO_ARQ
        self.trava = threading.Lock()
        self.parar = threading.Event()
        self.estado = self._ler_estado()

    def _ler_estado(self) -> dict:
        try:
            return json.loads(self.arq_estado.read_text(encoding="utf-8"))
        except Exception:
            return {}

    def _gravar_estado(self) -> None:
        tmp = self.arq_estado.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.estado, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.arq_estado)

    def ja_feitos(self) -> set[str]:
        feitos = set()
        for f in self.dir_fichas.glob("*.json"):
            try:
                feitos.add(json.loads(f.read_text(encoding="utf-8"))["id"])
            except Exception:
                pass
        return feitos

    def _guardar_ficha(self, oid: str, ficha: dict, uso: dict, modelo: str, lote: bool, cache: dict) -> dict:
        conf = conferir(ficha, self.inv, self.repo, cache)
        registro = {"id": oid, "modelo": modelo, "lote": lote,
                    "contexto_sha": hashlib.sha1(contexto(oid, self.inv, self.repo, self.sistema_txt).encode("utf-8")).hexdigest()[:16],
                    "escrita_em": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    "uso": uso, "conferencia_mecanica": conf, "ficha": ficha}
        (self.dir_fichas / f"{chave_objeto(oid)}.json").write_text(json.dumps(registro, ensure_ascii=False, indent=1), encoding="utf-8")
        return conf

    def _somar(self, uso: dict, modelo: str, lote: bool, conf: dict | None, falha: str | None = None) -> None:
        with self.trava:
            e = self.estado
            e["tokens_entrada"] = e.get("tokens_entrada", 0) + uso.get("input_tokens", 0)
            e["tokens_saida"] = e.get("tokens_saida", 0) + uso.get("output_tokens", 0)
            e["custo_usd"] = round(e.get("custo_usd", 0.0) + precos.custo_uso(modelo, uso, lote), 4)
            if falha:
                e["falhas"] = e.get("falhas", 0) + 1
            else:
                e["feitos"] = e.get("feitos", 0) + 1
                if conf and not conf["ok"]:
                    e["com_prova_ruim"] = e.get("com_prova_ruim", 0) + 1
            self._gravar_estado()

    @staticmethod
    def _texto(msg: dict) -> str:
        return next((b["text"] for b in msg.get("content", []) if b.get("type") == "text"), "")

    def iniciar(self, ids: list[str], modelo: str, modo: str, teto_usd: float) -> None:
        self.estado = {"modelo": modelo, "modo": modo, "teto_usd": teto_usd, "total": len(ids), "feitos": 0, "falhas": 0,
                       "com_prova_ruim": 0, "tokens_entrada": 0, "tokens_saida": 0, "custo_usd": 0.0,
                       "inicio": datetime.now(timezone.utc).isoformat(timespec="seconds"), "situacao": "rodando",
                       "ids": ids}
        self._gravar_estado()

    def rodar_direto(self, ids: list[str], modelo: str, teto_usd: float, paralelo: int = 4, ao_objeto=None) -> None:
        """Um pedido por objeto, alguns ao mesmo tempo; para sozinho se o custo real passar do teto."""
        cache: dict = {}
        indice = indexar(self.inv)

        def um(oid: str):
            if self.parar.is_set():
                return
            if self.estado.get("custo_usd", 0) >= teto_usd:
                self.parar.set()
                self.eventos("aviso", f"teto de US$ {teto_usd:.2f} alcançado; o {self.NOME} parou")
                return
            if ao_objeto:
                ao_objeto(oid)
            try:
                msg = self.cliente.mensagem(self.pedido(oid, indice, modelo))
                if msg.get("stop_reason") == "max_tokens":
                    raise Cortada(msg.get("usage", {}))
                ficha = json.loads(self._texto(msg))
                conf = self.guardar(oid, ficha, msg.get("usage", {}), modelo, False, cache)
                self._somar(msg.get("usage", {}), modelo, False, conf)
            except Exception as e:  # uma falha não derruba a rodada; o uso de resposta cortada entra no custo
                self._somar(getattr(e, "uso", None) or {}, modelo, False, None, falha=str(e))
                self.eventos("falha", f"{oid}: {str(e)[:200]}")

        with ThreadPoolExecutor(max_workers=paralelo) as ex:
            list(ex.map(um, ids))
        self.estado["situacao"] = "parado" if self.parar.is_set() else "concluido"
        self.estado["fim"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        self._gravar_estado()

    def enviar_lote(self, ids: list[str], modelo: str) -> str:
        indice = indexar(self.inv)
        pedidos = [{"custom_id": chave_objeto(oid), "params": self.pedido(oid, indice, modelo)} for oid in ids]
        r = self.cliente.criar_lote(pedidos)
        self.estado.update({"lote_id": r["id"], "lote_situacao": r.get("processing_status"),
                            "mapa_ids": {chave_objeto(o): o for o in ids}})
        self._gravar_estado()
        return r["id"]

    def acompanhar_lote(self, cada: float = 30.0) -> None:
        """Espera o lote terminar (normalmente menos de uma hora) e grava as fichas. Retoma depois de reiniciar."""
        lote_id = self.estado["lote_id"]
        while not self.parar.is_set():
            r = self.cliente.ver_lote(lote_id)
            self.estado["lote_situacao"] = r.get("processing_status")
            self.estado["lote_contagem"] = r.get("request_counts", {})
            self._gravar_estado()
            if r.get("processing_status") == "ended":
                self._recolher(r["results_url"])
                return
            self.parar.wait(cada)

    def _recolher(self, url: str) -> None:
        modelo = self.estado["modelo"]
        mapa = self.estado.get("mapa_ids", {})
        cache: dict = {}
        for linha in self.cliente.resultados_lote(url):
            oid = mapa.get(linha.get("custom_id"))
            res = linha.get("result", {})
            if not oid:
                continue
            if res.get("type") != "succeeded":
                self._somar({}, modelo, True, None, falha=res.get("type", "?"))
                self.eventos("falha", f"{oid}: {res.get('type')} {json.dumps(res.get('error', {}), ensure_ascii=False)[:160]}")
                continue
            msg = res["message"]
            try:
                if msg.get("stop_reason") == "max_tokens":
                    raise Cortada(msg.get("usage", {}))
                ficha = json.loads(self._texto(msg))
                conf = self.guardar(oid, ficha, msg.get("usage", {}), modelo, True, cache)
                self._somar(msg.get("usage", {}), modelo, True, conf)
            except Exception as e:
                self._somar(msg.get("usage", {}), modelo, True, None, falha=str(e))
                self.eventos("falha", f"{oid}: {str(e)[:200]}")
        self.estado["situacao"] = "concluido"
        self.estado["fim"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        self._gravar_estado()
