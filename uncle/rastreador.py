"""Rastreador (terceira passada): segue um fluxo do sistema de ponta a ponta com ferramentas próprias.

Cada fluxo é uma pergunta de negócio ("da mensagem que chega no Zernio até a resposta da Júlia chegar ao lead").
O modelo abre arquivos, busca texto no repositório, lê fichas, auditorias, ligações e definições do banco, e
entrega pela ferramenta entregar_relatorio o caminho passo a passo, os pontos onde o fluxo quebra ou cala uma falha,
e onde as fichas erraram. É um laço de ferramentas pela API (ADR 0002), com cache de prompt para não pagar de
novo a conversa inteira a cada passo, teto de gasto e limite de passos."""

from __future__ import annotations

import json
import re
import threading
from datetime import datetime, timezone
from pathlib import Path

from . import precos
from .auditor import ler_auditoria
from .cartografo import chave_objeto, indexar, prova_valida

MAX_PASSOS = 40
MAX_SAIDA = 8000
LIMITE_SAIDA_FERRAMENTA = 14000
PASTAS_FORA = ("node_modules/", ".git/", "dist/", "build/", "repos/")

RELATORIO = {
    "type": "object",
    "additionalProperties": False,
    "required": ["resumo", "passos", "pontos_de_falha", "divergencias_com_fichas", "duvidas"],
    "properties": {
        "resumo": {"type": "string"},
        "passos": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["ordem", "peca", "o_que_acontece", "prova"],
            "properties": {"ordem": {"type": "integer"}, "peca": {"type": "string"},
                           "o_que_acontece": {"type": "string"}, "prova": {"type": "string"}}}},
        "pontos_de_falha": {"type": "array", "items": {
            "type": "object", "additionalProperties": False,
            "required": ["onde", "o_que", "efeito_no_lead", "prova", "rotulo"],
            "properties": {"onde": {"type": "string"}, "o_que": {"type": "string"}, "efeito_no_lead": {"type": "string"},
                           "prova": {"type": "string"}, "rotulo": {"type": "string", "enum": ["fato", "inferencia"]}}}},
        "divergencias_com_fichas": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["peca", "a_ficha_diz", "o_codigo_mostra", "prova"],
            "properties": {"peca": {"type": "string"}, "a_ficha_diz": {"type": "string"},
                           "o_codigo_mostra": {"type": "string"}, "prova": {"type": "string"}}}},
        "duvidas": {"type": "array", "items": {"type": "string"}},
    },
}

FERRAMENTAS = [
    {"name": "ler_arquivo", "description": "Lê um arquivo do repositório com as linhas numeradas (até 400 linhas por vez).",
     "input_schema": {"type": "object", "additionalProperties": False, "required": ["caminho"],
                      "properties": {"caminho": {"type": "string"}, "de": {"type": "integer"}, "ate": {"type": "integer"}}}},
    {"name": "buscar", "description": "Busca um texto (ou expressão regular simples) no repositório e devolve arquivo:linha e a linha (até 40 achados).",
     "input_schema": {"type": "object", "additionalProperties": False, "required": ["texto"],
                      "properties": {"texto": {"type": "string"}, "pasta": {"type": "string", "description": "limita a uma pasta, como supabase/functions"}}}},
    {"name": "ficha", "description": "Devolve a ficha que o cartógrafo escreveu para um objeto do mapa (por exemplo servidor.ai-reply) e o resumo da auditoria, se houver.",
     "input_schema": {"type": "object", "additionalProperties": False, "required": ["id"], "properties": {"id": {"type": "string"}}}},
    {"name": "ligacoes", "description": "Lista quem chega a um objeto e o que ele toca, segundo o inventário mecânico, com prova.",
     "input_schema": {"type": "object", "additionalProperties": False, "required": ["id"], "properties": {"id": {"type": "string"}}}},
    {"name": "definicao_banco", "description": "Definição, na foto do banco, de uma tabela, função, gatilho, rotina ou bucket (por exemplo funcao_banco.mover_negocio).",
     "input_schema": {"type": "object", "additionalProperties": False, "required": ["id"], "properties": {"id": {"type": "string"}}}},
    {"name": "entregar_relatorio", "description": "Entrega o relatório final do fluxo. Use uma vez, no fim.", "input_schema": RELATORIO},
]

