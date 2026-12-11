"""Servidor local do painel (só em 127.0.0.1), com a biblioteca padrão do Python.

Uma tarefa por vez: atualizar o clone, inventariar ou rodar o cartógrafo. O painel pergunta o estado
a cada segundo. Nada aqui escreve no sistema mapeado: o clone é só lido, e o "atualizar" é um pull."""

from __future__ import annotations

import json
import mimetypes
import os
import subprocess
import threading
import time
import traceback
from collections import deque
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import VERSAO, anthropic_api, cobertura, config, heranca, inventario, precos
from .cartografo import Cartografo, alvos_com_ia, chave_objeto, estimar, precisa_ia


def repo_da_rodada(inv: dict, s) -> Path:
    """O clone que a rodada leu. As provas apontam para ele; se ele andou depois, o painel avisa."""
    r = Path(inv.get("repositorio") or s.repositorio)
    return r if r.exists() else s.repositorio

PAINEL = Path(__file__).resolve().parent / "painel"
SEM_JANELA = 0x08000000 if os.name == "nt" else 0


class Estado:
    def __init__(self, sistema: str):
        self.sistema = sistema
        self.trava = threading.Lock()
        self.tarefa: dict | None = None
        self.eventos: deque = deque(maxlen=300)
        self.cartografo: Cartografo | None = None
        self.desligar = None
        self._ler_eventos()

    # ---------- eventos ----------
    def _arq_eventos(self) -> Path:
        s = config.carregar(self.sistema)
        return s.saida / s.nome / "eventos.jsonl"

    def _ler_eventos(self) -> None:
        try:
            for l in self._arq_eventos().read_text(encoding="utf-8").splitlines()[-300:]:
                self.eventos.append(json.loads(l))
        except Exception:
            pass

    def evento(self, tipo: str, texto: str) -> None:
        e = {"t": time.time(), "tipo": tipo, "texto": texto}
        self.eventos.append(e)
        try:
            a = self._arq_eventos()
            a.parent.mkdir(parents=True, exist_ok=True)
            with a.open("a", encoding="utf-8") as f:
                f.write(json.dumps(e, ensure_ascii=False) + "\n")
        except Exception:
            pass

    # ---------- rodadas ----------
    def rodadas(self) -> list[Path]:
        s = config.carregar(self.sistema)
        base = s.saida / s.nome
        return sorted((p for p in base.glob("*") if (p / "inventario.json").exists()), reverse=True) if base.exists() else []

    def rodada(self, nome: str | None = None) -> Path | None:
        rs = self.rodadas()
        if nome:
            return next((r for r in rs if r.name == nome), None)
        return rs[0] if rs else None

    # ---------- tarefas ----------
    def ocupado(self) -> bool:
        return self.tarefa is not None

    def iniciar(self, nome: str, alvo, *args) -> bool:
        with self.trava:
            if self.tarefa:
                return False
            self.tarefa = {"nome": nome, "inicio": time.time(), "detalhe": "", "atual": None}

        def correr():
            try:
                alvo(*args)
            except Exception as e:
                self.evento("falha", f"{nome}: {e}")
                traceback.print_exc()
            finally:
                self.tarefa = None
        threading.Thread(target=correr, daemon=True).start()
        return True

    def _git(self, *args, cwd: Path | None = None) -> subprocess.CompletedProcess:
        # sem janela e sem pergunta no terminal: o login no GitHub acontece no instalador, que roda numa janela
        amb = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
        return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, creationflags=SEM_JANELA, timeout=600, env=amb)

    def t_atualizar_e_inventariar(self) -> None:
        s = config.carregar(self.sistema)
        try:
            if (s.repositorio / ".git").exists():
                self.tarefa["detalhe"] = "atualizando o clone"
                r = self._git("pull", "--ff-only", cwd=s.repositorio)
                self.evento("outro" if r.returncode == 0 else "aviso",
                            "clone atualizado" if r.returncode == 0 else f"não consegui atualizar o clone: {(r.stderr or r.stdout).strip()[:200]}")
            elif not s.repositorio.exists() and s.remoto:
                self.tarefa["detalhe"] = "baixando o repositório pela primeira vez"
                s.repositorio.parent.mkdir(parents=True, exist_ok=True)
                r = self._git("clone", s.remoto, str(s.repositorio))
                if r.returncode != 0:
                    self.evento("falha", f"não consegui clonar {s.remoto}: {(r.stderr or r.stdout).strip()[:300]}")
                    return
                self.evento("feita", f"repositório clonado em {s.repositorio}")
        except FileNotFoundError:
            self.evento("aviso", "o Git não está instalado nesta máquina; o inventário usa o clone como está")
        if not s.repositorio.exists():
            self.evento("falha", f"repositório não encontrado: {s.repositorio}")
            return
        self.tarefa["detalhe"] = "inventário mecânico"
        dados = inventario.montar(s)
        pasta = inventario.gravar(dados, s)
        self.evento("feita", f"inventário {pasta.name}: {sum(dados['contagem'].values())} objetos, "
                             f"{len(dados['arestas'])} ligações, {len(dados['avisos'])} avisos, commit {(dados['commit'] or '?')[:8]}")
        antiga = heranca.rodada_com_fichas_anterior(pasta)
        if antiga:
            self.tarefa["detalhe"] = "herdando as fichas que não mudaram"
            h = heranca.herdar(pasta, antiga, repo_da_rodada(dados, s), f"{s.titulo}. {s.descricao}", s.tipos_com_ia)
            self.evento("feita", f"{h['herdadas']} fichas herdadas da rodada {antiga.name} (contexto idêntico); "
                                 f"{len(h['mudaram'])} mudaram e precisam do cartógrafo")

    def t_cartografo(self, pasta: Path, ids: list[str], modelo: str, modo: str, teto: float) -> None:
        s = config.carregar(self.sistema)
        inv = json.loads((pasta / "inventario.json").read_text(encoding="utf-8"))
        c = Cartografo(pasta, repo_da_rodada(inv, s), f"{s.titulo}. {s.descricao}", anthropic_api.Cliente(), self.evento)
        self.cartografo = c
        c.iniciar(ids, modelo, modo, teto)
        nome = precos.MODELOS[modelo]["nome"]
        if modo == "lote":
            self.tarefa["detalhe"] = "enviando o lote"
            lote_id = c.enviar_lote(ids, modelo)
            self.evento("outro", f"lote {lote_id} enviado: {len(ids)} objetos, {nome}, metade do preço; a Anthropic devolve em até 24 horas, quase sempre em menos de uma")
            self.tarefa["detalhe"] = "esperando o lote"
            c.acompanhar_lote()
        else:
            self.evento("outro", f"cartógrafo direto: {len(ids)} objetos, {nome}, teto de US$ {teto:.2f}")
            c.rodar_direto(ids, modelo, teto, ao_objeto=lambda oid: self.tarefa and self.tarefa.update(atual=oid))
        e = c.estado
        self.evento("feita" if e.get("situacao") == "concluido" else "aviso",
                    f"cartógrafo {e.get('situacao')}: {e.get('feitos', 0)} fichas, {e.get('falhas', 0)} falhas, "
                    f"{e.get('com_prova_ruim', 0)} com prova a conferir, US$ {e.get('custo_usd', 0):.2f}")
        self.cartografo = None

    def retomar_lote(self) -> None:
        pasta = self.rodada()
        if not pasta or not (pasta / "cartografo.json").exists():
            return
        try:
            e = json.loads((pasta / "cartografo.json").read_text(encoding="utf-8"))
        except Exception:
            return
        if e.get("modo") == "lote" and e.get("situacao") == "rodando" and e.get("lote_id"):
            s = config.carregar(self.sistema)

            def retomar():
                inv = json.loads((pasta / "inventario.json").read_text(encoding="utf-8"))
                c = Cartografo(pasta, repo_da_rodada(inv, s), f"{s.titulo}. {s.descricao}", anthropic_api.Cliente(), self.evento)
                self.cartografo = c
                self.tarefa["detalhe"] = "esperando o lote"
                c.acompanhar_lote()
                self.evento("feita", f"lote recolhido: {c.estado.get('feitos', 0)} fichas, US$ {c.estado.get('custo_usd', 0):.2f}")
                self.cartografo = None
            if self.iniciar("cartógrafo (lote retomado)", retomar):
                self.evento("outro", f"retomando o acompanhamento do lote {e['lote_id']}")

    # ---------- leitura para o painel ----------
    def resumo(self, nome_rodada: str | None = None) -> dict:
        s = config.carregar(self.sistema)
        pasta = self.rodada(nome_rodada)
        commit = None
        if (s.repositorio / ".git").exists():
            try:
                commit = self._git("rev-parse", "HEAD", cwd=s.repositorio).stdout.strip() or None
            except Exception:
                pass
        r = {"versao": VERSAO, "agora": time.time(), "sistema": s.nome, "titulo": s.titulo, "sistemas": config.sistemas(),
             "repositorio": str(s.repositorio), "repositorio_existe": s.repositorio.exists(), "commit_clone": commit,
             "chave_api": bool(anthropic_api.chave()), "tarefa": self.tarefa,
             "rodadas": [p.name for p in self.rodadas()][:30], "eventos": list(self.eventos)[-80:],
             "modelos": {m: p["nome"] for m, p in precos.MODELOS.items()}, "modelo_padrao": precos.PADRAO}
        if pasta:
            inv = json.loads((pasta / "inventario.json").read_text(encoding="utf-8"))
            r["rodada"] = {"nome": pasta.name, "commit": inv.get("commit"), "repositorio": inv.get("repositorio"),
                           "clone_andou": bool(commit and inv.get("commit") and commit != inv.get("commit")
                                               and inv.get("repositorio") == str(s.repositorio)), "gerado_em": inv.get("gerado_em"),
                           "banco": inv.get("banco", {}).get("estado"), "contagem": inv.get("contagem"),
                           "arestas": len(inv.get("arestas", [])), "contagem_avisos": inv.get("contagem_avisos"),
                           "avisos": [a for a in inv.get("avisos", []) if a["tipo"] != "funcao_sem_chamador_no_codigo"][:60],
                           "sem_chamador": [a["alvo"] for a in inv.get("avisos", []) if a["tipo"] == "funcao_sem_chamador_no_codigo"],
                           "cobertura": cobertura.medir(pasta, s.tipos_com_ia)}
            r["rodada"]["cobertura"]["faltam"] = r["rodada"]["cobertura"]["faltam"][:50]
            try:
                c = json.loads((pasta / "cartografo.json").read_text(encoding="utf-8"))
                c.pop("ids", None); c.pop("mapa_ids", None)
                r["rodada"]["cartografo"] = c
            except Exception:
                r["rodada"]["cartografo"] = None
        return r

    def objetos(self, nome_rodada: str | None) -> list[dict]:
        pasta = self.rodada(nome_rodada)
        if not pasta:
            return []
        s = config.carregar(self.sistema)
        inv = json.loads((pasta / "inventario.json").read_text(encoding="utf-8"))
        n_in, n_out = {}, {}
        for a in inv["arestas"]:
            n_out[a["de"]] = n_out.get(a["de"], 0) + 1
            n_in[a["para"]] = n_in.get(a["para"], 0) + 1
        fichas = {}
        for f in (pasta / "fichas").glob("*.json") if (pasta / "fichas").exists() else []:
            try:
                x = json.loads(f.read_text(encoding="utf-8"))
                fichas[x["id"]] = (x["ficha"]["estado"]["valor"], x["conferencia_mecanica"]["ok"])
            except Exception:
                pass
        saida = []
        for oid, o in inv["objetos"].items():
            fx = fichas.get(oid)
            saida.append({"id": oid, "tipo": o["tipo"], "linhas": o.get("linhas", 0), "entra": n_in.get(oid, 0), "sai": n_out.get(oid, 0),
                          "classe": ("esperando_banco" if o.get("origem") == "referenciado_no_codigo"
                                     else "mecanica" if not precisa_ia(o, s.tipos_com_ia) else "ficha" if fx else "sem_ficha"),
                          "estado": fx[0] if fx else None, "prova_ok": fx[1] if fx else None})
        return saida

    def objeto(self, nome_rodada: str | None, oid: str) -> dict:
        pasta = self.rodada(nome_rodada)
        inv = json.loads((pasta / "inventario.json").read_text(encoding="utf-8"))
        o = inv["objetos"].get(oid)
        if not o:
            return {"erro": "objeto não existe nesta rodada"}
        ficha = None
        f = pasta / "fichas" / f"{chave_objeto(oid)}.json"
        if f.exists():
            ficha = json.loads(f.read_text(encoding="utf-8"))
        return {"objeto": o, "sai": [a for a in inv["arestas"] if a["de"] == oid][:300],
                "entra": [a for a in inv["arestas"] if a["para"] == oid][:300],
                "avisos": [a for a in inv["avisos"] if a.get("alvo") == oid or a.get("de") == oid], "ficha": ficha}

    def estimativa(self, nome_rodada: str | None, amostra: int | None) -> dict:
        pasta = self.rodada(nome_rodada)
        if not pasta:
            return {"erro": "rode o inventário primeiro"}
        s = config.carregar(self.sistema)
        inv = json.loads((pasta / "inventario.json").read_text(encoding="utf-8"))
        ids = self.ids_pendentes(pasta, inv, s, amostra)
        e = estimar(inv, repo_da_rodada(inv, s), f"{s.titulo}. {s.descricao}", s.tipos_com_ia, ids)
        e["pendentes"] = len(ids)
        return e

    @staticmethod
    def ids_pendentes(pasta: Path, inv: dict, s, amostra: int | None) -> list[str]:
        feitos = set()
        for f in (pasta / "fichas").glob("*.json") if (pasta / "fichas").exists() else []:
            try:
                feitos.add(json.loads(f.read_text(encoding="utf-8"))["id"])
            except Exception:
                pass
        ids = [i for i in alvos_com_ia(inv, s.tipos_com_ia) if i not in feitos]
        if amostra:
            # amostra variada: um pouco de cada tipo, dos maiores para os menores
            por_tipo: dict[str, list[str]] = {}
            for i in sorted(ids, key=lambda i: -inv["objetos"][i].get("linhas", 0)):
                por_tipo.setdefault(inv["objetos"][i]["tipo"], []).append(i)
            escolha: list[str] = []
            while len(escolha) < min(amostra, len(ids)):
                for lista in por_tipo.values():
                    if lista and len(escolha) < amostra:
                        escolha.append(lista.pop(0))
            ids = escolha
        return ids


