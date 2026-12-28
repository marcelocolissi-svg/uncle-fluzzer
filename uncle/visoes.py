"""Visões geradas sem IA (0.3.0): os fluxos do rastreador em BPMN 2.0, o mapa mental do sistema e a vizinhança de
uma peça, com o caminho até a origem.

Tudo sai do que já está no disco: o inventário, as fichas e auditorias (estado), a conferência de uso (quais imports
são usados de verdade) e os relatórios do rastreador. Nada aqui chama a IA nem escreve no sistema mapeado."""

from __future__ import annotations

import hashlib
import json
import re
from collections import deque
from pathlib import Path
from xml.sax.saxutils import escape, quoteattr

from . import VERSAO, uso
from .cartografo import PREFIXOS_CURTOS

# --------------------------------------------------------------------------- nomes e camadas
CAMADAS = [  # (id, título, tipos)
    ("telas", "Telas", ["tela"]),
    ("componentes", "Componentes", ["componente", "componente_base"]),
    ("hooks", "Hooks e contextos", ["hook", "contexto"]),
    ("bibliotecas", "Bibliotecas da frente", ["lib", "config", "types", "styles", "integracao", "frente_outro"]),
    ("servidor", "Funções do servidor", ["servidor"]),
    ("compartilhado", "Código compartilhado do servidor", ["compartilhado"]),
    ("tabelas", "Tabelas e views", ["tabela", "view"]),
    ("funcoes_banco", "Funções do banco", ["funcao_banco"]),
    ("gatilhos", "Gatilhos", ["gatilho", "gatilho_plataforma"]),
    ("rotinas", "Rotinas agendadas", ["rotina"]),
    ("buckets", "Buckets", ["bucket"]),
]
FORA_DO_MAPA = {"teste", "migracao"}

# rótulo de cada ligação, no sentido "quem aciona -> quem é acionado"
ROTULO = {
    "importa": "usa", "acessa_tabela": "lê ou grava", "chama_rpc": "chama pelo rpc", "chama_servidor": "chama a função",
    "chama_servidor_por_url": "chama pela URL", "cita_nome_da_funcao": "cita o nome da função", "usa_bucket": "usa o bucket",
    "chama_funcao": "chama", "le_tabela": "lê", "grava_tabela": "grava", "vigia_tabela": "dispara o gatilho",
    "dispara_funcao": "roda a função", "agenda_servidor": "agenda a função", "agenda_funcao": "agenda a função",
    "publica_tabela": "publica em tempo real",
}
INVERTIDAS = {"vigia_tabela", "publica_tabela"}  # a tabela é que aciona o gatilho e a publicação


def nome_curto(oid: str) -> str:
    n = oid.split(".", 1)[1] if "." in oid else oid
    if n.startswith(("components/", "hooks/", "pages/", "lib/", "contexts/", "integrations/")):
        n = n.split("/", 1)[1]
    return n


# --------------------------------------------------------------------------- provas e trechos
def localizar(texto: str, existe) -> list[tuple[str, int, int]]:
    """Todas as provas "arquivo:linha" ou "arquivo:ini-fim" num texto, inclusive trecho solto do mesmo arquivo
    ("x.ts:191-215, 287-331", "x.ts:441 e :486"). existe(caminho) diz se o arquivo existe; caminho curto ganha o
    prefixo que existir."""
    saida: list[tuple[str, int, int]] = []
    atual = None
    limpo = re.sub(r"\([^)]*\)", " ", texto or "")
    for parte in re.split(r"[;,]|\s+e\s+", limpo):
        parte = parte.strip()
        m = re.search(r"([A-Za-z0-9_./@\[\]-]+\.[A-Za-z]{1,5}):(\d+)(?:-(\d+))?", parte)
        if m:
            arq = m.group(1)
            if not existe(arq):
                arq = next((p + arq for p in PREFIXOS_CURTOS if existe(p + arq)), arq)
            atual = arq
            ini = int(m.group(2))
            saida.append((arq, ini, int(m.group(3) or ini)))
            continue
        m = re.fullmatch(r":?(\d+)(?:-(\d+))?", parte)
        if m and atual:
            ini = int(m.group(1))
            saida.append((atual, ini, int(m.group(2) or ini)))
    return saida


