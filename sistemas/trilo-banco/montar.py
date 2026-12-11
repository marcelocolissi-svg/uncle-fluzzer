#!/usr/bin/env python3
"""Monta a foto do banco do Trilo (catalogo.json, mapa_gatilhos.md e LEIA-ME.md) a partir das
respostas das consultas de exportar.sql, guardadas em dados/ como JSON.

Baseado no montador que o agente do Lovable escreveu em 11/12/2026 (rascunho "Foto completa do banco
no repositório", commit c92b06e): mesma varredura de segredos e mesma leitura de quem chama quem.
Diferença: as consultas foram rodadas na produção pelo conector do banco, e cada objeto foi conferido
pelo md5 do jsonb calculado no próprio banco (dados/md5_*.json) antes de entrar aqui.

Uso: python3 montar.py PASTA_DOS_DADOS PASTA_DE_SAIDA
"""
import collections, hashlib, json, os, re, sys

DADOS, SAIDA = sys.argv[1], sys.argv[2]
CATS = ["schemas", "extensoes", "tipos", "sequencias", "tabelas", "views", "funcoes", "gatilhos",
        "gatilhos_de_evento", "politicas_plataforma", "rls_plataforma", "publicacoes", "buckets"]


def ler(n):
    return json.load(open(os.path.join(DADOS, n), encoding="utf-8"))


# ---------- conferência ----------
sys.path.insert(0, os.path.dirname(os.path.abspath(DADOS)))
from jsonbtxt import md5 as md5_jsonb  # noqa: E402

D = {k: ler(f"{k}.json") for k in CATS}
MD5 = {**ler("md5_pequenas.json"), **ler("md5_grandes.json")}
P = ler("producao.json")
conf = {}
for k in CATS:
    ruins = [o["id"] for o in D[k] if md5_jsonb(o) != MD5[k].get(o["id"])]
    if ruins or len(D[k]) != len(MD5[k]):
        sys.exit(f"PARADO: {k} difere da produção em {ruins[:5]}. Nada foi gravado.")
    conf[k] = {"objetos": len(D[k]), "todos_conferem_com_a_producao": True}

# ---------- segredos (mesmos padrões do montador do Lovable) ----------
PADROES = [
    ("JWT literal", re.compile(r"eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}(?:\.[A-Za-z0-9_-]+)?")),
    ("Bearer literal", re.compile(r"(?<=Bearer )[A-Za-z0-9._\-]{16,}")),
    ("chave com prefixo conhecido", re.compile(r"\b(?:sk|pk|rk|whsec|xoxb|xoxp|re)[-_][A-Za-z0-9_\-]{16,}")),
    ("literal longo sem espaços", re.compile(r"(?<=')[A-Za-z0-9+/_=\-]{32,}(?=')")),
]
removidos = []


def limpar(o, onde):
    if isinstance(o, dict):
        return {k: limpar(v, onde) for k, v in o.items()}
    if isinstance(o, list):
        return [limpar(v, onde) for v in o]
    if isinstance(o, str):
        for tipo, rx in PADROES:
            o, n = rx.subn("[REMOVIDO]", o)
            if n:
                removidos.append({"onde": onde, "tipo": tipo, "ocorrencias": n})
    return o


for k in CATS:
    D[k] = [limpar(o, f"{k}: {o['id']}") for o in D[k]]

# ---------- contagens ----------
linhas = {}
for par in P["contagens"].split(", "):
    n, q = par.rsplit(" ", 1)
    linhas[n] = int(q)
for t in D["tabelas"]:
    t["linhas"] = linhas.get(t["nome"])
assert all(t["linhas"] is not None for t in D["tabelas"]) and len(linhas) == len(D["tabelas"])


# ---------- análise (como no montador do Lovable) ----------
def sem_comentarios(s):
    return re.sub(r"--[^\n]*", " ", re.sub(r"/\*.*?\*/", " ", s, flags=re.S))


F = D["funcoes"]
por_nome = collections.defaultdict(list)
for f in F:
    por_nome[f["nome"]].append(f["id"])
