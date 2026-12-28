"""Inventário do código, sem IA: cada arquivo vira um objeto e cada
referência literal encontrada no código vira uma aresta com prova
(arquivo e linha). Nada aqui interpreta: só lista e liga."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

from ..config import Sistema

EXT_CODIGO = {".ts", ".tsx", ".js", ".jsx", ".sql"}

# Referências literais. Cada padrão captura um nome.
RE_TABELA = re.compile(r"""\.from\(\s*["'`]([A-Za-z0-9_]+)["'`]""")
RE_RPC = re.compile(r"""\.rpc\(\s*["'`]([A-Za-z0-9_]+)["'`]""")
# Aceita quebra de linha entre functions e .invoke e o tipo genérico do TypeScript: invoke<Resposta>("nome").
RE_INVOKE = re.compile(r"""functions\s*\.invoke\s*(?:<[^>()]*>)?\(\s*["'`]([A-Za-z0-9_-]+)["'`]""")
RE_URL_FUNCAO = re.compile(r"""functions/v1/([A-Za-z0-9_-]+)""")
RE_IMPORT = re.compile(r"""(?:import|export)\s[^;]*?from\s+["']([^"']+)["']|import\(\s*["']([^"']+)["']\s*\)""")
RE_STORAGE = re.compile(r"""storage\s*\.from\(\s*["'`]([A-Za-z0-9_-]+)["'`]""")


def _sha(texto: bytes) -> str:
    return hashlib.sha1(texto).hexdigest()[:12]


def _tipo_da_frente(rel: str) -> str:
    partes = rel.split("/")
    if ".test." in rel or "/test/" in rel or rel.endswith(".test.ts"):
        return "teste"
    if len(partes) > 2 and partes[1] == "pages":
        return "tela"
    if len(partes) > 3 and partes[1] == "components" and partes[2] == "ui":
        return "componente_base"
    if len(partes) > 2 and partes[1] == "components":
        return "componente"
    if len(partes) > 2 and partes[1] == "hooks":
        return "hook"
    if len(partes) > 2 and partes[1] == "contexts":
        return "contexto"
    if len(partes) > 2 and partes[1] == "integrations":
        return "integracao"
    if len(partes) > 2 and partes[1] in ("lib", "config", "types", "styles"):
        return partes[1]
    return "frente_outro"


def _ignorado(rel: str, sistema: Sistema) -> bool:
    return any(rel == p or rel.startswith(p.rstrip("/") + "/") for p in sistema.ignorar)


def _resolver_import(origem: str, alvo: str, existentes: set[str], frente: str, raiz: Path | None = None) -> str | None:
    """Resolve um import para um arquivo do repositório, ou None se for pacote externo."""
    if alvo.startswith("@/"):
        base = f"{frente}/{alvo[2:]}"
    elif alvo.startswith("."):
        base = str(Path(origem).parent / alvo)
        base = str(Path(base).as_posix())
        partes: list[str] = []
        for p in base.split("/"):
            if p == "..":
                if partes:
                    partes.pop()
            elif p not in (".", ""):
                partes.append(p)
        base = "/".join(partes)
    else:
        return None
    candidatos = [base] + [base + e for e in (".ts", ".tsx", ".js", ".jsx")] + [
        f"{base}/index{e}" for e in (".ts", ".tsx", ".js")
    ]
    for c in candidatos:
        if c in existentes:
            return c
    if raiz is not None and (raiz / base).exists():
        return None  # arquivo que não é código (imagem, json, cjs): não vira objeto
    return f"?{base}"  # import local que não achou arquivo: vira aviso


def inventariar(sistema: Sistema) -> dict:
    repo = sistema.repositorio
    arquivos = sorted(
        p for p in repo.rglob("*")
        if p.is_file() and p.suffix in EXT_CODIGO and ".git" not in p.parts and "node_modules" not in p.parts
    )
    rels = {p.relative_to(repo).as_posix() for p in arquivos}
    funcoes_dir = sistema.pasta_funcoes.rstrip("/")
    comp = f"{funcoes_dir}/{sistema.pasta_compartilhada}"
    frente = sistema.pasta_frente.rstrip("/")

    objetos: dict[str, dict] = {}
    arestas: list[dict] = []
    avisos: list[dict] = []

    # Funções do servidor: uma por pasta com index.ts.
    nomes_funcoes = sorted(
        d.name for d in (repo / funcoes_dir).iterdir()
        if d.is_dir() and d.name != sistema.pasta_compartilhada and (d / "index.ts").exists()
    ) if (repo / funcoes_dir).exists() else []
    pastas_sem_index = sorted(
        d.name for d in (repo / funcoes_dir).iterdir()
        if d.is_dir() and d.name != sistema.pasta_compartilhada and not (d / "index.ts").exists()
    ) if (repo / funcoes_dir).exists() else []
    for n in pastas_sem_index:
        avisos.append({"tipo": "pasta_de_funcao_sem_index", "alvo": f"{funcoes_dir}/{n}"})

    # verify_jwt por função (config.toml).
    jwt: dict[str, bool] = {}
    cfg = repo / sistema.config_funcoes
    if cfg.exists():
        atual = None
        for linha in cfg.read_text(encoding="utf-8").splitlines():
            m = re.match(r"\s*\[functions\.([A-Za-z0-9_-]+)\]", linha)
            if m:
                atual = m.group(1)
                continue
            m = re.match(r"\s*verify_jwt\s*=\s*(true|false)", linha)
            if m and atual:
                jwt[atual] = m.group(1) == "true"

    def objeto_de_arquivo(rel: str) -> str:
        nome_arq = rel.rsplit("/", 1)[-1]
        if (rel.startswith("e2e/") or "/test/" in rel or nome_arq.endswith(("_test.ts", ".test.ts", ".test.tsx", ".spec.ts"))):
            return "teste." + rel
        if rel.startswith(("drizzle/migrations/", "supabase/migrations/", "supabase/rollback/")) or rel.endswith(".sql"):
            return "migracao." + rel
        if rel.startswith(funcoes_dir + "/"):
            resto = rel[len(funcoes_dir) + 1:]
            pasta = resto.split("/")[0]
            if pasta == sistema.pasta_compartilhada:
                return "compartilhado." + resto[len(pasta) + 1:]
            return "servidor." + pasta
        if rel.startswith(frente + "/"):
            return f"{_tipo_da_frente(rel)}.{rel[len(frente) + 1:]}"
        if "/" not in rel:
            return "config_raiz." + rel
        return "arquivo." + rel

    for p in arquivos:
        rel = p.relative_to(repo).as_posix()
        if _ignorado(rel, sistema):
            continue
        oid = objeto_de_arquivo(rel)
        bruto = p.read_bytes()
        texto = bruto.decode("utf-8", errors="replace")
        linhas = texto.count("\n") + 1
        o = objetos.setdefault(oid, {
            "id": oid,
            "tipo": oid.split(".")[0],
            "nome": oid.split(".", 1)[1],
            "arquivos": [],
            "linhas": 0,
        })
        o["arquivos"].append({"caminho": rel, "linhas": linhas, "sha": _sha(bruto)})
        o["linhas"] += linhas
        if o["tipo"] == "servidor":
            o["verify_jwt"] = jwt.get(o["nome"])  # None = padrão da plataforma

        # Busca no texto inteiro, e não linha a linha: import e chamada quebrados em várias linhas
        # (import {\n a,\n b\n} from "x") ficavam de fora. A prova é a linha onde o nome do alvo aparece.
        inicios = [0]
        for m in re.finditer("\n", texto):
            inicios.append(m.end())

        def prova_em(pos: int) -> str:
            import bisect
            return f"{rel}:{bisect.bisect_right(inicios, pos)}"

        faixas_storage = []
        for m in RE_STORAGE.finditer(texto):
            faixas_storage.append((m.start(), m.end()))
            arestas.append({"de": oid, "para": f"bucket.{m.group(1)}", "tipo": "usa_bucket", "prova": prova_em(m.start(1))})
        for m in RE_TABELA.finditer(texto):
            if any(i <= m.start() < f for i, f in faixas_storage):
                continue
            arestas.append({"de": oid, "para": f"tabela.{m.group(1)}", "tipo": "acessa_tabela", "prova": prova_em(m.start(1))})
        for m in RE_RPC.finditer(texto):
            arestas.append({"de": oid, "para": f"funcao_banco.{m.group(1)}", "tipo": "chama_rpc", "prova": prova_em(m.start(1))})
        for m in RE_INVOKE.finditer(texto):
            arestas.append({"de": oid, "para": f"servidor.{m.group(1)}", "tipo": "chama_servidor", "prova": prova_em(m.start(1))})
        for m in RE_URL_FUNCAO.finditer(texto):
            arestas.append({"de": oid, "para": f"servidor.{m.group(1)}", "tipo": "chama_servidor_por_url", "prova": prova_em(m.start(1))})
        for m in RE_IMPORT.finditer(texto):
            alvo = m.group(1) or m.group(2)
            prova = prova_em(m.start(1) if m.group(1) else m.start(2))
            r = _resolver_import(rel, alvo, rels, frente, repo)
            if r is None:
                continue
            if r.startswith("?"):
                avisos.append({"tipo": "import_sem_arquivo", "de": oid, "alvo": r[1:], "prova": prova})
                continue
            destino = objeto_de_arquivo(r)
            if destino != oid:
                arestas.append({"de": oid, "para": destino, "tipo": "importa", "prova": prova})

    # Nome de função do servidor escrito como texto em outro arquivo (wrapper como chamarFunction("x"),
    # escolha num ?: entre "a-send-message" e "b-send-message", endereço montado como `${base}/x?...`).
    # É ligação mais fraca que invoke: entra como cita_nome_da_funcao e conta como chamador.
    if nomes_funcoes:
        ja = {(a["de"], a["para"]) for a in arestas if a["tipo"].startswith("chama_servidor")}
        rx_nome = re.compile(r"""["'`/](""" + "|".join(map(re.escape, sorted(nomes_funcoes, key=len, reverse=True))) + r""")(?=["'`?/])""")
        for p in arquivos:
            rel = p.relative_to(repo).as_posix()
            if _ignorado(rel, sistema) or not rel.endswith((".ts", ".tsx", ".js", ".jsx")):
                continue
            oid = objeto_de_arquivo(rel)
            if oid.startswith("teste."):  # teste que cita a função não é quem a chama em produção
                continue
            texto = p.read_text(encoding="utf-8", errors="replace")
            for m in rx_nome.finditer(texto):
                para = f"servidor.{m.group(1)}"
                if para == oid or (oid, para) in ja:
                    continue
                inicio = texto.rfind("\n", 0, m.start()) + 1
                if texto[inicio:m.start()].lstrip().startswith(("//", "*", "/*")):  # comentário
                    continue
                ja.add((oid, para))
                arestas.append({"de": oid, "para": para, "tipo": "cita_nome_da_funcao",
                                "prova": f"{rel}:{texto.count(chr(10), 0, m.start(1)) + 1}"})

    # Objetos que só aparecem como destino (tabelas, rpc, buckets) entram como referenciados.
    for a in arestas:
        if a["para"] not in objetos:
            tipo, nome = a["para"].split(".", 1)
            objetos[a["para"]] = {"id": a["para"], "tipo": tipo, "nome": nome, "arquivos": [], "linhas": 0,
                                  "origem": "referenciado_no_codigo"}

    # Achados mecânicos.
    for nome in sorted({a["para"] for a in arestas if a["tipo"].startswith("chama_servidor")}):
        if nome.split(".", 1)[1] not in nomes_funcoes:
            provas = sorted({a["prova"] for a in arestas if a["para"] == nome})[:5]
            avisos.append({"tipo": "chamada_para_funcao_inexistente", "alvo": nome, "provas": provas})
    chamadas = {a["para"] for a in arestas if a["tipo"].startswith("chama_servidor") or a["tipo"] == "cita_nome_da_funcao"}
    for n in nomes_funcoes:
        if f"servidor.{n}" not in chamadas:
            avisos.append({"tipo": "funcao_sem_chamador_no_codigo", "alvo": f"servidor.{n}",
                           "nota": "pode ser chamada por webhook externo ou rotina do banco; o catálogo do banco confirma"})
    importados = {a["para"] for a in arestas if a["tipo"] == "importa"}
    for oid, o in objetos.items():
        if o["tipo"] == "compartilhado" and oid not in importados:
            avisos.append({"tipo": "modulo_compartilhado_sem_import", "alvo": oid})

    return {
        "objetos": objetos,
        "arestas": arestas,
        "avisos": avisos,
        "funcoes_servidor": nomes_funcoes,
        "arquivos_lidos": len(arquivos),
    }
