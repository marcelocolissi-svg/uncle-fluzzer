"""Linha de comando do Uncle Fluzzer.

    python -m uncle inventario trilo [--repositorio CAMINHO]
"""

from __future__ import annotations

import argparse
import sys

from . import VERSAO, config, inventario


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="uncle", description=f"Uncle Fluzzer {VERSAO}")
    sub = p.add_subparsers(dest="comando", required=True)
    inv = sub.add_parser("inventario", help="inventário mecânico (sem IA) de um sistema")
    inv.add_argument("sistema")
    inv.add_argument("--repositorio")
    a = p.parse_args(argv)
    if a.comando == "inventario":
        s = config.carregar(a.sistema, a.repositorio)
        if not s.repositorio.exists():
            print(f"repositório não encontrado: {s.repositorio}", file=sys.stderr)
            return 2
        dados = inventario.montar(s)
        pasta = inventario.gravar(dados, s)
        print(f"{sum(dados['contagem'].values())} objetos, {len(dados['arestas'])} ligações, "
              f"{len(dados['avisos'])} avisos; saída em {pasta}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
