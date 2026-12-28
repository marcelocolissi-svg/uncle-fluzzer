"""Linha de comando do Uncle Fluzzer.

    pythonw -m uncle app                 o jeito normal: liga o painel em segundo plano e abre a janela (é o que o ícone faz)
    python -m uncle servir               liga o painel neste console (para quem desenvolve)
    python -m uncle desligar             desliga o Uncle que estiver rodando em segundo plano
    python -m uncle inventario trilo [--repositorio CAMINHO]
    python -m uncle estimar trilo [--amostra N]
    python -m uncle cobertura trilo
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
import urllib.request
import webbrowser

from . import VERSAO, config, inventario

URL = f"http://{config.HOST}:{config.PORTA}"


def _sem_console() -> None:
    """Rodando sem janela (pythonw), as mensagens vão para um registro em vez de sumir."""
    if sys.stdout is None or sys.stderr is None or "--fundo" in sys.argv:
        config.ESTADO.mkdir(parents=True, exist_ok=True)
        f = open(config.ESTADO / "uncle-servidor.log", "a", encoding="utf-8", buffering=1)
        sys.stdout = sys.stderr = f
        print(f"\n{time.strftime('%Y-%m-%d %H:%M:%S')} Uncle ligando em segundo plano")


def _ligado(tempo: float = 1.5) -> bool:
    try:
        with urllib.request.urlopen(URL + "/api/saude", timeout=tempo) as r:
            return bool(json.loads(r.read()).get("ok"))
    except Exception:
        return False


def _navegador_app() -> str | None:
    if sys.platform != "win32":
        return None
    for base in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles"), os.environ.get("LOCALAPPDATA")):
        if base:
            for c in (os.path.join(base, "Microsoft", "Edge", "Application", "msedge.exe"),
                      os.path.join(base, "Google", "Chrome", "Application", "chrome.exe")):
                if os.path.exists(c):
                    return c
    return None


def abrir_janela() -> None:
    exe = _navegador_app()
    if exe:
        subprocess.Popen([exe, "--app=" + URL, "--window-size=1480,940"],
                         creationflags=getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
    else:
        webbrowser.open(URL)


def app() -> None:
    if not _ligado(2):
        exe = sys.executable
        if sys.platform == "win32" and exe.lower().endswith("python.exe"):
            exe = exe[:-10] + "pythonw.exe"
        bandeiras = (0x00000008 | 0x00000200 | 0x08000000) if sys.platform == "win32" else 0
        subprocess.Popen([exe, "-X", "utf8", "-m", "uncle", "servir", "--fundo"], cwd=str(config.RAIZ),
                         creationflags=bandeiras, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, close_fds=True)
        for _ in range(60):
            if _ligado(0.8):
                break
            time.sleep(0.5)
    abrir_janela()


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    _sem_console()
    p = argparse.ArgumentParser(prog="uncle", description=f"Uncle Fluzzer {VERSAO}")
    sub = p.add_subparsers(dest="comando")
    sub.add_parser("app")
    sv = sub.add_parser("servir")
    sv.add_argument("--fundo", action="store_true")
    sv.add_argument("--sistema", default="trilo")
    sub.add_parser("desligar")
    inv = sub.add_parser("inventario", help="inventário mecânico (sem IA) de um sistema")
    inv.add_argument("sistema")
    inv.add_argument("--repositorio")
    es = sub.add_parser("estimar", help="estimativa de custo do cartógrafo para a última rodada")
    es.add_argument("sistema")
    es.add_argument("--amostra", type=int)
    co = sub.add_parser("cobertura", help="cobertura da última rodada")
    co.add_argument("sistema")
    he = sub.add_parser("herdar", help="copia para a última rodada as fichas da anterior cujo contexto não mudou")
    he.add_argument("sistema")
    rc = sub.add_parser("reconferir", help="refaz, sem IA, a conferência das provas da última rodada")
    rc.add_argument("sistema")
    cu = sub.add_parser("conferir-uso", help="conferência de uso, sem IA: acha a linha que usa cada peça importada")
    cu.add_argument("sistema")
    cu.add_argument("--rodada", help="nome da rodada (padrão: a última)")
    a = p.parse_args(argv)
    if a.comando in (None, "app"):
        app()
    elif a.comando == "servir":
        if _ligado(1.5):  # perguntar ao servidor, e não testar a porta: conexão em encerramento não é outro Uncle
            print(f"já existe um Uncle ligado em {URL}")
            return 0
        from . import servidor
        servidor.servir(a.sistema)
    elif a.comando == "desligar":
        try:
            urllib.request.urlopen(urllib.request.Request(URL + "/api/desligar", method="POST"), timeout=5).read()
            print("Uncle desligando.")
        except Exception:
            print("O Uncle não estava ligado.")
    elif a.comando == "inventario":
        s = config.carregar(a.sistema, a.repositorio)
        if not s.repositorio.exists():
            print(f"repositório não encontrado: {s.repositorio}", file=sys.stderr)
            return 2
        if a.repositorio:
            config.guardar_local(a.sistema, repositorio=str(s.repositorio))
        dados = inventario.montar(s)
        pasta = inventario.gravar(dados, s)
        print(f"{sum(dados['contagem'].values())} objetos, {len(dados['arestas'])} ligações, "
              f"{len(dados['avisos'])} avisos; saída em {pasta}")
    elif a.comando == "herdar":
        from . import heranca
        from .servidor import Estado, repo_da_rodada
        est = Estado(a.sistema)
        s = config.carregar(a.sistema)
        nova = est.rodada()
        antiga = heranca.rodada_com_fichas_anterior(nova) if nova else None
        if not antiga:
            print("não há rodada anterior com fichas")
            return 1
        dados = json.loads((nova / "inventario.json").read_text(encoding="utf-8"))
        h = heranca.herdar(nova, antiga, repo_da_rodada(dados, s), f"{s.titulo}. {s.descricao}", s.tipos_com_ia)
        print(json.dumps({**h, "mudaram": len(h["mudaram"])}, ensure_ascii=False))
    elif a.comando == "reconferir":
        from .reconferir import reconferir
        from .servidor import Estado, repo_da_rodada
        est = Estado(a.sistema)
        s = config.carregar(a.sistema)
        pasta = est.rodada()
        dados = json.loads((pasta / "inventario.json").read_text(encoding="utf-8"))
        print(json.dumps(reconferir(pasta, repo_da_rodada(dados, s)), ensure_ascii=False))
    elif a.comando == "conferir-uso":
        from . import uso
        from .servidor import Estado, repo_da_rodada
        est = Estado(a.sistema)
        s = config.carregar(a.sistema)
        pasta = est.rodada(a.rodada)
        if not pasta:
            print("rodada não encontrada", file=sys.stderr)
            return 1
        dados = json.loads((pasta / "inventario.json").read_text(encoding="utf-8"))
        r = uso.conferir(pasta, repo_da_rodada(dados, s), s.pasta_frente)
        print(json.dumps({k: r[k] for k in ("resumo", "ligacoes", "alcancados_pela_frente", "segundos")}
                         | {"arquivos_diferentes": len(r["arquivos_diferentes"]), "saida": str(pasta / "uso.json")},
                         ensure_ascii=False, indent=1))
    elif a.comando in ("estimar", "cobertura"):
        from .servidor import Estado
        est = Estado(a.sistema)
        if a.comando == "estimar":
            print(json.dumps(est.estimativa(None, a.amostra), ensure_ascii=False, indent=1))
        else:
            from . import cobertura
            pasta = est.rodada()
            print(json.dumps(cobertura.medir(pasta, config.carregar(a.sistema).tipos_com_ia), ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