SISTEMA = """Você é o rastreador do Uncle Fluzzer. Recebe um fluxo de negócio de um sistema e o segue de ponta a ponta, \
abrindo o código e o banco com as ferramentas, sem supor nada que não tenha lido.

Como trabalhar:
1. Comece pelas peças de partida indicadas. Siga cada chamada, gravação, gatilho e rotina até o fim do fluxo ou até \
onde ele para. Use ficha e ligacoes para se orientar, mas confirme no código: a ficha pode estar errada.
2. Procure em especial onde uma falha passa calada (erro engolido, retorno sem aviso, laço que para), onde algo \
pode acontecer duas vezes, e onde o fluxo depende de algo desligado ou que não existe.
3. Toda prova segue o formato "caminho/do/arquivo.ts:123", "caminho:120-140" ou "catalogo:<id>", com linha que você leu.
4. Quando a ficha de uma peça disser algo que o código não confirma, registre em divergencias_com_fichas.
5. Economize: leia só os trechos que importam. Você tem no máximo {max_passos} ações. Termine chamando \
entregar_relatorio uma única vez. Português do Brasil, frases inteiras, sem travessão."""


class Ferramentas:
    def __init__(self, pasta: Path, repo: Path, inv: dict):
        self.pasta, self.repo, self.inv = pasta, repo, inv
        self.indice = indexar(inv)

    def _seguro(self, caminho: str) -> Path | None:
        p = (self.repo / caminho.lstrip("/")).resolve()
        return p if self.repo.resolve() in p.parents and p.is_file() else None

    def ler_arquivo(self, caminho: str, de: int = 1, ate: int | None = None) -> str:
        p = self._seguro(caminho)
        if not p:
            return f"arquivo não encontrado: {caminho}"
        linhas = p.read_text(encoding="utf-8", errors="replace").splitlines()
        de = max(1, de or 1)
        ate = min(len(linhas), ate or de + 399, de + 399)
        corpo = "\n".join(f"{i:>5}| {linhas[i - 1]}" for i in range(de, ate + 1))
        return f"=== {caminho} (linhas {de} a {ate} de {len(linhas)}) ===\n{corpo}"

    def buscar(self, texto: str, pasta: str | None = None) -> str:
        try:
            rx = re.compile(texto)
        except re.error:
            rx = re.compile(re.escape(texto))
        base = (self.repo / pasta) if pasta else self.repo
        achados = []
        for p in sorted(base.rglob("*")):
            rel = p.relative_to(self.repo).as_posix()
            if not p.is_file() or rel.startswith(PASTAS_FORA) or p.suffix not in (".ts", ".tsx", ".js", ".sql", ".toml", ".json", ".md"):
                continue
            if rel.endswith("integrations/supabase/types.ts"):
                continue
            for i, l in enumerate(p.read_text(encoding="utf-8", errors="replace").splitlines(), start=1):
                if rx.search(l):
                    achados.append(f"{rel}:{i}: {l.strip()[:200]}")
                    if len(achados) >= 40:
                        return "\n".join(achados) + "\n[mais achados cortados; refine a busca]"
        return "\n".join(achados) or "nada encontrado"

    def ficha(self, id: str) -> str:
        f = self.pasta / "fichas" / f"{chave_objeto(id)}.json"
        if not f.exists():
            return f"sem ficha para {id}"
        r = json.loads(f.read_text(encoding="utf-8"))
        a = ler_auditoria(self.pasta, id)
        return json.dumps({"ficha": r["ficha"], "auditoria": a["resumo"] if a else None}, ensure_ascii=False)

    def ligacoes(self, id: str) -> str:
        if id not in self.inv["objetos"]:
            return f"{id} não está no inventário"
        fmt = lambda arestas, campo: [f'{a["tipo"]} {a[campo]} ({a["prova"]})' for a in arestas[:80]]  # noqa: E731
        return json.dumps({"chegam": fmt(self.indice["chegam"].get(id, []), "de"),
                           "saem": fmt(self.indice["saem"].get(id, []), "para")}, ensure_ascii=False)

    def definicao_banco(self, id: str) -> str:
        o = self.inv["objetos"].get(id)
        if not o or not o.get("dados"):
            return f"{id} não está na foto do banco"
        return json.dumps(o["dados"], ensure_ascii=False)

    def executar(self, nome: str, entrada: dict) -> str:
        try:
            saida = getattr(self, nome)(**entrada)
        except Exception as e:
            saida = f"erro na ferramenta {nome}: {e}"
        return saida if len(saida) <= LIMITE_SAIDA_FERRAMENTA else saida[:LIMITE_SAIDA_FERRAMENTA] + "\n[corte: saída longa demais]"


