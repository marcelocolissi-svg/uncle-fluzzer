"""Conferência de uso, sem IA (0.2.5).

O auditor deixou como "desconhecido" fichas em que o contexto só mostrava o import da peça, sem a linha que a usa.
Esta conferência lê o código do clone: para cada import, acha os nomes que ele traz, procura no arquivo que importa a
linha que desenha, chama ou passa adiante esses nomes, e anda a partir das entradas do sistema (o main.tsx da frente
e cada função do servidor) só por ligações em que o uso apareceu. O resultado fica em uso.json, na pasta da rodada;
fichas e auditorias não mudam.

Só as fichas que a auditoria deixou "desconhecido" recebem estado novo:
- ligado: a entrada da frente alcança a peça por usos de verdade, ou uma função do servidor ligada a alcança;
  a prova é a linha do uso no arquivo que importa a peça;
- sem_uso: arquivo da frente ou compartilhado que ninguém usa (ninguém importa, importam sem usar, só os testes
  usam ou só peças que nenhuma entrada alcança usam), desde que todas as ligações até ele tenham sido lidas;
- desconhecido nos outros casos, com o motivo (dúvida que é do banco ou da rotina, função do servidor de estado
  desconhecido, arquivo que mudou desde o inventário).
Para o resto das fichas, a conferência só aponta em "para_olhar" onde o código discorda do estado da auditoria."""

from __future__ import annotations

import bisect
import hashlib
import json
import re
import time
from collections import deque
from pathlib import Path

from . import VERSAO
from .auditor import ler_auditoria, sha_ficha
from .cartografo import ESTADOS
from .inventario.codigo import EXT_CODIGO, RE_IMPORT, _resolver_import

TIPOS_ARQUIVO = {"tela", "componente", "componente_base", "hook", "contexto", "integracao", "lib", "config", "types",
                 "styles", "frente_outro", "compartilhado"}
ENTRADAS_FRENTE = ("main.tsx", "main.ts", "main.jsx", "main.js", "index.tsx", "index.ts")
ARESTAS_DE_CODIGO = {"acessa_tabela", "usa_bucket", "chama_servidor", "chama_servidor_por_url", "cita_nome_da_funcao",
                     "chama_rpc"}
ID = r"[A-Za-z_$][\w$]*"
ANTES_OK = {"return", "new", "await", "case", "in", "of", "yield", "void", "extends", "else", "throw", "default",
            "export", "do", "delete"}
DEPOIS_OK = {"as", "in", "of", "instanceof", "extends", "satisfies"}
FORCA = {"desenha": 3, "chama": 3, "usa": 3, "import_dinamico": 3, "passa": 1}
MAX_REEXPORT = 3


# ---------------------------------------------------------------- leitura do código
def classes(texto: str) -> bytearray:
    """Classe de cada caractere: 0 código, 1 texto entre aspas (ou regex), 2 comentário.

    Leitor simples, sem árvore: aspas simples e duplas terminam na quebra de linha (o apóstrofo de um texto do JSX
    estraga no máximo a própria linha), "/" logo depois de "<" é fechamento de tag e não regex, e o ${...} de um
    template volta a ser código."""
    n = len(texto)
    c = bytearray(n)
    i = 0
    pilha: list[int] = []  # profundidade de chaves dentro de cada ${ aberto
    em_template = False
    ultimo, palavra = "", ""
    while i < n:
        ch = texto[i]
        if em_template:
            c[i] = 1
            if ch == "\\":
                if i + 1 < n:
                    c[i + 1] = 1
                i += 2
                continue
            if ch == "`":
                em_template = False
                ultimo, palavra = "`", ""
            elif ch == "$" and i + 1 < n and texto[i + 1] == "{":
                c[i] = c[i + 1] = 0  # ${ e o } que fecha ficam visíveis, para `${a}${b}` não parecer duas palavras seguidas
                pilha.append(0)
                em_template = False
                ultimo, palavra = "{", ""
                i += 2
                continue
            i += 1
            continue
        nx = texto[i + 1] if i + 1 < n else ""
        if ch == "/" and nx == "/":
            j = texto.find("\n", i)
            j = n if j < 0 else j
            c[i:j] = b"\x02" * (j - i)
            i = j
            continue
        if ch == "/" and nx == "*":
            j = texto.find("*/", i + 2)
            j = n if j < 0 else j + 2
            for k in range(i, j):
                if texto[k] != "\n":
                    c[k] = 2
            i = j
            continue
        if ch in "\"'":
            j = i + 1
            while j < n and texto[j] != ch and texto[j] != "\n":
                j += 2 if texto[j] == "\\" else 1
            j = min(j, n - 1) if j < n and texto[j] == ch else min(j, n) - 1
            c[i:j + 1] = b"\x01" * (j + 1 - i)
            i = j + 1
            ultimo, palavra = ch, ""
            continue
        if ch == "`":
            c[i] = 1
            em_template = True
            i += 1
            continue
        if ch == "/" and ultimo != "<" and nx != ">" and (ultimo in "" or ultimo in "(,=:[!&|?{};+-*%<>~^" or palavra in ANTES_OK
                                           or palavra in ("typeof", "instanceof")):
            j, classe = i + 1, False
            while j < n and texto[j] != "\n":
                if texto[j] == "\\":
                    j += 2
                    continue
                if texto[j] == "[":
                    classe = True
                elif texto[j] == "]":
                    classe = False
                elif texto[j] == "/" and not classe:
                    break
                j += 1
            j = min(j, n - 1)
            c[i:j + 1] = b"\x01" * (j + 1 - i)
            i = j + 1
            ultimo, palavra = "/", ""
            continue
        if ch == "{" and pilha:
            pilha[-1] += 1
        elif ch == "}" and pilha:
            if pilha[-1] == 0:
                pilha.pop()
                em_template = True
                i += 1
                continue
            pilha[-1] -= 1
        if not ch.isspace():
            if ch.isalnum() or ch in "_$":
                j = i
                while j < n and (texto[j].isalnum() or texto[j] in "_$"):
                    j += 1
                palavra, ultimo = texto[i:j], texto[j - 1]
                i = j
                continue
            ultimo, palavra = ch, ""
        i += 1
    return c