nomes = sorted(por_nome, key=len, reverse=True)
rx_fn = re.compile(r"(?<![\w.])(?:public\.)?(" + "|".join(map(re.escape, nomes)) + r")\s*\(")
tabelas = {t["nome"]: t["id"] for t in D["tabelas"]}
tabelas.update({v["nome"]: v["id"] for v in D["views"]})
ESQ = ("auth", "storage", "vault", "cron", "net", "realtime", "drizzle", "public")


def alvo(bruto):
    bruto = bruto.lower().strip('"')
    if "." in bruto:
        return bruto if bruto.split(".", 1)[0] in ESQ else None
    return tabelas.get(bruto)


def tabs(rx, corpo):
    return sorted({a for a in (alvo(m) for m in re.findall(rx, corpo, flags=re.I)) if a})


for f in F:
    d = f.get("definicao") or ""
    corpo = sem_comentarios(d.split("\n", 1)[1] if "\n" in d else d)
    f["chama"] = sorted({i for n in rx_fn.findall(corpo) if n != f["nome"] for i in por_nome[n]})
    f["chama_plataforma"] = sorted(set(m.lower() for m in re.findall(r"\b((?:net|cron|vault|auth|storage|realtime|extensions)\.\w+)\s*\(", corpo, flags=re.I)))
    f["insere_em"] = tabs(r"\binsert\s+into\s+((?:\w+\.)?\"?\w+\"?)", corpo)
    f["atualiza"] = tabs(r"\bupdate\s+(?:only\s+)?((?:\w+\.)?\w+)\s+(?:as\s+\w+\s+|\w+\s+)?set\b", corpo)
    f["apaga_de"] = tabs(r"\bdelete\s+from\s+(?:only\s+)?((?:\w+\.)?\w+)", corpo)
    f["escreve_em"] = sorted(set(f["insere_em"] + f["atualiza"] + f["apaga_de"]))
    f["le_de"] = tabs(r"\b(?:from|join)\s+((?:\w+\.)?\w+)", corpo)
    net = []
    if re.search(r"\bnet\.http_\w+\s*\(", corpo, flags=re.I):
        net.append({"via": "pg_net direto", "destino": "; ".join(sorted(set(re.findall(r"/functions/v1/[\w\-]*", corpo)))) or "URL montada em tempo de execução"})
    for ef in re.findall(r"chamar_function\s*\(\s*'([^']+)'", corpo):
        net.append({"via": "public.chamar_function", "edge_function": ef})
    f["pg_net"] = net
    f["usa_vault"] = bool(re.search(r"\bvault\.", corpo))
    f["chamado_por"] = {"funcoes": [], "gatilhos": [], "politicas": [], "views": [], "padroes_de_coluna": [], "rotinas": []}
por_id = {f["id"]: f for f in F}
for f in F:
    for a in f["chama"]:
        por_id[a]["chamado_por"]["funcoes"].append(f["id"])
diretos = {f["id"] for f in F if any(n["via"] == "pg_net direto" for n in f["pg_net"])}
alcanca, mudou = set(diretos), True
while mudou:
    mudou = False
    for f in F:
        if f["id"] not in alcanca and any(c in alcanca for c in f["chama"]):
            alcanca.add(f["id"]); mudou = True
for f in F:
    f["alcanca_pg_net"] = f["id"] in alcanca
for g in D["gatilhos"]:
    g["origem"] = "aplicacao" if g["funcao_id"] in por_id else "plataforma"
    m = re.search(r" WHEN \((.*)\) EXECUTE FUNCTION", g["definicao"], flags=re.S)
    g["quando"] = m.group(1) if m else None
    if g["funcao_id"] in por_id:
        por_id[g["funcao_id"]]["chamado_por"]["gatilhos"].append(g["id"])


def citar(texto, chave, rotulo):
    for n in set(rx_fn.findall(texto or "")):
        for i in por_nome[n]:
            if rotulo not in por_id[i]["chamado_por"][chave]:
                por_id[i]["chamado_por"][chave].append(rotulo)


for t in D["tabelas"]:
    for p in t["politicas"] or []:
        citar((p["using"] or "") + " " + (p["with_check"] or ""), "politicas", f'{t["id"]}: {p["nome"]}')
    for c in t["colunas"]:
        citar((c["padrao"] or "") + " " + (c["gerada"] or ""), "padroes_de_coluna", f'{t["id"]}.{c["nome"]}')