def _handler(est: Estado):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _json(self, dados, status=200):
            corpo = json.dumps(dados, ensure_ascii=False, default=str).encode("utf-8")
            self.send_response(status)
            self.send_header("content-type", "application/json; charset=utf-8")
            self.send_header("cache-control", "no-store")
            self.send_header("content-length", str(len(corpo)))
            self.end_headers()
            self.wfile.write(corpo)

        def _corpo(self) -> dict:
            n = int(self.headers.get("content-length") or 0)
            return json.loads(self.rfile.read(n) or b"{}") if n else {}

        def do_GET(self):
            u = urlparse(self.path)
            q = {k: v[0] for k, v in parse_qs(u.query).items()}
            try:
                if u.path in ("/", "/index.html"):
                    return self._arquivo(PAINEL / "index.html")
                if u.path.startswith("/fontes/") or u.path == "/uncle.ico":
                    alvo = (PAINEL / u.path.lstrip("/")).resolve()
                    if PAINEL.resolve() in alvo.parents:
                        return self._arquivo(alvo)
                if u.path == "/api/saude":
                    return self._json({"ok": True, "versao": VERSAO})
                if u.path == "/api/estado":
                    return self._json(est.resumo(q.get("rodada")))
                if u.path == "/api/objetos":
                    return self._json(est.objetos(q.get("rodada")))
                if u.path == "/api/objeto":
                    return self._json(est.objeto(q.get("rodada"), q["id"]))
                if u.path == "/api/estimar":
                    return self._json(est.estimativa(q.get("rodada"), int(q["amostra"]) if q.get("amostra") else None))
            except Exception as e:
                traceback.print_exc()
                return self._json({"erro": str(e)}, 500)
            self._json({"erro": "não existe"}, 404)

        def do_POST(self):
            u = urlparse(self.path)
            try:
                b = self._corpo()
                if u.path == "/api/inventario":
                    ok = est.iniciar("atualizar e inventariar", est.t_atualizar_e_inventariar)
                    return self._json({"ok": ok, "erro": None if ok else "já há uma tarefa rodando"}, 200 if ok else 409)
                if u.path == "/api/repositorio":
                    caminho = (b.get("caminho") or "").strip()
                    if not caminho or not Path(caminho).exists():
                        return self._json({"erro": "pasta não encontrada"}, 400)
                    config.guardar_local(est.sistema, repositorio=caminho)
                    est.evento("outro", f"clone do sistema passou a ser {caminho}")
                    return self._json({"ok": True})
                if u.path == "/api/cartografo":
                    return self._cartografo(b)
                if u.path == "/api/parar":
                    if est.cartografo:
                        est.cartografo.parar.set()
                        est.evento("aviso", "pedido para parar o cartógrafo; um lote já enviado continua na Anthropic e pode ser cancelado lá")
                    return self._json({"ok": True})
                if u.path == "/api/desligar":
                    est.evento("outro", "Uncle desligado pelo painel")
                    self._json({"ok": True})
                    threading.Timer(0.3, est.desligar).start()
                    return
            except Exception as e:
                traceback.print_exc()
                return self._json({"erro": str(e)}, 500)
            self._json({"erro": "não existe"}, 404)

        def _cartografo(self, b: dict):
            if not anthropic_api.chave():
                return self._json({"erro": "a variável ANTHROPIC_API_KEY não está definida nesta máquina"}, 400)
            pasta = est.rodada(b.get("rodada"))
            if not pasta:
                return self._json({"erro": "rode o inventário primeiro"}, 400)
            modelo = b.get("modelo") or precos.PADRAO
            modo = b.get("modo") if b.get("modo") in ("lote", "direto") else "direto"
            amostra = int(b["amostra"]) if b.get("amostra") else None
            teto = float(b.get("teto_usd") or 0)
            s = config.carregar(est.sistema)
            inv = json.loads((pasta / "inventario.json").read_text(encoding="utf-8"))
            ids = est.ids_pendentes(pasta, inv, s, amostra)
            if not ids:
                return self._json({"erro": "todos os objetos desta rodada já têm ficha"}, 400)
            previsto = estimar(inv, repo_da_rodada(inv, s), f"{s.titulo}. {s.descricao}", s.tipos_com_ia, ids)["por_modelo"][modelo][modo]
            if teto < previsto:
                return self._json({"erro": f"o teto de US$ {teto:.2f} está abaixo da estimativa de US$ {previsto:.2f}"}, 400)
            ok = est.iniciar(f"cartógrafo ({modo})", est.t_cartografo, pasta, ids, modelo, modo, teto)
            return self._json({"ok": ok, "objetos": len(ids), "previsto": previsto, "erro": None if ok else "já há uma tarefa rodando"}, 200 if ok else 409)

        def _arquivo(self, caminho: Path):
            if not caminho.is_file():
                return self._json({"erro": "não existe"}, 404)
            corpo = caminho.read_bytes()
            self.send_response(200)
            self.send_header("content-type", (mimetypes.guess_type(str(caminho))[0] or "application/octet-stream")
                             + ("; charset=utf-8" if caminho.suffix == ".html" else ""))
            self.send_header("content-length", str(len(corpo)))
            self.end_headers()
            self.wfile.write(corpo)
    return H


def servir(sistema: str = "trilo") -> None:
    est = Estado(sistema)
    srv = ThreadingHTTPServer((config.HOST, config.PORTA), _handler(est))
    est.desligar = srv.shutdown
    print(f"{datetime.now():%Y-%m-%d %H:%M:%S} Uncle Fluzzer {VERSAO} em http://{config.HOST}:{config.PORTA}")
    est.retomar_lote()
    try:
        srv.serve_forever()
    finally:
        if est.cartografo:
            est.cartografo.parar.set()