class Arquivo:
    """Um arquivo do clone já lido: texto, só o código (aspas e comentários viram espaço) e as linhas."""

    def __init__(self, caminho: str, texto: str):
        self.caminho, self.texto = caminho, texto
        self.cls = classes(texto)
        self.codigo = "".join(ch if (k == 0 or ch == "\n") else " " for ch, k in zip(texto, self.cls))
        self.inicios = [0] + [m.end() for m in re.finditer("\n", texto)]
        self.tsx = caminho.endswith((".tsx", ".jsx"))
        self.declaracoes: list[dict] | None = None

    def linha(self, pos: int) -> int:
        return bisect.bisect_right(self.inicios, pos)

    def prova(self, pos: int) -> str:
        return f"{self.caminho}:{self.linha(pos)}"


# ---------------------------------------------------------------- imports e exports de um arquivo
def _clausula_import(cl: str) -> tuple[bool, list[tuple[str, str, bool]], str | None] | None:
    """Texto entre "import" e "from" -> (só tipo, [(nome importado, nome local, é tipo)], namespace)."""
    cl = " ".join(cl.split())
    so_tipo = False
    if re.match(r"type\s+[{*A-Za-z_$]", cl) and not re.match(r"type\s*,", cl):
        so_tipo, cl = True, cl[4:].strip()
    nomes: list[tuple[str, str, bool]] = []
    ns = None
    m = re.search(rf"\*\s*as\s+({ID})", cl)
    if m:
        ns, cl = m.group(1), cl[:m.start()] + cl[m.end():]
    m = re.search(r"\{([^}]*)\}", cl)
    if m:
        for item in m.group(1).split(","):
            item = item.strip()
            if not item:
                continue
            t = bool(re.match(r"type\s+[A-Za-z_$]", item))
            if t:
                item = item[4:].strip()
            mm = re.fullmatch(rf"({ID}|default)\s*(?:as\s+({ID}))?", item)
            if not mm:
                return None
            nomes.append((mm.group(1), mm.group(2) or mm.group(1), t))
        cl = cl[:m.start()] + cl[m.end():]
    padrao = cl.strip().strip(",").strip()
    if padrao:
        if not re.fullmatch(ID, padrao):
            return None
        nomes.append(("default", padrao, False))
    return so_tipo, nomes, ns


def _clausula_export(cl: str) -> tuple[bool, list[tuple[str, str, bool]] | None, str | None] | None:
    """Texto entre "export" e "from" -> (só tipo, [(nome importado, nome exportado, é tipo)] ou None se for *, namespace)."""
    cl = " ".join(cl.split())
    so_tipo = False
    if re.match(r"type\s*[{*]", cl):
        so_tipo, cl = True, cl[4:].strip()
    if cl == "*":
        return so_tipo, None, None
    m = re.fullmatch(rf"\*\s*as\s+({ID})", cl)
    if m:
        return so_tipo, [], m.group(1)
    m = re.fullmatch(r"\{([^}]*)\}", cl)
    if not m:
        return None
    nomes = []
    for item in m.group(1).split(","):
        item = item.strip()
        if not item:
            continue
        t = bool(re.match(r"type\s+[A-Za-z_$]", item))
        if t:
            item = item[4:].strip()
        mm = re.fullmatch(rf"({ID}|default)\s*(?:as\s+({ID}|default))?", item)
        if not mm:
            return None
        nomes.append((mm.group(1), mm.group(2) or mm.group(1), t))
    return so_tipo, nomes, None


RE_LAZY = re.compile(rf"(?:const|let|var)\s+({ID})\s*=\s*(?:React\s*\.\s*)?lazy\s*\(\s*(?:async\s*)?\(\s*\)\s*=>\s*(?:\{{\s*return\s*)?$")


def declaracoes(a: Arquivo, rels: set[str], frente: str, repo: Path) -> list[dict]:
    """Imports e reexportações do arquivo, cada um com o arquivo de destino, o trecho e o que traz."""
    if a.declaracoes is not None:
        return a.declaracoes
    saida = []
    for m in RE_IMPORT.finditer(a.texto):
        if a.cls[m.start()] != 0:
            continue
        alvo = m.group(1) or m.group(2)
        pos_alvo = m.start(1) if m.group(1) else m.start(2)
        destino = _resolver_import(a.caminho, alvo, rels, frente, repo)
        d = {"inicio": m.start(), "fim": m.end(), "destino": destino if destino and not destino.startswith("?") else None,
             "prova": a.prova(pos_alvo)}
        if m.group(2) is not None:  # import("x")
            antes = a.codigo[max(0, m.start() - 300):m.start()]
            if re.search(r"typeof\s*$", antes):
                d.update(tipo="so_tipo")
            else:
                ml = RE_LAZY.search(antes)
                if ml:
                    d.update(tipo="import", so_tipo=False, nomes=[("default", ml.group(1), False)], ns=None, lazy=True)
                else:
                    d.update(tipo="import_dinamico")
        else:
            trecho = a.codigo[m.start():pos_alvo]
            mf = re.search(r"\bfrom\s*$", trecho)
            cab = re.match(r"(import|export)\s", trecho)
            if not mf or not cab:
                d.update(tipo="incerto")
            elif cab.group(1) == "import":
                r = _clausula_import(trecho[cab.end():mf.start()])
                d.update(tipo="incerto") if r is None else d.update(tipo="import", so_tipo=r[0], nomes=r[1], ns=r[2])
            else:
                r = _clausula_export(trecho[cab.end():mf.start()])
                d.update(tipo="incerto") if r is None else d.update(tipo="reexporta", so_tipo=r[0], nomes=r[1], ns=r[2])
        saida.append(d)
    a.declaracoes = saida
    return saida