def trecho(repo: Path, inv: dict, arquivo: str, ini: int, fim: int, contexto: int = 6) -> dict:
    """Linhas de um arquivo do inventário, com a faixa pedida marcada. Só lê arquivos que o inventário conhece."""
    shas = {f["caminho"]: f.get("sha") for o in inv["objetos"].values() for f in o.get("arquivos", [])}
    if arquivo not in shas:
        return {"erro": "arquivo fora do inventário"}
    try:
        bruto = (repo / arquivo).read_bytes()
    except OSError:
        return {"erro": "arquivo não abriu no clone"}
    variantes = (bruto, bruto.replace(b"\r\n", b"\n"), bruto.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
    mudou = bool(shas[arquivo]) and all(hashlib.sha1(v).hexdigest()[:12] != shas[arquivo] for v in variantes)
    linhas = bruto.decode("utf-8", errors="replace").replace("\r\n", "\n").split("\n")
    ini, fim = max(1, ini), max(ini, fim)
    contexto = max(0, min(contexto, 200))
    de, ate = max(1, ini - contexto), min(len(linhas), fim + contexto)
    if ate - de > 400:
        ate = de + 400
    return {"arquivo": arquivo, "ini": ini, "fim": fim, "de": de, "ate": ate, "total": len(linhas), "mudou": mudou,
            "linhas": [[n, linhas[n - 1]] for n in range(de, ate + 1)]}


# --------------------------------------------------------------------------- dados da rodada
class Rodada:
    """Lê uma vez o que as visões precisam de uma rodada."""

    def __init__(self, pasta: Path, repo: Path):
        self.pasta, self.repo = pasta, repo
        self.inv = json.loads((pasta / "inventario.json").read_text(encoding="utf-8"))
        self.obj = self.inv["objetos"]
        self.de_arquivo = {f["caminho"]: oid for oid, o in self.obj.items() for f in o.get("arquivos", [])}
        self.estados = uso.estados_efetivos(pasta)
        u = uso.ler(pasta) or {}
        self.uso_imports = {(i[0], i[1]): i[2:] for i in u.get("imports", [])}
        self.tem_uso = bool(u)
        self._fluxos: dict | None = None
        self._grafo = None
        self.por_nome: dict[str, list[str]] = {}
        for oid in self.obj:
            nome = oid.split(".", 1)[1] if "." in oid else oid
            for k in {nome, nome.rsplit(".", 1)[-1], nome.rsplit("/", 1)[-1]}:
                self.por_nome.setdefault(k, []).append(oid)

    def ids_no_texto(self, texto: str) -> list[str]:
        """Objetos citados num texto livre: ids completos (tipo.nome), catalogo:<id>, caminhos de arquivo e nomes
        únicos (trg_x, webhook_on_y). Na ordem em que aparecem."""
        achados: list[str] = []
        for m in re.finditer(r"(?:catalogo:)?([a-z_]+\.[A-Za-z0-9_./@\[\]-]+[A-Za-z0-9_])", texto or ""):
            cand = m.group(1)
            while cand and cand not in self.obj and "." in cand[cand.index(".") + 1:]:
                cand = cand.rsplit(".", 1)[0] if cand.count(".") > 1 else ""
            if cand in self.obj and cand not in achados:
                achados.append(cand)
        arquivos = [a for a, _, _ in localizar(texto or "", self.existe)]
        arquivos += [m.group(1) for m in re.finditer(r"([A-Za-z0-9_./@\[\]-]+\.(?:tsx|ts|jsx|js|sql))(?![A-Za-z0-9_])", texto or "")]
        for a in arquivos:
            oid = next((self.de_arquivo[c] for c in [a] + [p + a for p in PREFIXOS_CURTOS] if c in self.de_arquivo), None)
            if oid and oid not in achados:
                achados.append(oid)
        for m in re.finditer(r"[A-Za-z_][A-Za-z0-9_-]{5,}", texto or ""):
            ids = self.por_nome.get(m.group(0), [])
            if len(ids) == 1 and ids[0] not in achados:
                achados.append(ids[0])
        return achados

    def peca_id(self, passo: dict) -> str | None:
        """O rastreador escreve a peça em texto livre ("servidor.x (autorização)", "src/hooks/y.ts (z)", "resolução
        da conversa"). Vale o primeiro objeto do inventário citado na peça; se não houver, o primeiro da prova."""
        ids = self.ids_no_texto(passo.get("peca", ""))
        if not ids:
            ids = self.ids_no_texto(passo.get("prova", ""))
        return ids[0] if ids else None

    def existe(self, caminho: str) -> bool:
        return caminho in self.de_arquivo or (self.repo / caminho).is_file()

    # fluxos do rastreador
    def fluxos(self) -> dict[str, dict]:
        if self._fluxos is None:
            self._fluxos = {}
            for f in sorted((self.pasta / "fluxos").glob("*.json")) if (self.pasta / "fluxos").exists() else []:
                try:
                    r = json.loads(f.read_text(encoding="utf-8"))
                    self._fluxos[r["id"]] = r
                except Exception:
                    continue
        return self._fluxos

    def falhas_presas(self, r: dict) -> list[dict]:
        """Cada ponto de falha preso ao passo cuja peça e linhas estão mais perto dele."""
        rel = r["relatorio"]
        passos = sorted(rel.get("passos", []), key=lambda p: p["ordem"])
        loc_passo = {p["ordem"]: localizar(p.get("prova", ""), self.existe) for p in passos}
        id_passo = {p["ordem"]: self.peca_id(p) for p in passos}
        saida = []
        for i, f in enumerate(rel.get("pontos_de_falha", [])):
            locais = localizar(f.get("prova", ""), self.existe) + localizar(f.get("onde", ""), self.existe)
            objs = self.ids_no_texto(f.get("onde", "") + " ; " + f.get("prova", ""))

            def distancia(p):
                d = 10 ** 6
                for a, ini, fim in locais:
                    for b, pi, pf in loc_passo[p["ordem"]]:
                        if a == b:
                            d = min(d, 0 if (ini <= pf and pi <= fim) else min(abs(ini - pf), abs(pi - fim)))
                return d
            # 1) passo da mesma peça, o mais perto pelas linhas; 2) passo que cita o mesmo arquivo; 3) solta
            cands = [p for p in passos if id_passo[p["ordem"]] in objs]
            if not cands:
                arqs = {a for a, _, _ in locais}
                cands = [p for p in passos if arqs & {b for b, _, _ in loc_passo[p["ordem"]]}]
            melhor = min(cands, key=lambda p: (distancia(p), p["ordem"]))["ordem"] if cands else None
            saida.append({"indice": i, "passo": melhor, "objetos": objs, "locais": locais, **f})
        return saida

    def falhas_por_peca(self) -> dict[str, list[dict]]:
        saida: dict[str, list[dict]] = {}
        for fid, r in self.fluxos().items():
            passos = {p["ordem"]: p for p in r["relatorio"].get("passos", [])}
            for f in self.falhas_presas(r):
                alvos = set(f["objetos"][:3])
                if f["passo"] in passos:
                    pid = self.peca_id(passos[f["passo"]])
                    if pid:
                        alvos.add(pid)
                for oid in alvos:
                    saida.setdefault(oid, []).append({"fluxo": fid, "titulo": r.get("titulo", fid), "indice": f["indice"],
                                                      "passo": f["passo"], "o_que": f.get("o_que", ""), "efeito": f.get("efeito_no_lead", "")})
        return saida

    # grafo "quem aciona quem"
    def grafo(self):
        if self._grafo is None:
            saem: dict[str, dict[str, list[dict]]] = {}
            for e in self.inv["arestas"]:
                de, para, tipo = e["de"], e["para"], e["tipo"]
                if tipo in INVERTIDAS:
                    de, para = para, de
                lig = {"tipo": tipo, "rotulo": ROTULO.get(tipo, tipo), "prova": e.get("prova", "")}
                if tipo == "importa":
                    r = self.uso_imports.get((e["de"], e["para"]))
                    if r:
                        lig["uso"] = r[0]
                        if r[0] == "usa" and len(r) > 1 and r[1]:
                            lig["prova_uso"] = r[1]
                saem.setdefault(de, {}).setdefault(para, []).append(lig)
            chegam: dict[str, dict[str, list[dict]]] = {}
            for de, d in saem.items():
                for para, ls in d.items():
                    chegam.setdefault(para, {})[de] = ls
            self._grafo = (saem, chegam)
        return self._grafo

    @staticmethod
    def aciona(ligs: list[dict]) -> bool:
        """A ligação conta como acionamento? Import só conta quando a conferência de uso achou o uso (ou não rodou)."""
        return any(l["tipo"] != "importa" or l.get("uso") in (None, "usa", "incerto") for l in ligs)

    def no(self, oid: str, falhas: dict | None = None) -> dict:
        o = self.obj.get(oid, {})
        est, fonte = self.estados.get(oid, (None, None))
        saem, chegam = self.grafo()
        return {"id": oid, "nome": nome_curto(oid), "tipo": o.get("tipo", oid.split(".")[0]), "estado": est, "fonte": fonte,
                "falhas": len((falhas or {}).get(oid, [])), "entra": len(chegam.get(oid, {})), "sai": len(saem.get(oid, {})),
                "teste": oid.startswith("teste.")}


# --------------------------------------------------------------------------- fluxo em BPMN
def _quebrar(texto: str, largura: int = 26, linhas: int = 3) -> list[str]:
    palavras, saida, atual = (texto or "").split(), [], ""
    for p in palavras:
        if len(atual) + len(p) + (1 if atual else 0) <= largura:
            atual = f"{atual} {p}" if atual else p
        else:
            saida.append(atual)
            atual = p
            if len(saida) == linhas:
                break
    if len(saida) < linhas and atual:
        saida.append(atual)
    if len(saida) == linhas and " ".join(saida) != " ".join(palavras):
        ultima = saida[-1]
        while len(ultima) + 1 > largura and " " in ultima:  # corta na palavra, para caber as reticências
            ultima = ultima.rsplit(" ", 1)[0]
        saida[-1] = ultima[: largura - 1].rstrip(" ,.;:") + "…"
    return saida


def _primeira_frase(texto: str) -> str:
    m = re.match(r"(.+?[.!?])(\s|$)", texto or "")
    return (m.group(1) if m else texto or "").strip()


def modelo_fluxo(rd: Rodada, fluxo_id: str) -> dict:
    r = rd.fluxos().get(fluxo_id)
    if not r:
        return {"erro": "fluxo ainda não rastreado"}
    rel = r["relatorio"]
    passos = sorted(rel.get("passos", []), key=lambda p: p["ordem"])
    falhas = rd.falhas_presas(r)
    raias: list[dict] = []
    idx: dict[str, int] = {}
    pid = {p["ordem"]: rd.peca_id(p) or "texto:" + p.get("peca", "?") for p in passos}
    for p in passos:
        k = pid[p["ordem"]]
        if k not in idx:
            idx[k] = len(raias)
            raias.append(rd.no(k) if not k.startswith("texto:") else
                         {"id": k, "nome": k[6:], "tipo": "texto", "estado": None, "fonte": None, "falhas": 0, "entra": 0, "sai": 0, "teste": False})
    for ra in raias:
        ra["passos"] = [p["ordem"] for p in passos if pid[p["ordem"]] == ra["id"]]
    saem, _ = rd.grafo()
    tarefas = []
    for i, p in enumerate(passos):
        fs = [f for f in falhas if f["passo"] == p["ordem"]]
        aciona = []
        for alvo, ligs in sorted(saem.get(pid[p["ordem"]], {}).items()):
            if alvo.startswith("teste.") or not Rodada.aciona(ligs):
                continue
            aciona.append({**rd.no(alvo), "rotulo": ligs[0]["rotulo"], "prova": ligs[0].get("prova_uso") or ligs[0]["prova"]})
        papel = p.get("peca", "")
        papel = papel[len(pid[p["ordem"]]):].strip(" ():,") if papel.startswith(pid[p["ordem"]]) else papel
        tarefas.append({"id": f"passo_{p['ordem']}", "ordem": p["ordem"], "raia": idx[pid[p["ordem"]]], "coluna": i,
                        "peca": pid[p["ordem"]], "peca_texto": p.get("peca", ""), "papel": papel,
                        "titulo": _primeira_frase(p.get("o_que_acontece", "")), "rotulo": _quebrar(_primeira_frase(p.get("o_que_acontece", ""))),
                        "texto": p.get("o_que_acontece", ""), "prova": p.get("prova", ""),
                        "locais": localizar(p.get("prova", ""), rd.existe), "falhas": [f["indice"] for f in fs],
                        "aciona": aciona[:40], "aciona_total": len(aciona)})
    soltas = [f["indice"] for f in falhas if f["passo"] is None]
    return {"id": r["id"], "titulo": r.get("titulo", r["id"]), "pergunta": r.get("pergunta", ""), "resumo": rel.get("resumo", ""),
            "modelo": r.get("modelo"), "escrito_em": r.get("escrito_em"), "custo_usd": r.get("custo_usd"),
            "raias": raias, "tarefas": tarefas,
            "falhas": [{k: f[k] for k in ("indice", "passo", "onde", "o_que", "efeito_no_lead", "prova", "rotulo", "locais", "objetos")}
                       for f in falhas],
            "falhas_soltas": soltas, "divergencias": rel.get("divergencias_com_fichas", []), "duvidas": rel.get("duvidas", []),
            "provas_ruins": r.get("conferencia_mecanica", {}).get("provas_ruins", [])}


# medidas do desenho, iguais no painel e no arquivo .bpmn
COL, TAREFA_L, TAREFA_A, RAIA_A, CABECA, ESQ = 200, 160, 80, 140, 34, 60
NOTA_L, NOTA_A, NOTA_PASSO = 190, 250, 280  # notas das falhas no .bpmn, abaixo da piscina


def layout(m: dict) -> dict:
    """Posições de raias, tarefas e eventos (coordenadas do diagrama)."""
    n_col = len(m["tarefas"]) + 2
    largura = CABECA + ESQ + n_col * COL
    raias = [{"x": 0, "y": i * RAIA_A, "w": largura, "h": RAIA_A} for i in range(len(m["raias"]))]
    pos = {}
    for t in m["tarefas"]:
        x = CABECA + ESQ + (t["coluna"] + 1) * COL + (COL - TAREFA_L) // 2
        y = t["raia"] * RAIA_A + (RAIA_A - TAREFA_A) // 2
        pos[t["id"]] = {"x": x, "y": y, "w": TAREFA_L, "h": TAREFA_A}
    if m["tarefas"]:
        t0, tn = m["tarefas"][0], m["tarefas"][-1]
        pos["inicio"] = {"x": CABECA + ESQ + COL // 2 - 18, "y": t0["raia"] * RAIA_A + RAIA_A // 2 - 18, "w": 36, "h": 36}
        pos["fim"] = {"x": CABECA + ESQ + (len(m["tarefas"]) + 1) * COL + COL // 2 - 18, "y": tn["raia"] * RAIA_A + RAIA_A // 2 - 18, "w": 36, "h": 36}
    return {"largura": largura, "altura": len(m["raias"]) * RAIA_A, "raias": raias, "pos": pos}


def _centro(p: dict) -> tuple[float, float]:
    return p["x"] + p["w"] / 2, p["y"] + p["h"] / 2


def _caminho(a: dict, b: dict) -> list[tuple[float, float]]:
    """Linha em L entre duas caixas: sai pela direita, desce ou sobe no meio do espaço e entra pela esquerda."""
    ax, ay = a["x"] + a["w"], a["y"] + a["h"] / 2
    bx, by = b["x"], b["y"] + b["h"] / 2
    if abs(ay - by) < 1:
        return [(ax, ay), (bx, by)]
    mx = (ax + bx) / 2
    return [(ax, ay), (mx, ay), (mx, by), (bx, by)]


def _nota(texto: str, prova: str, limite: int = 360) -> str:
    """Texto da nota de uma falha no .bpmn, curto o bastante para caber na caixa; o texto inteiro fica no painel."""
    texto = texto if len(texto) <= limite else texto[: limite - 1].rsplit(" ", 1)[0] + "…"
    return f"{texto} Prova: {prova}"


def bpmn_xml(m: dict) -> str:
    """O fluxo como BPMN 2.0 com diagrama (abre no Camunda Modeler e no bpmn.io)."""
    L = layout(m)
    pos = L["pos"]
    proc, colab = f"Processo_{re.sub(r'[^A-Za-z0-9_]', '_', m['id'])}", "Colaboracao_1"
    q = quoteattr
    x = ['<?xml version="1.0" encoding="UTF-8"?>',
         '<bpmn:definitions xmlns:bpmn="http://www.omg.org/spec/BPMN/20100524/MODEL" '
         'xmlns:bpmndi="http://www.omg.org/spec/BPMN/20100524/DI" xmlns:dc="http://www.omg.org/spec/DD/20100524/DC" '
         'xmlns:di="http://www.omg.org/spec/DD/20100524/DI" id="Definicoes_1" targetNamespace="https://fluzzer.ai/uncle" '
         f'exporter="Uncle Fluzzer" exporterVersion="{VERSAO}">',
         f'  <bpmn:collaboration id="{colab}">',
         f'    <bpmn:participant id="Participante_1" name={q(m["titulo"])} processRef="{proc}" />',
         '  </bpmn:collaboration>',
         f'  <bpmn:process id="{proc}" name={q(m["titulo"])} isExecutable="false">',
         f'    <bpmn:documentation>{escape(m.get("resumo", ""))}</bpmn:documentation>',
         '    <bpmn:laneSet id="Raias_1">']
    for i, ra in enumerate(m["raias"]):
        refs = [f"passo_{o}" for o in ra["passos"]]
        if m["tarefas"] and m["tarefas"][0]["raia"] == i:
            refs.insert(0, "inicio")
        if m["tarefas"] and m["tarefas"][-1]["raia"] == i:
            refs.append("fim")
        x.append(f'      <bpmn:lane id="raia_{i}" name={q(ra["id"])}>')
        x += [f"        <bpmn:flowNodeRef>{r}</bpmn:flowNodeRef>" for r in refs]
        x.append("      </bpmn:lane>")
    x.append("    </bpmn:laneSet>")
    fluxos = []
    if m["tarefas"]:
        ids = ["inicio"] + [t["id"] for t in m["tarefas"]] + ["fim"]
        fluxos = [(f"seq_{i}", ids[i], ids[i + 1]) for i in range(len(ids) - 1)]
        x.append(f'    <bpmn:startEvent id="inicio" name="Início"><bpmn:outgoing>{fluxos[0][0]}</bpmn:outgoing></bpmn:startEvent>')
    for i, t in enumerate(m["tarefas"]):
        x.append(f'    <bpmn:task id="{t["id"]}" name={q(str(t["ordem"]) + ". " + t["titulo"])}>')
        x.append(f'      <bpmn:documentation>{escape(t["texto"] + " Prova: " + t["prova"])}</bpmn:documentation>')
        x.append(f"      <bpmn:incoming>{fluxos[i][0]}</bpmn:incoming><bpmn:outgoing>{fluxos[i + 1][0]}</bpmn:outgoing>")
        x.append("    </bpmn:task>")
    if m["tarefas"]:
        x.append(f'    <bpmn:endEvent id="fim" name="Fim"><bpmn:incoming>{fluxos[-1][0]}</bpmn:incoming></bpmn:endEvent>')
    x += [f'    <bpmn:sequenceFlow id="{i}" sourceRef="{a}" targetRef="{b}" />' for i, a, b in fluxos]
    presas = [f for f in m["falhas"] if f["passo"] is not None]
    for f in presas:
        k = f["indice"]
        x.append(f'    <bpmn:boundaryEvent id="falha_{k}" name={q("Falha " + str(k + 1))} attachedToRef="passo_{f["passo"]}" cancelActivity="false">')
        x.append(f'      <bpmn:errorEventDefinition id="erro_{k}" />')
        x.append("    </bpmn:boundaryEvent>")
        x.append(f'    <bpmn:textAnnotation id="nota_{k}"><bpmn:text>{escape(_nota("Falha " + str(k + 1) + ": " + f["o_que"] + " Efeito no lead: " + f["efeito_no_lead"], f["prova"]))}</bpmn:text></bpmn:textAnnotation>')
        x.append(f'    <bpmn:association id="assoc_{k}" sourceRef="falha_{k}" targetRef="nota_{k}" />')
    for f in m["falhas"]:
        if f["passo"] is None:
            k = f["indice"]
            x.append(f'    <bpmn:textAnnotation id="nota_{k}"><bpmn:text>{escape(_nota("Falha " + str(k + 1) + " (sem passo certo): " + f["o_que"] + " Efeito no lead: " + f["efeito_no_lead"], f["prova"]))}</bpmn:text></bpmn:textAnnotation>')
    x.append("  </bpmn:process>")
    x.append('  <bpmndi:BPMNDiagram id="Diagrama_1">')
    x.append(f'    <bpmndi:BPMNPlane id="Plano_1" bpmnElement="{colab}">')
    x.append(f'      <bpmndi:BPMNShape id="Participante_1_di" bpmnElement="Participante_1" isHorizontal="true">'
             f'<dc:Bounds x="0" y="0" width="{L["largura"]}" height="{L["altura"]}" /></bpmndi:BPMNShape>')
    for i, ra in enumerate(L["raias"]):
        x.append(f'      <bpmndi:BPMNShape id="raia_{i}_di" bpmnElement="raia_{i}" isHorizontal="true">'
                 f'<dc:Bounds x="{CABECA}" y="{ra["y"]}" width="{ra["w"] - CABECA}" height="{ra["h"]}" /></bpmndi:BPMNShape>')
    for k, p in pos.items():
        x.append(f'      <bpmndi:BPMNShape id="{k}_di" bpmnElement="{k}"><dc:Bounds x="{p["x"]}" y="{p["y"]}" width="{p["w"]}" height="{p["h"]}" /></bpmndi:BPMNShape>')
    ordem_no_passo: dict[int, int] = {}
    for f in presas:
        k, t = f["indice"], pos[f"passo_{f['passo']}"]
        j = ordem_no_passo.get(f["passo"], 0)
        ordem_no_passo[f["passo"]] = j + 1
        bx, by = t["x"] + 4 + (j % 4) * 38, t["y"] + t["h"] - 18
        x.append(f'      <bpmndi:BPMNShape id="falha_{k}_di" bpmnElement="falha_{k}"><dc:Bounds x="{bx}" y="{by}" width="36" height="36" /></bpmndi:BPMNShape>')
        # uma coluna de notas por passo, uma linha por falha do passo: nada se sobrepõe
        nx, ny = t["x"] - 15, L["altura"] + 40 + j * NOTA_PASSO
        x.append(f'      <bpmndi:BPMNShape id="nota_{k}_di" bpmnElement="nota_{k}"><dc:Bounds x="{nx}" y="{ny}" width="{NOTA_L}" height="{NOTA_A}" /></bpmndi:BPMNShape>')
        x.append(f'      <bpmndi:BPMNEdge id="assoc_{k}_di" bpmnElement="assoc_{k}"><di:waypoint x="{bx + 18}" y="{by + 36}" />'
                 f'<di:waypoint x="{nx + 20}" y="{ny}" /></bpmndi:BPMNEdge>')
    linhas_notas = max([0] + list(ordem_no_passo.values()))
    for j, f in enumerate(f for f in m["falhas"] if f["passo"] is None):
        x.append(f'      <bpmndi:BPMNShape id="nota_{f["indice"]}_di" bpmnElement="nota_{f["indice"]}"><dc:Bounds x="{CABECA + ESQ + j * COL}" '
                 f'y="{L["altura"] + 40 + linhas_notas * NOTA_PASSO}" width="{NOTA_L}" height="{NOTA_A}" /></bpmndi:BPMNShape>')
    for i, a, b in fluxos:
        pts = _caminho(pos[a], pos[b])
        x.append(f'      <bpmndi:BPMNEdge id="{i}_di" bpmnElement="{i}">' + "".join(f'<di:waypoint x="{px:g}" y="{py:g}" />' for px, py in pts) + "</bpmndi:BPMNEdge>")
    x += ["    </bpmndi:BPMNPlane>", "  </bpmndi:BPMNDiagram>", "</bpmn:definitions>", ""]
    return "\n".join(x)


# --------------------------------------------------------------------------- mapa mental
def _grupo(oid: str, tipo: str) -> str | None:
    """Subpasta para agrupar camadas grandes (componentes por pasta, compartilhado por pasta)."""
    n = oid.split(".", 1)[1]
    if tipo in ("componente", "componente_base") and n.startswith("components/"):
        partes = n.split("/")
        return partes[1] if len(partes) > 2 else "(raiz)"
    if tipo == "compartilhado":
        return n.split("/")[0] if "/" in n else "(raiz)"
    return None


def modelo_sistema(rd: Rodada, titulo: str) -> dict:
    falhas = rd.falhas_por_peca()
    por_tipo: dict[str, list[str]] = {}
    for oid, o in rd.obj.items():
        por_tipo.setdefault(o["tipo"], []).append(oid)
    camadas, usados = [], set()
    for cid, nome, tipos in CAMADAS:
        ids = sorted(i for t in tipos for i in por_tipo.get(t, []))
        usados |= set(tipos)
        if not ids:
            continue
        nos = [rd.no(i, falhas) for i in ids]
        grupos: dict[str, list[dict]] = {}
        for n in nos:
            g = _grupo(n["id"], n["tipo"])
            if g is not None:
                grupos.setdefault(g, []).append(n)
        filhos = ([{"id": f"grupo:{cid}:{g}", "nome": g, "grupo": True, "filhos": ns, "contagem": _contar(ns)}
                   for g, ns in sorted(grupos.items(), key=lambda kv: (-len(kv[1]), kv[0]))]
                  if len(grupos) > 1 and len(nos) > 30 else nos)
        camadas.append({"id": f"camada:{cid}", "nome": nome, "camada": True, "filhos": filhos, "contagem": _contar(nos)})
    resto = sorted(i for t, ids in por_tipo.items() if t not in usados and t not in FORA_DO_MAPA for i in ids)
    if resto:
        nos = [rd.no(i, falhas) for i in resto]
        camadas.append({"id": "camada:outros", "nome": "Outros", "camada": True, "filhos": nos, "contagem": _contar(nos)})
    fora = {t: len(por_tipo.get(t, [])) for t in FORA_DO_MAPA if por_tipo.get(t)}
    return {"id": "sistema", "nome": titulo, "raiz": True, "filhos": camadas, "fora_do_mapa": fora,
            "contagem": _contar([n for c in camadas for n in _folhas(c)]), "com_uso": rd.tem_uso}


def _folhas(n: dict) -> list[dict]:
    if "filhos" not in n:
        return [n]
    return [f for c in n["filhos"] for f in _folhas(c)]


def _contar(nos: list[dict]) -> dict:
    c = {"total": len(nos), "com_falha": sum(1 for n in nos if n.get("falhas"))}
    for n in nos:
        k = n.get("estado") or "sem_ficha"
        c[k] = c.get(k, 0) + 1
    return c


def vizinhanca(rd: Rodada, oid: str) -> dict:
    if oid not in rd.obj:
        return {"erro": "objeto não existe nesta rodada"}
    falhas = rd.falhas_por_peca()
    saem, chegam = rd.grafo()

    def lista(d: dict[str, list[dict]]) -> list[dict]:
        out = []
        for outro, ligs in sorted(d.items()):
            n = rd.no(outro, falhas)
            principal = next((l for l in ligs if l["tipo"] != "importa" or l.get("uso") == "usa"), ligs[0])
            n.update(rotulo=principal["rotulo"], tipo_ligacao=principal["tipo"], aciona=Rodada.aciona(ligs),
                     uso=principal.get("uso"), prova=principal.get("prova_uso") or principal["prova"],
                     provas=sorted({l.get("prova_uso") or l["prova"] for l in ligs})[:6])
            out.append(n)
        out.sort(key=lambda n: (not n["aciona"], n["teste"], -n["falhas"], n["nome"]))
        return out

    centro = rd.no(oid, falhas)
    ficha_estado = rd.estados.get(oid)
    return {"no": centro, "estado_fonte": ficha_estado[1] if ficha_estado else None,
            "entra": lista(chegam.get(oid, {})), "sai": lista(saem.get(oid, {})),
            "falhas": falhas.get(oid, []), "origens": origens(rd, oid)}


RE_EXTERNA = re.compile(r"(webhook|callback|inbound)", re.I)


def tipo_de_origem(rd: Rodada, oid: str, quem: list[str]) -> str | None:
    """Por que este objeto é uma origem (algo de fora do código o aciona), ou None."""
    o = rd.obj.get(oid, {})
    caminhos = [f["caminho"] for f in o.get("arquivos", [])]
    if o.get("tipo") == "frente_outro" and any(c.rsplit("/", 1)[-1] in uso.ENTRADAS_FRENTE for c in caminhos):
        return "entrada da frente (o navegador abre o app)"
    if o.get("tipo") == "rotina":
        return "rotina agendada (o relógio do banco)"
    if o.get("tipo") == "servidor" and (o.get("verify_jwt") is False or RE_EXTERNA.search(oid)):
        return "função chamada de fora (webhook ou retorno de outro sistema)"
    if not quem:
        return "nada no código nem no banco aciona isto"
    return None


def origens(rd: Rodada, oid: str, maximo: int = 4) -> list[dict]:
    """Caminhos mais curtos do objeto até as origens que o acionam, só por ligações que acionam de verdade e fora
    dos testes. Origem: a entrada da frente, uma rotina, uma função chamada de fora ou algo que nada aciona."""
    _, chegam = rd.grafo()

    def quem(x: str) -> list[str]:
        return sorted(d for d, ligs in chegam.get(x, {}).items() if not d.startswith("teste.") and Rodada.aciona(ligs))

    proprio = tipo_de_origem(rd, oid, quem(oid))
    if proprio:
        return [{"caminho": [oid], "origem": proprio}]
    pai: dict[str, str | None] = {oid: None}
    fila = deque([oid])
    achados: list[dict] = []
    while fila and len(pai) < 6000 and len(achados) < maximo:
        x = fila.popleft()
        if x != oid:
            t = tipo_de_origem(rd, x, quem(x))
            if t:
                caminho = [x]
                while pai[caminho[-1]] is not None:
                    caminho.append(pai[caminho[-1]])
                achados.append({"caminho": caminho, "origem": t})
                continue  # não sobe além de uma origem
        for d in quem(x):
            if d not in pai:
                pai[d] = x
                fila.append(d)
    return achados