def _com_cache(mensagens: list[dict]) -> list[dict]:
    """Marca só o último bloco da última mensagem para o cache de prompt (no máximo 4 marcas por pedido)."""
    out = []
    for i, m in enumerate(mensagens):
        cont = m["content"] if isinstance(m["content"], list) else [{"type": "text", "text": m["content"]}]
        cont = [{k: v for k, v in b.items() if k != "cache_control"} for b in cont]
        if i == len(mensagens) - 1 and cont:
            cont[-1] = {**cont[-1], "cache_control": {"type": "ephemeral"}}
        out.append({"role": m["role"], "content": cont})
    return out


def fluxos_do_sistema(sistema) -> list[dict]:
    import tomllib
    from .config import RAIZ
    dados = tomllib.loads((RAIZ / "sistemas" / f"{sistema.nome}.toml").read_text(encoding="utf-8"))
    return dados.get("fluxos", [])


class Rastreador:
    NOME = "rastreador"

    def __init__(self, pasta: Path, repo: Path, sistema_txt: str, cliente, eventos=None):
        self.pasta, self.repo, self.sistema_txt, self.cliente = pasta, repo, sistema_txt, cliente
        self.eventos = eventos or (lambda tipo, texto: None)
        self.inv = json.loads((pasta / "inventario.json").read_text(encoding="utf-8"))
        self.ferr = Ferramentas(pasta, repo, self.inv)
        self.dir = pasta / "fluxos"
        self.dir.mkdir(exist_ok=True)
        self.arq_estado = pasta / "rastreador.json"
        self.parar = threading.Event()
        self.trava = threading.Lock()
        self.estado: dict = {}

    def _gravar_estado(self) -> None:
        tmp = self.arq_estado.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.estado, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.arq_estado)

    def rodar(self, fluxos: list[dict], modelo: str, teto_usd: float, ao_passo=None) -> None:
        self.estado = {"modelo": modelo, "teto_usd": teto_usd, "total": len(fluxos), "feitos": 0, "falhas": 0,
                       "custo_usd": 0.0, "tokens_entrada": 0, "tokens_saida": 0, "situacao": "rodando",
                       "inicio": datetime.now(timezone.utc).isoformat(timespec="seconds"), "fluxos": [f["id"] for f in fluxos]}
        self._gravar_estado()
        for f in fluxos:
            if self.parar.is_set():
                break
            try:
                self._um(f, modelo, teto_usd, ao_passo)
                self.estado["feitos"] += 1
            except Exception as e:
                self.estado["falhas"] += 1
                self.eventos("falha", f"rastreador, fluxo {f['id']}: {str(e)[:200]}")
            self._gravar_estado()
        self.estado.pop("fluxo_atual", None); self.estado.pop("passo_atual", None)
        self.estado["situacao"] = "parado" if self.parar.is_set() else "concluido"
        self.estado["fim"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        self._gravar_estado()

    def _somar(self, uso: dict, modelo: str) -> float:
        c = precos.custo_uso(modelo, uso, False)
        with self.trava:
            self.estado["custo_usd"] = round(self.estado["custo_usd"] + c, 4)
            self.estado["tokens_entrada"] += uso.get("input_tokens", 0) + (uso.get("cache_read_input_tokens") or 0) + (uso.get("cache_creation_input_tokens") or 0)
            self.estado["tokens_saida"] += uso.get("output_tokens", 0)
            self.estado["tokens_cache_lidos"] = self.estado.get("tokens_cache_lidos", 0) + (uso.get("cache_read_input_tokens") or 0)
            self._gravar_estado()
        return c

    def _um(self, fluxo: dict, modelo: str, teto_usd: float, ao_passo) -> None:
        pergunta = (f"# Sistema\n{self.sistema_txt}\n\n# Fluxo a rastrear: {fluxo['titulo']}\n{fluxo['pergunta']}\n\n"
                    f"Peças de partida: {', '.join(fluxo.get('inicio', []))}.")
        sistema = [{"type": "text", "text": SISTEMA.replace("{max_passos}", str(MAX_PASSOS)), "cache_control": {"type": "ephemeral"}}]
        msgs: list[dict] = [{"role": "user", "content": [{"type": "text", "text": pergunta}]}]
        custo, passos, relatorio, usadas = 0.0, 0, None, []
        while passos < MAX_PASSOS and relatorio is None:
            if self.parar.is_set():
                raise RuntimeError("parado a pedido")
            if self.estado["custo_usd"] >= teto_usd:
                self.parar.set()
                self.eventos("aviso", f"teto de US$ {teto_usd:.2f} alcançado; o rastreador parou no fluxo {fluxo['id']}")
                raise RuntimeError("teto alcançado")
            passos += 1
            with self.trava:
                self.estado.update(fluxo_atual=fluxo["titulo"], passo_atual=passos, passo_max=MAX_PASSOS)
            if ao_passo:
                ao_passo(f"{fluxo['id']}, passo {passos}")
            params = {"model": modelo, "max_tokens": MAX_SAIDA, "system": sistema, "tools": FERRAMENTAS,
                      "messages": _com_cache(msgs)}
            if passos >= MAX_PASSOS - 2:
                params["tool_choice"] = {"type": "tool", "name": "entregar_relatorio"}
            msg = self.cliente.mensagem(params)
            custo += self._somar(msg.get("usage", {}), modelo)
            conteudo = msg.get("content", [])
            msgs.append({"role": "assistant", "content": conteudo})
            usos = [b for b in conteudo if b.get("type") == "tool_use"]
            if not usos:
                msgs.append({"role": "user", "content": [{"type": "text", "text": "Continue com as ferramentas e termine com entregar_relatorio."}]})
                continue
            resultados = []
            for b in usos:
                if b["name"] == "entregar_relatorio":
                    relatorio = b["input"]
                    break
                usadas.append(f'{b["name"]} {json.dumps(b["input"], ensure_ascii=False)[:120]}')
                resultados.append({"type": "tool_result", "tool_use_id": b["id"], "content": self.ferr.executar(b["name"], b["input"])})
            if relatorio is None:
                msgs.append({"role": "user", "content": resultados})
        if relatorio is None:
            raise RuntimeError(f"terminou {passos} passos sem entregar o relatório")
        cache: dict = {}
        provas = [x["prova"] for k in ("passos", "pontos_de_falha", "divergencias_com_fichas") for x in relatorio.get(k, [])]
        ruins = sorted({p for p in provas if not prova_valida(p, self.inv, self.repo, cache)})
        registro = {"id": fluxo["id"], "titulo": fluxo["titulo"], "pergunta": fluxo["pergunta"], "modelo": modelo,
                    "escrito_em": datetime.now(timezone.utc).isoformat(timespec="seconds"), "passos_usados": passos,
                    "ferramentas_usadas": usadas, "custo_usd": round(custo, 4),
                    "conferencia_mecanica": {"provas": len(provas), "provas_ruins": ruins, "ok": not ruins},
                    "relatorio": relatorio}
        (self.dir / f"{fluxo['id']}.json").write_text(json.dumps(registro, ensure_ascii=False, indent=1), encoding="utf-8")
        self.eventos("feita", f"fluxo {fluxo['id']} rastreado: {len(relatorio['pontos_de_falha'])} pontos de falha, "
                              f"{len(relatorio['divergencias_com_fichas'])} divergências com as fichas, US$ {custo:.2f}, {passos} passos")


def estimar(fluxos: list[dict]) -> dict:
    """Estimativa por faixa: o custo depende de quantos arquivos o rastreador decide abrir."""
    por = {}
    for m, p in precos.MODELOS.items():
        # 20 a 40 passos; conversa crescendo até 70 mil tokens, quase toda lida do cache; 600 tokens de saída por passo
        baixo = precos.custo(m, 20 * 2500, 20 * 600, False, 20 * 3000, 20 * 25000)
        alto = precos.custo(m, 40 * 3000, 40 * 700, False, 40 * 4000, 40 * 45000)
        por[m] = {"nome": p["nome"], "baixo": round(baixo * len(fluxos), 2), "alto": round(alto * len(fluxos), 2)}
    return {"fluxos": len(fluxos), "por_modelo": por, "nota": "faixa: o custo depende de quanto código cada fluxo pede para abrir"}