def exportados(a: Arquivo) -> tuple[set[str], set[str]]:
    """Nomes que o próprio arquivo exporta: (valores, tipos). As reexportações ficam em declaracoes()."""
    v, t = set(), set()
    cod = a.codigo
    for rx, alvo in ((rf"\bexport\s+(?:declare\s+)?(?:default\s+)?(?:async\s+)?function\s*\*?\s*({ID})", v),
                     (rf"\bexport\s+(?:declare\s+)?(?:const|let|var)\s+({ID})", v),
                     (rf"\bexport\s+(?:declare\s+)?(?:default\s+)?(?:abstract\s+)?class\s+({ID})", v),
                     (rf"\bexport\s+(?:declare\s+)?(?:const\s+)?enum\s+({ID})", v),
                     (rf"\bexport\s+(?:declare\s+)?(?:type|interface)\s+({ID})", t)):
        alvo.update(re.findall(rx, cod))
    if re.search(r"\bexport\s+default\b(?!\s+(?:interface|type)\b)", cod):
        v.add("default")
    for m in re.finditer(r"\bexport\s+(type\s+)?\{([^}]*)\}(?!\s*from\b)", cod):
        for item in m.group(2).split(","):
            item = item.strip()
            it = bool(re.match(r"type\s+[A-Za-z_$]", item))
            item = item[4:].strip() if it else item
            mm = re.fullmatch(rf"({ID})\s*(?:as\s+({ID}|default))?", item)
            if not mm:
                continue
            local, nome = mm.group(1), mm.group(2) or mm.group(1)
            e_tipo = bool(m.group(1)) or it or (
                re.search(rf"\b(?:type|interface)\s+{re.escape(local)}\b", cod)
                and not re.search(rf"\b(?:const|let|var|function|class|enum)\s+{re.escape(local)}\b", cod))
            (t if e_tipo else v).add(nome)
    return v, t


# ---------------------------------------------------------------- uso de um nome dentro de um arquivo
def _vizinho_antes(cod: str, pos: int) -> tuple[str, str]:
    j = pos - 1
    while j >= 0 and cod[j].isspace():
        j -= 1
    if j < 0:
        return "", ""
    if cod[j].isalnum() or cod[j] in "_$":
        k = j
        while k >= 0 and (cod[k].isalnum() or cod[k] in "_$"):
            k -= 1
        return cod[j], cod[k + 1:j + 1]
    return cod[j], ""


def _vizinho_depois(cod: str, pos: int) -> tuple[str, str]:
    j = pos
    n = len(cod)
    while j < n and cod[j].isspace():
        j += 1
    if j >= n:
        return "", ""
    if cod[j].isalnum() or cod[j] in "_$":
        k = j
        while k < n and (cod[k].isalnum() or cod[k] in "_$"):
            k += 1
        return cod[j], cod[j:k]
    return cod[j], ""


def _abre(cod: str, pos: int) -> tuple[str, int]:
    """Parêntese, chave ou colchete ainda aberto antes da posição (até 4000 caracteres atrás)."""
    fundo = {")": 0, "}": 0, "]": 0}
    par = {"(": ")", "{": "}", "[": "]"}
    j = pos - 1
    while j >= max(0, pos - 4000):
        ch = cod[j]
        if ch in fundo:
            fundo[ch] += 1
        elif ch in par:
            if fundo[par[ch]]:
                fundo[par[ch]] -= 1
            else:
                return ch, j
        j -= 1
    return "", -1


def _tem_ternario(cod: str, ini: int, fim: int) -> bool:
    trecho = cod[ini:fim]
    return bool(re.search(r"\?(?![.?:])", trecho))


