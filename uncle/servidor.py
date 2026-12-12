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

from . import VERSAO, anthropic_api, auditor, cobertura, config, heranca, inventario, precos, rastreador, uso, visoes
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
        self.auditor: auditor.Auditor | None = None
        self.rastreador: rastreador.Rastreador | None = None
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

    def visao(self, nome_rodada: str | None) -> "visoes.Rodada | None":
        """Dados das visões da rodada, guardados por 30 s ou até a conferência de uso ou um fluxo mudar."""
        pasta = self.rodada(nome_rodada)
        if not pasta:
            return None
        def mt(p: Path) -> float:
            try:
                return p.stat().st_mtime
            except OSError:
                return 0.0
        chave = (str(pasta), mt(pasta / "uso.json"), mt(pasta / "auditor.json"), mt(pasta / "cartografo.json"), mt(pasta / "fluxos"),
                 mt(pasta / "rastreador.json"))
        c = getattr(self, "_visao", None)
        if c and c[0] == chave and time.time() - c[1] < 30:
            return c[2]
        s = config.carregar(self.sistema)
        inv = json.loads((pasta / "inventario.json").read_text(encoding="utf-8"))
        rd = visoes.Rodada(pasta, repo_da_rodada(inv, s))
        self._visao = (chave, time.time(), rd)
        return rd

    def conferir_uso(self, pasta: Path | None, sempre_avisar: bool = False) -> dict | None:
        """Conferência de uso (sem IA, segundos): refeita na abertura e depois do cartógrafo e do auditor."""
        if not pasta:
            return None
        try:
            s = config.carregar(self.sistema)
            inv = json.loads((pasta / "inventario.json").read_text(encoding="utf-8"))
            antes = uso.ler(pasta)
            r = uso.conferir(pasta, repo_da_rodada(inv, s), s.pasta_frente)
        except Exception as e:
            self.evento("aviso", f"não consegui fazer a conferência de uso: {e}")
            return None
        mudou = not antes or {k: v for k, v in antes["resumo"].items()} != r["resumo"]
        if mudou or sempre_avisar:
            m = r["resumo"]
            if m["desconhecidas"]:
                texto = (f"conferência de uso, sem IA: das {m['desconhecidas']} fichas que a auditoria deixou desconhecidas, "
                         f"{m['ligado']} voltaram a ligado e {m['sem_uso']} ficaram sem uso; {m['desconhecido']} continuam desconhecidas")
            else:
                texto = "conferência de uso, sem IA: nenhuma ficha desconhecida para conferir"
            if m["para_olhar"]:
                texto += f"; em {m['para_olhar']} fichas o código discorda da auditoria (veja na auditoria)"
            if r["arquivos_diferentes"]:
                texto += f"; {len(r['arquivos_diferentes'])} arquivos do clone mudaram depois do inventário e ficaram de fora"
            self.evento("feita" if not r["arquivos_diferentes"] else "aviso", texto)
        return r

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
        self.conferir_uso(pasta)

    def t_auditor(self, pasta: Path, ids: list[str], modelo: str, modo: str, teto: float) -> None:
        s = config.carregar(self.sistema)
        inv = json.loads((pasta / "inventario.json").read_text(encoding="utf-8"))
        a = auditor.Auditor(pasta, repo_da_rodada(inv, s), f"{s.titulo}. {s.descricao}", anthropic_api.Cliente(), self.evento)
        self.auditor = a
        a.iniciar(ids, modelo, modo, teto)
        nome = precos.MODELOS[modelo]["nome"]
        if modo == "lote":
            self.tarefa["detalhe"] = "enviando o lote do auditor"
            lote_id = a.enviar_lote(ids, modelo)
            self.evento("outro", f"lote do auditor {lote_id} enviado: {len(ids)} fichas, {nome}, metade do preço")
            self.tarefa["detalhe"] = "esperando o lote do auditor"
            a.acompanhar_lote()
        else:
            self.evento("outro", f"auditor direto: {len(ids)} fichas, {nome}, teto de US$ {teto:.2f}")
            a.rodar_direto(ids, modelo, teto, ao_objeto=lambda oid: self.tarefa and self.tarefa.update(atual=oid))
        e = a.estado
        d = self.auditoria(pasta)
        self.evento("feita" if e.get("situacao") == "concluido" else "aviso",
                    f"auditor {e.get('situacao')}: {e.get('feitos', 0)} fichas auditadas, {e.get('falhas', 0)} falhas, "
                    f"{d['fichas_com_divergencia']} fichas com divergência, US$ {e.get('custo_usd', 0):.2f}")
        self.auditor = None
        self.conferir_uso(pasta)

    def t_rastreador(self, pasta: Path, fluxos: list[dict], modelo: str, teto: float) -> None:
        s = config.carregar(self.sistema)
        inv = json.loads((pasta / "inventario.json").read_text(encoding="utf-8"))
        r = rastreador.Rastreador(pasta, repo_da_rodada(inv, s), f"{s.titulo}. {s.descricao}", anthropic_api.Cliente(), self.evento)
        self.rastreador = r
        self.evento("outro", f"rastreador: {len(fluxos)} fluxos, {precos.MODELOS[modelo]['nome']}, teto de US$ {teto:.2f}")
        r.rodar(fluxos, modelo, teto, ao_passo=lambda txt: self.tarefa and self.tarefa.update(atual=txt))
        e = r.estado
        self.evento("feita" if e.get("situacao") == "concluido" else "aviso",
                    f"rastreador {e.get('situacao')}: {e.get('feitos', 0)} fluxos, {e.get('falhas', 0)} falhas, US$ {e.get('custo_usd', 0):.2f}")
        self.rastreador = None

    def retomar_lote(self) -> None:
        pasta = self.rodada()
        if not pasta:
            return
        s = config.carregar(self.sistema)
        for arq, classe, nome in (("cartografo.json", Cartografo, "cartógrafo"), ("auditor.json", auditor.Auditor, "auditor")):
            if not (pasta / arq).exists():
                continue
            try:
                e = json.loads((pasta / arq).read_text(encoding="utf-8"))
            except Exception:
                continue
            if not (e.get("modo") == "lote" and e.get("situacao") == "rodando" and e.get("lote_id")):
                continue

            def retomar(classe=classe, nome=nome):
                inv = json.loads((pasta / "inventario.json").read_text(encoding="utf-8"))
                c = classe(pasta, repo_da_rodada(inv, s), f"{s.titulo}. {s.descricao}", anthropic_api.Cliente(), self.evento)
                setattr(self, "auditor" if classe is auditor.Auditor else "cartografo", c)
                self.tarefa["detalhe"] = f"esperando o lote do {nome}"
                c.acompanhar_lote()
                self.evento("feita", f"lote do {nome} recolhido: {c.estado.get('feitos', 0)} feitos, US$ {c.estado.get('custo_usd', 0):.2f}")
                setattr(self, "auditor" if classe is auditor.Auditor else "cartografo", None)
            if self.iniciar(f"{nome} (lote retomado)", retomar):
                self.evento("outro", f"retomando o acompanhamento do lote {e['lote_id']} do {nome}")
                return

    # ---------- auditoria e fluxos ----------
    @staticmethod
    def auditoria(pasta: Path, limite: int = 120) -> dict:
        """Resumo das auditorias da rodada e a lista das divergências, das mais graves para as menores."""
        fichas = len(list((pasta / "fichas").glob("*.json"))) if (pasta / "fichas").exists() else 0
        cont = {v: 0 for v in auditor.VEREDITOS}
        estado_div, com_div, auditadas, desatualizadas, prova_ruim, resolvidas = 0, 0, 0, 0, 0, 0
        u = uso.ler(pasta)
        por_uso = (u or {}).get("fichas", {})
        divergencias = []
        peso = {"falso": 0, "sem_prova": 1, "corrigido": 2}
        for f in sorted((pasta / "auditorias").glob("*.json")) if (pasta / "auditorias").exists() else []:
            try:
                a = json.loads(f.read_text(encoding="utf-8"))
            except Exception:
                continue
            fx = auditor.ler_ficha(pasta, a["id"])
            if not fx or fx.get("ficha") is None or auditor.sha_ficha(fx["ficha"]) != a.get("ficha_sha"):
                desatualizadas += 1
                continue
            auditadas += 1
            r = a["resumo"]
            for v in auditor.VEREDITOS:
                cont[v] += r.get(v, 0)
            if not a["conferencia_mecanica"]["ok"]:
                prova_ruim += 1
            au = a["auditoria"]
            resolvida = False
            if au["estado"]["veredito"] != "confirmado":
                du = por_uso.get(a["id"]) if au["estado"].get("valor_correto") == "desconhecido" else None
                resolvida = bool(du and du["estado"] != "desconhecido")
                if resolvida:
                    resolvidas += 1
                else:
                    estado_div += 1
                divergencias.append({"id": a["id"], "onde": "estado", "veredito": au["estado"]["veredito"],
                                     "texto": f'{fx["ficha"]["estado"]["valor"]} deveria ser {au["estado"]["valor_correto"]}: {au["estado"]["motivo"]}',
                                     "prova": au["estado"]["prova"], "uso": du, "resolvida": resolvida})
            if r["divergencias"] - (1 if resolvida else 0) > 0:
                com_div += 1
            for it in au.get("itens", []):
                if it["veredito"] == "confirmado":
                    continue
                lista = fx["ficha"].get(it["secao"], [])
                original = lista[it["indice"]] if 0 <= it["indice"] < len(lista) else {}
                divergencias.append({"id": a["id"], "onde": f'{it["secao"]} {it["indice"]}', "veredito": it["veredito"],
                                     "original": original.get("texto") or original.get("efeito") or original.get("alvo") or "",
                                     "texto": it["correcao"], "prova": it["prova"]})
        divergencias.sort(key=lambda d: (d["onde"] != "estado", bool(d.get("resolvida")), peso.get(d["veredito"], 3)))
        return {"fichas": fichas, "auditadas": auditadas, "desatualizadas": desatualizadas, "vereditos": cont,
                "estados_divergentes": estado_div, "resolvidas_pela_conferencia_de_uso": resolvidas,
                "fichas_com_divergencia": com_div, "com_prova_ruim": prova_ruim,
                "total_divergencias": len(divergencias), "divergencias": divergencias[:limite]}

    @staticmethod
    def fluxos(pasta: Path, s) -> list[dict]:
        saida = []
        for f in rastreador.fluxos_do_sistema(s):
            arq = pasta / "fluxos" / f"{f['id']}.json"
            item = {"id": f["id"], "titulo": f["titulo"], "feito": arq.exists()}
            if arq.exists():
                r = json.loads(arq.read_text(encoding="utf-8"))
                item.update(custo_usd=r["custo_usd"], passos=len(r["relatorio"]["passos"]),
                            pontos_de_falha=len(r["relatorio"]["pontos_de_falha"]),
                            divergencias=len(r["relatorio"]["divergencias_com_fichas"]),
                            prova_ok=r["conferencia_mecanica"]["ok"], escrito_em=r["escrito_em"])
            saida.append(item)
        return saida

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
            for arq, chave in (("auditor.json", "auditor"), ("rastreador.json", "rastreador")):
                try:
                    x = json.loads((pasta / arq).read_text(encoding="utf-8"))
                    x.pop("ids", None); x.pop("mapa_ids", None)
                    r["rodada"][chave] = x
                except Exception:
                    r["rodada"][chave] = None
            a = self.auditoria(pasta, limite=0)
            a.pop("divergencias")
            r["rodada"]["auditoria"] = a
            u = uso.ler(pasta)
            r["rodada"]["uso"] = ({k: u.get(k) for k in ("versao", "gerado_em", "resumo", "ligacoes", "alcancados_pela_frente",
                                                         "entradas_frente", "arquivos_diferentes")}
                                  | {"para_olhar": (u.get("para_olhar") or [])[:50], "arquivos_diferentes": len(u.get("arquivos_diferentes") or [])}
                                  if u else None)
            r["rodada"]["fluxos"] = self.fluxos(pasta, s)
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
                fichas[x["id"]] = (x["ficha"]["estado"]["valor"], x["conferencia_mecanica"]["ok"], auditor.sha_ficha(x["ficha"]))
            except Exception:
                pass
        auds = {}
        for f in (pasta / "auditorias").glob("*.json") if (pasta / "auditorias").exists() else []:
            try:
                x = json.loads(f.read_text(encoding="utf-8"))
                auds[x["id"]] = (x["resumo"]["divergencias"], x["auditoria"]["estado"].get("valor_correto"), x.get("ficha_sha"))
            except Exception:
                pass
        por_uso = (uso.ler(pasta) or {}).get("fichas", {})

        def efetivo(oid: str, fx) -> tuple[str | None, str | None]:
            """Estado que vale: o da conferência de uso, senão o da auditoria em vigor, senão o da ficha."""
            if not fx:
                return None, None
            valor, fonte = fx[0], "ficha"
            au = auds.get(oid)
            if au and au[2] == fx[2] and au[1]:
                valor, fonte = au[1], "auditoria"
            du = por_uso.get(oid)
            if valor == "desconhecido" and du and du["estado"] != "desconhecido":
                valor, fonte = du["estado"], "uso"
            return valor, fonte
        saida = []
        for oid, o in inv["objetos"].items():
            fx = fichas.get(oid)
            valor, fonte = efetivo(oid, fx)
            au = auds.get(oid)
            div = au[0] if au else None
            if div and fonte == "uso":
                div -= 1  # a divergência do estado foi resolvida pela conferência de uso
            saida.append({"id": oid, "tipo": o["tipo"], "linhas": o.get("linhas", 0), "entra": n_in.get(oid, 0), "sai": n_out.get(oid, 0),
                          "classe": ("esperando_banco" if o.get("origem") == "referenciado_no_codigo"
                                     else "mecanica" if not precisa_ia(o, s.tipos_com_ia) else "ficha" if fx else "sem_ficha"),
                          "estado": valor, "estado_fonte": fonte, "estado_ficha": fx[0] if fx else None,
                          "prova_ok": fx[1] if fx else None, "auditada": oid in auds, "divergencias": div})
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
        aud = auditor.ler_auditoria(pasta, oid)
        if aud and ficha and aud.get("ficha_sha") != auditor.sha_ficha(ficha["ficha"]):
            aud["desatualizada"] = True
        return {"objeto": o, "sai": [a for a in inv["arestas"] if a["de"] == oid][:300],
                "entra": [a for a in inv["arestas"] if a["para"] == oid][:300],
                "avisos": [a for a in inv["avisos"] if a.get("alvo") == oid or a.get("de") == oid], "ficha": ficha,
                "auditoria": aud, "uso": ((uso.ler(pasta) or {}).get("fichas") or {}).get(oid)}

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
    def ids_auditoria(pasta: Path, inv: dict, amostra: int | None, parte: str | None = None) -> list[str]:
        ids = [i for i in auditor.pendentes(pasta) if auditor.da_parte(inv["objetos"].get(i, {}).get("tipo", "?"), parte)]
        if amostra:
            # amostra que mais ensina: um pouco de cada tipo, começando pelas fichas mais longas (mais afirmações)
            por_tipo: dict[str, list[str]] = {}
            for i in sorted(ids, key=lambda i: -inv["objetos"].get(i, {}).get("linhas", 0)):
                por_tipo.setdefault(inv["objetos"].get(i, {}).get("tipo", "?"), []).append(i)
            escolha: list[str] = []
            while len(escolha) < min(amostra, len(ids)):
                for lista in por_tipo.values():
                    if lista and len(escolha) < amostra:
                        escolha.append(lista.pop(0))
            ids = escolha
        return ids

    def estimativa_auditor(self, nome_rodada: str | None, amostra: int | None, parte: str | None = None) -> dict:
        pasta = self.rodada(nome_rodada)
        if not pasta:
            return {"erro": "rode o inventário primeiro"}
        s = config.carregar(self.sistema)
        inv = json.loads((pasta / "inventario.json").read_text(encoding="utf-8"))
        ids = self.ids_auditoria(pasta, inv, amostra, parte)
        e = auditor.estimar(pasta, inv, repo_da_rodada(inv, s), f"{s.titulo}. {s.descricao}", ids)
        pend = auditor.pendentes(pasta)
        e["pendentes"] = len(pend)
        e["por_parte"] = {p: sum(1 for i in pend if auditor.da_parte(inv["objetos"].get(i, {}).get("tipo", "?"), p)) for p in auditor.PARTES}
        return e

    def fluxos_escolhidos(self, ids: list[str] | None) -> list[dict]:
        s = config.carregar(self.sistema)
        todos = rastreador.fluxos_do_sistema(s)
        return [f for f in todos if not ids or f["id"] in ids]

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
                if u.path == "/api/estimar_auditor":
                    return self._json(est.estimativa_auditor(q.get("rodada"), int(q["amostra"]) if q.get("amostra") else None,
                                                             q.get("parte") if q.get("parte") in auditor.PARTES else None))
                if u.path == "/api/estimar_rastreador":
                    fl = est.fluxos_escolhidos([x for x in (q.get("fluxos") or "").split(",") if x])
                    return self._json(rastreador.estimar(fl))
                if u.path == "/api/divergencias":
                    pasta = est.rodada(q.get("rodada"))
                    return self._json(est.auditoria(pasta, limite=400) if pasta else {"erro": "sem rodada"})
                if u.path == "/api/fluxo":
                    # o rastreador grava fluxos/<id>.json; até a 0.2.5 este pedido procurava outro nome e não achava
                    rd = est.visao(q.get("rodada"))
                    r = rd.fluxos().get(q.get("id", "")) if rd else None
                    return self._json(r or {"erro": "fluxo ainda não rastreado"}, 200 if r else 404)
                if u.path == "/api/visao/sistema":
                    rd = est.visao(q.get("rodada"))
                    if not rd:
                        return self._json({"erro": "rode o inventário primeiro"}, 404)
                    return self._json(visoes.modelo_sistema(rd, config.carregar(est.sistema).titulo))
                if u.path == "/api/visao/fluxos":
                    rd = est.visao(q.get("rodada"))
                    return self._json([{"id": k, "titulo": r.get("titulo", k), "falhas": len(r["relatorio"].get("pontos_de_falha", [])),
                                        "passos": len(r["relatorio"].get("passos", []))} for k, r in (rd.fluxos() if rd else {}).items()])
                if u.path == "/api/visao/fluxo":
                    rd = est.visao(q.get("rodada"))
                    m = visoes.modelo_fluxo(rd, q.get("id", "")) if rd else {"erro": "sem rodada"}
                    if "erro" not in m:
                        m["medidas"] = {"col": visoes.COL, "tarefa_l": visoes.TAREFA_L, "tarefa_a": visoes.TAREFA_A,
                                        "raia_a": visoes.RAIA_A, "cabeca": visoes.CABECA, "esq": visoes.ESQ}
                    return self._json(m, 404 if "erro" in m else 200)
                if u.path == "/api/visao/fluxo.bpmn":
                    rd = est.visao(q.get("rodada"))
                    m = visoes.modelo_fluxo(rd, q.get("id", "")) if rd else {"erro": "sem rodada"}
                    if "erro" in m:
                        return self._json(m, 404)
                    corpo = visoes.bpmn_xml(m).encode("utf-8")
                    self.send_response(200)
                    self.send_header("content-type", "application/xml; charset=utf-8")
                    self.send_header("content-disposition", f'attachment; filename="trilo-{m["id"]}.bpmn"')
                    self.send_header("content-length", str(len(corpo)))
                    self.end_headers()
                    self.wfile.write(corpo)
                    return
                if u.path == "/api/visao/peca":
                    rd = est.visao(q.get("rodada"))
                    v = visoes.vizinhanca(rd, q.get("id", "")) if rd else {"erro": "sem rodada"}
                    return self._json(v, 404 if "erro" in v else 200)
                if u.path == "/api/trecho":
                    rd = est.visao(q.get("rodada"))
                    if not rd:
                        return self._json({"erro": "sem rodada"}, 404)
                    t = visoes.trecho(rd.repo, rd.inv, q.get("arquivo", ""), int(q.get("ini") or 1), int(q.get("fim") or q.get("ini") or 1),
                                      int(q.get("contexto") or 6))
                    return self._json(t, 404 if "erro" in t else 200)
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
                if u.path == "/api/auditor":
                    return self._auditor(b)
                if u.path == "/api/rastreador":
                    return self._rastreador(b)
                if u.path == "/api/parar":
                    for nome in ("cartografo", "auditor", "rastreador"):
                        p = getattr(est, nome)
                        if p:
                            p.parar.set()
                            est.evento("aviso", f"pedido para parar o {p.NOME if hasattr(p, 'NOME') else 'rastreador'}; "
                                                "um lote já enviado continua na Anthropic e pode ser cancelado lá")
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

        def _auditor(self, b: dict):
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
            parte = b.get("parte") if b.get("parte") in auditor.PARTES else None
            ids = est.ids_auditoria(pasta, inv, amostra, parte)
            if not ids:
                return self._json({"erro": "todas as fichas desta parte já foram auditadas (ou ainda não há fichas)"}, 400)
            previsto = auditor.estimar(pasta, inv, repo_da_rodada(inv, s), f"{s.titulo}. {s.descricao}", ids)["por_modelo"][modelo][modo]
            if teto < previsto:
                return self._json({"erro": f"o teto de US$ {teto:.2f} está abaixo da estimativa de US$ {previsto:.2f}"}, 400)
            ok = est.iniciar(f"auditor ({modo}{', ' + parte if parte else ''})", est.t_auditor, pasta, ids, modelo, modo, teto)
            return self._json({"ok": ok, "objetos": len(ids), "previsto": previsto, "erro": None if ok else "já há uma tarefa rodando"}, 200 if ok else 409)

        def _rastreador(self, b: dict):
            if not anthropic_api.chave():
                return self._json({"erro": "a variável ANTHROPIC_API_KEY não está definida nesta máquina"}, 400)
            pasta = est.rodada(b.get("rodada"))
            if not pasta or not (pasta / "fichas").exists():
                return self._json({"erro": "o rastreador precisa de uma rodada com fichas"}, 400)
            modelo = b.get("modelo") or precos.PADRAO
            teto = float(b.get("teto_usd") or 0)
            fluxos = est.fluxos_escolhidos(b.get("fluxos") or None)
            if not fluxos:
                return self._json({"erro": "nenhum fluxo escolhido"}, 400)
            faixa = rastreador.estimar(fluxos)["por_modelo"][modelo]
            if teto < faixa["baixo"]:
                return self._json({"erro": f"o teto de US$ {teto:.2f} está abaixo do piso estimado de US$ {faixa['baixo']:.2f}"}, 400)
            ok = est.iniciar("rastreador", est.t_rastreador, pasta, fluxos, modelo, teto)
            return self._json({"ok": ok, "fluxos": len(fluxos), "faixa": faixa, "erro": None if ok else "já há uma tarefa rodando"}, 200 if ok else 409)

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

    def reconferir_ao_abrir():
        # a regra da conferência pode ter mudado de uma versão para outra; não usa IA e leva segundos
        try:
            from .reconferir import reconferir
            pasta = est.rodada()
            if pasta:
                s = config.carregar(sistema)
                inv = json.loads((pasta / "inventario.json").read_text(encoding="utf-8"))
                r = reconferir(pasta, repo_da_rodada(inv, s))
                if any(r["mudaram"].values()):
                    est.evento("outro", f"conferência das provas refeita na abertura: {r['mudaram']['fichas']} fichas, "
                                        f"{r['mudaram']['auditorias']} auditorias e {r['mudaram']['fluxos']} fluxos atualizados; "
                                        f"provas que não conferem nas fichas: {r['provas_ruins_nas_fichas_antes']} antes, {r['depois']} agora")
        except Exception as e:
            est.evento("aviso", f"não consegui refazer a conferência das provas: {e}")
        # a conferência de uso também é mecânica: refeita a cada abertura, com a regra da versão que abriu
        est.conferir_uso(est.rodada())
    threading.Thread(target=reconferir_ao_abrir, daemon=True).start()
    try:
        srv.serve_forever()
    finally:
        for p in (est.cartografo, est.auditor, est.rastreador):
            if p:
                p.parar.set()