for p in D["politicas_plataforma"]:
    citar((p["using"] or "") + " " + (p["with_check"] or ""), "politicas", f'{p["tabela"]}: {p["nome"]}')
for v in D["views"]:
    citar(v["definicao"], "views", v["id"])
for r in P["rotinas_cron"]["rotinas"]:
    citar(r["chama"], "rotinas", r["jobname"])
por_tab = collections.defaultdict(list)
for g in D["gatilhos"]:
    por_tab[g["tabela"]].append(g["nome"])
for t in D["tabelas"]:
    t["gatilhos"] = sorted(por_tab.get(t["id"], []))

T, G = D["tabelas"], D["gatilhos"]
A = collections.OrderedDict([
    ("tabelas_sem_rls", [t["id"] for t in T if not t["rls"]]),
    ("tabelas_com_rls_e_sem_politica", [t["id"] for t in T if t["rls"] and not t["politicas"]]),
    ("gatilhos_desligados", [g["id"] for g in G if g["estado"] != "ligado"]),
    ("funcoes_security_definer_sem_search_path", [f["id"] for f in F if f["security_definer"] and not any(c.startswith("search_path=") for c in f["configuracao"] or [])]),
    ("funcoes_security_definer_executaveis_por_anon_ou_public", [f["id"] for f in F if f["security_definer"] and any(r in ("anon", "PUBLIC") for r in f["executam"] or [])]),
    ("funcoes_que_chamam_pg_net_direto", sorted(diretos)),
    ("gatilhos_que_alcancam_pg_net", [g["id"] for g in G if g["origem"] == "aplicacao" and por_id[g["funcao_id"]]["alcanca_pg_net"]]),
    ("funcoes_que_usam_o_vault", [f["id"] for f in F if f["usa_vault"]]),
])
N = collections.OrderedDict([
    ("tabelas", len(T)), ("tabelas_vazias", sum(1 for t in T if t["linhas"] == 0)), ("linhas_no_total", sum(t["linhas"] for t in T)),
    ("colunas", sum(len(t["colunas"]) for t in T)), ("views", len(D["views"])), ("funcoes", len(F)),
    ("funcoes_security_definer", sum(1 for f in F if f["security_definer"])), ("gatilhos", len(G)),
    ("gatilhos_da_aplicacao", sum(1 for g in G if g["origem"] == "aplicacao")),
    ("politicas_nas_tabelas_da_aplicacao", sum(len(t["politicas"] or []) for t in T)),
    ("tabelas_com_rls", sum(1 for t in T if t["rls"])), ("rotinas_pg_cron", len(P["rotinas_cron"]["rotinas"])),
    ("buckets", len(D["buckets"])),
])

cat = collections.OrderedDict()
cat["origem"] = {"fonte": "banco de PRODUÇÃO do Trilo; só SELECT nos catálogos; sem dado de linha; sem segredo", **P["prova_de_origem"],
                 "conferencia_com_producao": conf,
                 "como": "Cada consulta de exportar.sql rodou na produção devolvendo, junto dos dados, o md5 do jsonb de cada objeto; cada objeto desta foto foi conferido contra esse md5."}
cat["totais"] = N
cat["achados"] = A
cat["segredos_removidos"] = removidos
for k in ("schemas", "extensoes", "tipos", "sequencias", "tabelas", "views", "funcoes", "gatilhos", "gatilhos_de_evento"):
    cat[k] = D[k]
cat["storage"] = {"buckets": [{**b, "arquivos": P["objetos_por_bucket"].get(b["id"])} for b in D["buckets"]],
                  "politicas": D["politicas_plataforma"], "rls": D["rls_plataforma"]}
cat["realtime"] = {"publicacoes": D["publicacoes"]}
cat["rotinas_pg_cron"] = P["rotinas_cron"]