def tipo_de_uso(a: Arquivo, ini: int, fim: int) -> str | None:
    """Como o nome que ocupa cod[ini:fim] é usado: desenha, chama, usa, passa ou None (tipo, chave, texto do JSX)."""
    cod = a.codigo
    pv, pw = _vizinho_antes(cod, ini)
    nx, nw = _vizinho_depois(cod, fim)
    if pv == "<":
        lt = cod.rfind("<", 0, ini)
        c2, w2 = _vizinho_antes(cod, lt)
        if a.tsx and (not (c2.isalnum() or c2 in "_$)]") or w2 in ANTES_OK):
            return "desenha"
        if lt > 0 and (cod[lt - 1].isalnum() or cod[lt - 1] in "_$)]"):
            return None  # genérico do TypeScript, colado no nome: useState<Nome>
        pv, pw = "<", ""  # comparação: a < Nome
    if nx == "(":
        return "chama"
    if nx == "<" and re.match(r"\s*<[^<>()]*>\s*\(", cod[fim:fim + 200]):
        return "chama"
    if pw in ("typeof", "as", "satisfies", "keyof", "implements"):
        return None
    if pv == ":":
        j = cod.rfind(":", 0, ini)
        c2, _ = _vizinho_antes(cod, j)
        if c2 == "?":
            return None  # parâmetro opcional: (a?: Tipo)
        abre, pos = _abre(cod, j)
        if abre in ("{", "["):
            return "passa"  # valor num objeto ({ icone: Nome }) ou ternário dentro de colchete
        inicio_linha = cod.rfind("\n", 0, j) + 1
        if _tem_ternario(cod, max(pos + 1, inicio_linha) if abre == "(" else inicio_linha, j):
            return "passa"
        return None  # anotação de tipo: const x: Nome
    if nx == ":" and pv in ("{", ","):
        return None  # chave de objeto
    if pw and pw not in ANTES_OK:
        return None  # palavra solta antes: texto do JSX
    if nw and nw not in DEPOIS_OK:
        return None
    if a.tsx and pv == ">" and not cod[:ini].rstrip().endswith("=>"):
        return None  # texto logo depois de uma tag
    if a.tsx and nx == "<" and cod[fim:].lstrip().startswith("</"):
        return None
    if nx == "." and not cod[fim:].lstrip().startswith("..."):
        return "usa"
    return "passa"


def melhor_uso(a: Arquivo, nomes: list[str], fora: list[tuple[int, int]], membro: str | None = None) -> dict | None:
    """Primeiro uso mais forte de algum dos nomes, fora dos trechos de import. Com membro, procura Nome.membro."""
    melhor = None
    cod = a.codigo
    for nome in nomes:
        alvo = rf"{re.escape(nome)}\s*\.\s*{re.escape(membro)}(?![\w$])" if membro else rf"{re.escape(nome)}(?![\w$])"
        for m in re.finditer(alvo, cod):
            ini = m.start()
            if ini > 0 and (cod[ini - 1].isalnum() or cod[ini - 1] in "_$"):
                continue
            if ini > 0 and cod[ini - 1] == "." and not cod[max(0, ini - 3):ini] == "...":
                continue
            if any(i <= ini < f for i, f in fora):
                continue
            t = "usa" if membro else tipo_de_uso(a, ini, ini + len(nome))
            if t and (melhor is None or FORCA[t] > FORCA[melhor["como"]]):
                melhor = {"como": t, "prova": a.prova(ini), "nome": nome}
                if FORCA[t] == 3:
                    return melhor
    return melhor


# ---------------------------------------------------------------- conferência da rodada
class Conferencia:
    def __init__(self, pasta: Path, repo: Path, frente: str = "src"):
        self.pasta, self.repo, self.frente = pasta, repo, frente.rstrip("/")
        self.inv = json.loads((pasta / "inventario.json").read_text(encoding="utf-8"))
        self.obj = self.inv["objetos"]
        self.de_arquivo: dict[str, str] = {}
        self.sha: dict[str, str] = {}
        for oid, o in self.obj.items():
            for f in o.get("arquivos", []):
                self.de_arquivo[f["caminho"]] = oid
                self.sha[f["caminho"]] = f.get("sha")
        self.rels = {p.relative_to(repo).as_posix() for p in repo.rglob("*")
                     if p.is_file() and p.suffix in EXT_CODIGO and ".git" not in p.parts and "node_modules" not in p.parts}
        self.cache: dict[str, Arquivo | None] = {}
        self.diferentes: list[str] = []
        self.importa = [e for e in self.inv["arestas"] if e["tipo"] == "importa"]
        self.chegam: dict[str, list[dict]] = {}
        for e in self.importa:
            self.chegam.setdefault(e["para"], []).append(e)
        self.memo: dict = {}

    # arquivos
    def arquivo(self, caminho: str) -> Arquivo | None:
        if caminho not in self.cache:
            p = self.repo / caminho
            try:
                bruto = p.read_bytes()
            except OSError:
                self.cache[caminho] = None
                return None
            # o mesmo arquivo com outro fim de linha (clone do Windows com CRLF, do Linux com LF) tem as mesmas linhas
            variantes = (bruto, bruto.replace(b"\r\n", b"\n"), bruto.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
            if self.sha.get(caminho) and all(hashlib.sha1(v).hexdigest()[:12] != self.sha[caminho] for v in variantes):
                self.diferentes.append(caminho)
                self.cache[caminho] = None
                return None
            self.cache[caminho] = Arquivo(caminho, bruto.decode("utf-8", errors="replace"))
        return self.cache[caminho]

    def arquivos_do(self, oid: str) -> list[str]:
        return [f["caminho"] for f in self.obj.get(oid, {}).get("arquivos", [])]

    def tipo_do_nome(self, caminho: str, nome: str, prof: int = 0) -> str:
        """'valor', 'tipo' ou 'valor' na dúvida, para um nome exportado pelo arquivo."""
        a = self.arquivo(caminho)
        if a is None or prof > MAX_REEXPORT:
            return "valor"
        v, t = exportados(a)
        if nome in v:
            return "valor"
        if nome in t:
            return "tipo"
        for d in declaracoes(a, self.rels, self.frente, self.repo):
            if d["tipo"] != "reexporta" or not d["destino"]:
                continue
            if d["nomes"] is None and nome != "default":
                r = self.tipo_do_nome(d["destino"], nome, prof + 1)
                if r == "tipo":
                    return "tipo"
            for imp, exp, e_tipo in d["nomes"] or []:
                if exp == nome:
                    return "tipo" if (e_tipo or d["so_tipo"]) else self.tipo_do_nome(d["destino"], imp, prof + 1)
        return "valor"

    def valores_exportados(self, caminho: str, prof: int = 0) -> set[str]:
        a = self.arquivo(caminho)
        if a is None or prof > MAX_REEXPORT:
            return set()
        v, _ = exportados(a)
        for d in declaracoes(a, self.rels, self.frente, self.repo):
            if d["tipo"] == "reexporta" and d["destino"] and not d["so_tipo"]:
                if d["nomes"] is None:
                    v |= self.valores_exportados(d["destino"], prof + 1) - {"default"}
                else:
                    v |= {exp for imp, exp, t in d["nomes"] if not t}
                    if d["ns"]:
                        v.add(d["ns"])
        return v

    def uso_da_ligacao(self, f_caminho: str, x_oid: str, nomes: frozenset | None = None, prof: int = 0) -> dict:
        """O arquivo f_caminho usa o objeto x_oid? Com nomes, só conta o uso desses nomes exportados por x.

        Devolve {"resultado": usa | so_tipo | sem_uso | incerto, "como", "prova", "via"}."""
        chave = (f_caminho, x_oid, nomes)
        if chave in self.memo:
            return self.memo[chave]
        self.memo[chave] = {"resultado": "incerto", "motivo": "ciclo de reexportação"}
        a = self.arquivo(f_caminho)
        if a is None:
            r = {"resultado": "incerto", "motivo": f"{f_caminho} mudou desde o inventário ou não abriu"}
            self.memo[chave] = r
            return r
        alvos = set(self.arquivos_do(x_oid))
        ds = [d for d in declaracoes(a, self.rels, self.frente, self.repo) if d["destino"] in alvos]
        fora = [(d["inicio"], d["fim"]) for d in declaracoes(a, self.rels, self.frente, self.repo)
                if d["tipo"] in ("import", "reexporta", "so_tipo", "incerto")]
        if not ds:
            r = {"resultado": "incerto", "motivo": f"não achei em {f_caminho} o import que o inventário viu"}
            self.memo[chave] = r
            return r
        achou_valor, incerto, provas_import = False, None, []
        melhor = None
        for d in ds:
            provas_import.append(d["prova"])
            if d["tipo"] == "incerto":
                incerto = f"não consegui ler o import em {d['prova']}"
                continue
            if d["tipo"] == "so_tipo":
                continue
            if d["tipo"] == "import_dinamico":
                if nomes is None:
                    achou_valor = True
                    melhor = {"como": "import_dinamico", "prova": d["prova"], "nome": "import()"}
                else:
                    incerto = f"import dinâmico em {d['prova']} pega o módulo inteiro"
                continue
            if d["tipo"] == "import":
                if d["so_tipo"]:
                    continue
                destino = d["destino"]
                locais = [loc for imp, loc, t in d["nomes"]
                          if not t and (nomes is None or imp in nomes)
                          and self.tipo_do_nome(destino, imp) == "valor"]
                if locais:
                    achou_valor = True
                    u = melhor_uso(a, locais, fora)
                    if u and (melhor is None or FORCA[u["como"]] > FORCA[melhor["como"]]):
                        melhor = u
                if d["ns"]:
                    achou_valor = True
                    if nomes is None:
                        u = melhor_uso(a, [d["ns"]], fora)
                    else:
                        u = None
                        for nm in sorted(nomes):
                            u = melhor_uso(a, [d["ns"]], fora, membro=nm)
                            if u:
                                break
                    if u and (melhor is None or FORCA[u["como"]] > FORCA[melhor["como"]]):
                        melhor = u
                continue
            if d["tipo"] == "reexporta":
                if d["so_tipo"]:
                    continue
                if prof >= MAX_REEXPORT:
                    incerto = f"reexportação encadeada demais em {d['prova']}"
                    continue
                if d["nomes"] is None:
                    passados = self.valores_exportados(d["destino"]) - {"default"}
                    if nomes is not None:
                        passados &= nomes
                else:
                    passados = {exp for imp, exp, t in d["nomes"]
                                if not t and (nomes is None or imp in nomes) and self.tipo_do_nome(d["destino"], imp) == "valor"}
                    if d["ns"] and nomes is None:
                        passados.add(d["ns"])
                if not passados:
                    continue
                achou_valor = True
                f_oid = self.de_arquivo.get(f_caminho)
                for e in self.chegam.get(f_oid, []):
                    g = e["prova"].rsplit(":", 1)[0]
                    rr = self.uso_da_ligacao(g, f_oid, frozenset(passados), prof + 1)
                    if rr["resultado"] == "usa":
                        u = {"como": "passa", "prova": rr["prova"], "nome": rr.get("nome"), "via": d["prova"]}
                        if melhor is None:
                            melhor = u
                        break
                    if rr["resultado"] == "incerto":
                        incerto = rr["motivo"]
        if melhor:
            r = {"resultado": "usa", **melhor}
        elif incerto:
            r = {"resultado": "incerto", "motivo": incerto, "provas_import": provas_import}
        elif not achou_valor:
            r = {"resultado": "so_tipo", "provas_import": provas_import}
        else:
            r = {"resultado": "sem_uso", "provas_import": provas_import}
        self.memo[chave] = r
        return r

    # grafo
    def ligacoes(self) -> dict[tuple[str, str], dict]:
        """Resultado de cada import do inventário, por (de, para). Várias linhas do mesmo par: vale a melhor."""
        saida: dict[tuple[str, str], dict] = {}
        ordem = {"usa": 3, "incerto": 2, "sem_uso": 1, "so_tipo": 0}
        for e in self.importa:
            caminho = e["prova"].rsplit(":", 1)[0]
            r = self.uso_da_ligacao(caminho, e["para"])
            k = (e["de"], e["para"])
            if k not in saida or ordem[r["resultado"]] > ordem[saida[k]["resultado"]]:
                saida[k] = r
        return saida

    def entradas_frente(self) -> list[str]:
        return [self.de_arquivo[f"{self.frente}/{n}"] for n in ENTRADAS_FRENTE if f"{self.frente}/{n}" in self.de_arquivo]


def _alcance(raizes: list[str], saem: dict[str, list[tuple[str, dict]]]) -> dict[str, tuple[str, dict] | None]:
    """BFS pelos usos confirmados. Devolve, para cada objeto alcançado, (quem o usa no caminho, a ligação)."""
    pai: dict[str, tuple[str, dict] | None] = {r: None for r in raizes}
    fila = deque(raizes)
    while fila:
        x = fila.popleft()
        for y, lig in saem.get(x, []):
            if y not in pai:
                pai[y] = (x, lig)
                fila.append(y)
    return pai


def _caminho(pai: dict, x: str) -> list[str]:
    c = [x]
    while pai.get(c[-1]):
        c.append(pai[c[-1]][0])
    return list(reversed(c))


def estados_finais(pasta: Path) -> dict[str, tuple[str, str]]:
    """Estado de cada ficha: o da auditoria em vigor (valor correto) ou, sem ela, o da ficha. (estado, fonte)."""
    saida = {}
    for f in (pasta / "fichas").glob("*.json") if (pasta / "fichas").exists() else []:
        try:
            x = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        if x.get("ficha") is None:
            continue
        valor, fonte = x["ficha"]["estado"]["valor"], "ficha"
        au = ler_auditoria(pasta, x["id"])
        if au and au.get("ficha_sha") == sha_ficha(x["ficha"]):
            v = au["auditoria"]["estado"].get("valor_correto")
            if v in ESTADOS:
                valor, fonte = v, "auditoria"
        saida[x["id"]] = (valor, fonte)
    return saida


def conferir(pasta: Path, repo: Path, frente: str = "src") -> dict:
    """Roda a conferência de uso na rodada e grava uso.json. Não usa IA nem muda fichas e auditorias."""
    t0 = time.time()
    c = Conferencia(pasta, repo, frente)
    inv, obj = c.inv, c.obj
    finais = estados_finais(pasta)
    lig = c.ligacoes()
    saem: dict[str, list[tuple[str, dict]]] = {}
    for (de, para), r in sorted(lig.items()):
        if r["resultado"] == "usa" and not de.startswith("teste."):
            saem.setdefault(de, []).append((para, r))
    raizes_frente = c.entradas_frente()
    pai_frente = _alcance(raizes_frente, saem)
    servidores = sorted(o for o in obj if obj[o]["tipo"] == "servidor")
    alcance_servidor: dict[str, dict[str, dict]] = {}  # objeto -> servidor -> pai
    for sv in servidores:
        pai = _alcance([sv], saem)
        for x in pai:
            if x != sv:
                alcance_servidor.setdefault(x, {})[sv] = pai

    # ligações de código que não são import (tabela, bucket, função, rpc), com a linha fora de comentário
    codigo_chega: dict[str, list[dict]] = {}
    for e in inv["arestas"]:
        if e["tipo"] not in ARESTAS_DE_CODIGO or ":" not in e.get("prova", ""):
            continue
        caminho, n = e["prova"].rsplit(":", 1)
        a = c.arquivo(caminho)
        nome = e["para"].split(".", 1)[1]
        ok = False
        if a is not None and n.isdigit() and 1 <= int(n) <= len(a.inicios):
            ini = a.inicios[int(n) - 1]
            fim = a.inicios[int(n)] if int(n) < len(a.inicios) else len(a.texto)
            ok = any(a.cls[ini + m.start()] != 2 for m in re.finditer(re.escape(nome), a.texto[ini:fim]))
        if ok:
            codigo_chega.setdefault(e["para"], []).append(e)

    # ancestrais (por qualquer import) de cada objeto, para saber se a cadeia toda foi lida
    def ancestrais_incertos(x: str) -> list[str]:
        vistos, fila, ruins = {x}, deque([x]), []
        while fila:
            y = fila.popleft()
            for e in c.chegam.get(y, []):
                r = lig.get((e["de"], y))
                if r and r["resultado"] == "incerto":
                    ruins.append(r.get("motivo", e["prova"]))
                if e["de"] not in vistos:
                    vistos.add(e["de"])
                    fila.append(e["de"])
        return ruins

    efetivo = {k: v[0] for k, v in finais.items()}
    decisoes: dict[str, dict] = {}
    alvos = sorted(k for k, (v, _) in finais.items() if v == "desconhecido")

    def decidir(x: str) -> dict:
        tipo = obj.get(x, {}).get("tipo", x.split(".")[0])
        if x in pai_frente and pai_frente[x]:
            de, r = pai_frente[x]
            return {"estado": "ligado", "regra": "alcancado_pela_frente", "prova": r["prova"],
                    "motivo": f"{_como(r)} em {r['prova']}{_via(r)}; a entrada da frente chega até aqui só por usos de verdade",
                    "caminho": _caminho(pai_frente, x)}
        ligados = {sv: p for sv, p in alcance_servidor.get(x, {}).items() if efetivo.get(sv) == "ligado"}
        if ligados:
            sv = sorted(ligados)[0]
            de, r = ligados[sv][x]
            return {"estado": "ligado", "regra": "alcancado_por_funcao_ligada", "prova": r["prova"],
                    "motivo": f"{_como(r)} em {r['prova']}{_via(r)}; roda quando a função {sv[9:]} roda, e ela está ligada",
                    "caminho": _caminho(ligados[sv], x)}
        # ligação de código (tabela, bucket, função do servidor, rpc) a partir de algo alcançado
        for e in sorted(codigo_chega.get(x, []), key=lambda e: e["prova"]):
            de = e["de"]
            if de in pai_frente:
                return {"estado": "ligado", "regra": "codigo_alcancado_pela_frente", "prova": e["prova"],
                        "motivo": f"{e['prova']} usa este objeto ({e['tipo']}), e a entrada da frente alcança esse arquivo",
                        "caminho": _caminho(pai_frente, de) + [x]}
            if efetivo.get(de) == "ligado" and obj.get(de, {}).get("tipo") == "servidor":
                return {"estado": "ligado", "regra": "codigo_de_funcao_ligada", "prova": e["prova"],
                        "motivo": f"{e['prova']} usa este objeto ({e['tipo']}), dentro da função {de[9:]}, que está ligada",
                        "caminho": [de, x]}
            for sv, p in alcance_servidor.get(de, {}).items():
                if efetivo.get(sv) == "ligado":
                    return {"estado": "ligado", "regra": "codigo_de_funcao_ligada", "prova": e["prova"],
                            "motivo": f"{e['prova']} usa este objeto ({e['tipo']}), num arquivo que roda quando a função {sv[9:]} roda, e ela está ligada",
                            "caminho": _caminho(p, de) + [x]}
        if tipo not in TIPOS_ARQUIVO:
            cods = codigo_chega.get(x, [])
            if not cods:
                motivo = "nenhuma linha de código usa este objeto; a dúvida é do banco ou de rotina, que a conferência de uso não lê"
            elif all(e["de"].startswith("teste.") for e in cods):
                motivo = "só os testes usam este objeto pelo código: " + ", ".join(sorted({e["prova"] for e in cods})[:4])
            else:
                quem = sorted({e["de"] for e in cods})
                motivo = ("quem usa este objeto no código não é alcançado pela entrada da frente nem roda numa função ligada: "
                          + ", ".join(q.split(".", 1)[1] for q in quem[:4]))
            return {"estado": "desconhecido", "regra": "fora_do_alcance", "motivo": motivo, "prova": ""}
        # arquivo da frente ou compartilhado sem caminho até uma entrada ligada
        if x in raizes_frente:
            return {"estado": "ligado", "regra": "entrada", "motivo": "é a entrada da frente", "prova": f"{c.arquivos_do(x)[0]}:1"}
        if not c.arquivos_do(x) or c.arquivo(c.arquivos_do(x)[0]) is None:
            return {"estado": "desconhecido", "regra": "arquivo_mudou", "prova": "",
                    "motivo": "o arquivo mudou desde o inventário ou não abriu; rode um inventário novo"}
        ruins = ancestrais_incertos(x)
        if ruins:
            return {"estado": "desconhecido", "regra": "cadeia_incerta", "prova": "",
                    "motivo": "parte da cadeia de imports até aqui não foi lida: " + "; ".join(sorted(set(ruins))[:3])}
        if alcance_servidor.get(x):
            sv = sorted(alcance_servidor[x])[0]
            de, r = alcance_servidor[x][sv][x]
            return {"estado": "desconhecido", "regra": "funcao_de_estado_desconhecido", "prova": r["prova"],
                    "motivo": f"{_como(r)} em {r['prova']}{_via(r)}; roda quando a função {sv[9:]} roda, "
                              f"e o estado dela é {efetivo.get(sv) or 'sem ficha'}",
                    "caminho": _caminho(alcance_servidor[x][sv], x)}
        chegam = c.chegam.get(x, [])
        if not chegam:
            return {"estado": "sem_uso", "regra": "ninguem_importa", "prova": f"{c.arquivos_do(x)[0]}:1",
                    "motivo": "nenhum arquivo importa este; não é entrada da frente nem função do servidor"}
        usos = {e["de"]: lig[(e["de"], x)] for e in chegam if lig.get((e["de"], x), {}).get("resultado") == "usa"}
        provas_import = sorted({e["prova"] for e in chegam})
        if not usos:
            return {"estado": "sem_uso", "regra": "importado_sem_uso", "prova": ", ".join(provas_import[:3]),
                    "motivo": "importado sem uso: " + ", ".join(provas_import[:3])
                              + ("; o arquivo importa e não desenha, não chama nem passa adiante o que trouxe" if len(provas_import) == 1
                                 else "; nenhum desses arquivos desenha, chama ou passa adiante o que trouxe")}
        if all(d.startswith("teste.") for d in usos):
            r = next(iter(usos.values()))
            return {"estado": "sem_uso", "regra": "so_testes", "prova": r["prova"],
                    "motivo": "só os testes usam: " + ", ".join(sorted(u["prova"] for u in usos.values())[:3])}
        quem = sorted(d for d in usos if not d.startswith("teste."))
        r = usos[quem[0]]
        return {"estado": "sem_uso", "regra": "usado_so_por_pecas_sem_uso", "prova": r["prova"],
                "motivo": f"{_como(r)} em {r['prova']}, mas quem usa não é alcançado pela entrada da frente nem por "
                          "função do servidor: " + ", ".join(q.split(".", 1)[1] for q in quem[:4])}

    # duas voltas: uma função do servidor resolvida como ligada pode ligar o que ela usa
    for _ in range(3):
        mudou = False
        for x in alvos:
            d = decidir(x)
            if decisoes.get(x) != d:
                decisoes[x] = d
                mudou = True
            if d["estado"] != "desconhecido" and efetivo.get(x) != d["estado"]:
                efetivo[x] = d["estado"]
                mudou = True
        if not mudou:
            break

    # o código discorda da auditoria (só arquivos, só olhar)
    para_olhar = []
    for x, (v, fonte) in sorted(finais.items()):
        if v == "desconhecido" or obj.get(x, {}).get("tipo") not in TIPOS_ARQUIVO:
            continue
        alcancado = x in pai_frente or x in alcance_servidor
        if v == "ligado" and not alcancado and not ancestrais_incertos(x) and c.arquivos_do(x) and c.arquivo(c.arquivos_do(x)[0]):
            usos = sorted({e["de"] for e in c.chegam.get(x, []) if lig.get((e["de"], x), {}).get("resultado") == "usa"})
            quem = sorted({e["de"] for e in c.chegam.get(x, [])})
            nomes = lambda l: ", ".join(q.split(".", 1)[1] for q in l[:3]) + (f" e mais {len(l) - 3}" if len(l) > 3 else "")  # noqa: E731
            if usos:
                motivo = f"usado só por {nomes(usos)}, e nenhuma entrada (a frente ou uma função do servidor) chega até lá"
            elif quem:
                motivo = f"importado por {nomes(quem)}, que só traz o tipo ou não usa o que trouxe"
            else:
                motivo = "nenhum arquivo importa"
            para_olhar.append({"id": x, "estado": v, "fonte": fonte, "codigo": "sem_uso", "motivo": motivo})
        elif v == "sem_uso" and alcancado:
            if x in pai_frente:
                de, r = pai_frente[x]
                onde = "a entrada da frente chega até aqui"
            else:
                sv = sorted(alcance_servidor[x])[0]
                de, r = alcance_servidor[x][sv][x]
                onde = f"roda quando a função {sv[9:]} roda"
            para_olhar.append({"id": x, "estado": v, "fonte": fonte, "codigo": "usado",
                               "motivo": f"{_como(r)} em {r['prova']}{_via(r)}; {onde}"})

    cont = {e: sum(1 for d in decisoes.values() if d["estado"] == e) for e in ("ligado", "sem_uso", "desconhecido")}
    regras: dict[str, int] = {}
    for d in decisoes.values():
        regras[d["regra"]] = regras.get(d["regra"], 0) + 1
    res_lig = {k: sum(1 for r in lig.values() if r["resultado"] == k) for k in ("usa", "so_tipo", "sem_uso", "incerto")}
    saida = {"versao": VERSAO, "gerado_em": time.strftime("%Y-%m-%dT%H:%M:%S"), "commit": inv.get("commit"),
             "segundos": round(time.time() - t0, 2), "arquivos_diferentes": sorted(set(c.diferentes)),
             "entradas_frente": raizes_frente, "funcoes_do_servidor": len(servidores),
             "ligacoes": {"imports": len(lig), **res_lig},
             "alcancados_pela_frente": len(pai_frente),
             "resumo": {"desconhecidas": len(alvos), **cont, "por_regra": regras, "para_olhar": len(para_olhar)},
             "fichas": decisoes, "para_olhar": para_olhar,
             # resultado de cada import (de, para, resultado, linha do uso): as visões da 0.3 desenham só o que é usado
             "imports": [[de, para, r["resultado"], r.get("prova", "") if r["resultado"] == "usa" else ""]
                         for (de, para), r in sorted(lig.items())]}
    tmp = pasta / "uso.json.tmp"
    tmp.write_text(json.dumps(saida, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(pasta / "uso.json")
    return saida


def estados_efetivos(pasta: Path) -> dict[str, tuple[str, str]]:
    """O estado que vale para cada ficha: o da conferência de uso quando a auditoria deixou "desconhecido" e a
    conferência decidiu, senão o da auditoria em vigor, senão o da ficha. (estado, fonte)."""
    finais = estados_finais(pasta)
    por_uso = (ler(pasta) or {}).get("fichas", {})
    saida = {}
    for oid, (v, fonte) in finais.items():
        d = por_uso.get(oid)
        if v == "desconhecido" and d and d["estado"] != "desconhecido":
            v, fonte = d["estado"], "uso"
        saida[oid] = (v, fonte)
    return saida


def _como(r: dict) -> str:
    return {"desenha": "desenhado", "chama": "chamado", "usa": "usado", "passa": "passado adiante",
            "import_dinamico": "carregado por import()"}.get(r.get("como"), "usado")


def _via(r: dict) -> str:
    return f" (por meio da reexportação em {r['via']})" if r.get("via") else ""


def ler(pasta: Path | None) -> dict | None:
    if not pasta:
        return None
    try:
        return json.loads((pasta / "uso.json").read_text(encoding="utf-8"))
    except Exception:
        return None