os.makedirs(SAIDA, exist_ok=True)
json.dump(cat, open(os.path.join(SAIDA, "catalogo.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)

M = ["# Mapa de gatilhos do Trilo", "", f"Foto do banco de produção lida em {P['prova_de_origem']['lido_em']}. Gerado por `montar.py`; não editar à mão.", ""]
for tab in sorted(por_tab):
    M += [f"## {tab}", "", "| Gatilho | Função | Quando | Estado | Grava em | Chama |", "|---|---|---|---|---|---|"]
    for g in sorted((x for x in G if x["tabela"] == tab), key=lambda x: x["nome"]):
        f = por_id.get(g["funcao_id"])
        quando = f'{g["momento"]} {" OU ".join(g["eventos"])}' + (f' se `{g["quando"]}`' if g["quando"] else "")
        M.append(f'| `{g["nome"]}` | `{g["funcao"]}` | {quando.replace("|", "/")} | {g["estado"]} | '
                 f'{", ".join(f["escreve_em"]) if f else "(plataforma)"} | {", ".join(i.split("(")[0] for i in f["chama"]) if f else ""} |')
    M.append("")
open(os.path.join(SAIDA, "mapa_gatilhos.md"), "w", encoding="utf-8").write("\n".join(M) + "\n")

L = ["# Foto do banco do Trilo", "",
     f"Lida na produção em {P['prova_de_origem']['lido_em']} (UTC), pelo conector do banco do Lovable, só com SELECT nos catálogos. "
     "Prova de origem: md5 do roteiro da organização "
     f"`{P['prova_de_origem']['md5_system_prompt']}`, {P['prova_de_origem']['contacts']} contatos e {P['prova_de_origem']['conversations']} conversas, iguais à leitura do Lovable das 03h05 (UTC).", "",
     "## Conferência", "",
     "Cada objeto foi conferido pelo md5 do jsonb calculado no próprio banco. Comparação com a leitura do agente do Lovable (rascunho de 10/12, commit c92b06e, 03h05 UTC), feita antes da parte 1 do pipeline novo:", "",
     "| Categoria | Lovable, 03h05 | Agora | |", "|---|---|---|---|"]
agora = {**{k: v for k, v in ler("totais_grandes.json").items()}}
for k in CATS:
    antes = P["leitura_do_lovable"]["md5_total_producao"][k]
    depois = agora.get(k, antes)
    L.append(f"| {k} | `{antes}` | `{depois}` | {'igual' if antes == depois else 'mudou'} |")
L += ["", "As que mudaram são as que a parte 1 do pipeline (migrações 0007 e 0008, no ar desde antes das 00h26 de 11/12) alterou: a coluna `auto_gatilho` em `pipeline_stages`, 5 funções novas e o gatilho `trg_avancar_negocio_pela_conversa`.", "",
      "## Totais", "", "| Item | Total |", "|---|---|"] + [f"| {k.replace('_', ' ')} | {v} |" for k, v in N.items()]
L += ["", "## Achados (só relato)", ""] + [f"- **{k.replace('_', ' ')}: {len(v)}**" + ("".join(f"\n  - `{x}`" for x in v) if v else "") for k, v in A.items()]
L += ["", "## Segredos removidos", ""] + ([f"- `{r['onde']}`: {r['tipo']} ({r['ocorrencias']}), trocado por `[REMOVIDO]`" for r in removidos] or ["Nenhum."])
L += ["", "## O que ficou de fora", "",
      "- Conteúdo de linhas (só contagens), `vault.secrets` e o comando de `cron.job` (das rotinas, só nome, horário e se está ativa; o destino vem da leitura do Lovable, que o deduziu das funções que as agendam).",
      "- Funções e tabelas internas de `auth`, `storage`, `realtime`, `vault`, `cron`, `net` e `extensions`; delas entram só os gatilhos, as políticas do storage, a RLS, os buckets e as publicações.", "",
      "## Como refazer", "", "Rodar as consultas de `exportar.sql` na produção (cada uma devolve também o md5 de cada objeto), guardar as respostas em `dados/` e rodar `python3 montar.py dados SAIDA`. O montador para sem gravar nada se algum objeto não conferir."]
open(os.path.join(SAIDA, "LEIA-ME.md"), "w", encoding="utf-8").write("\n".join(L) + "\n")
print(json.dumps(N, ensure_ascii=False))
print({k: len(v) for k, v in A.items()})
print("segredos removidos:", removidos)
