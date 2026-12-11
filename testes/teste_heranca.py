"""Teste da herança de fichas entre rodadas (sem rede, sem IA)."""

import json
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from uncle import config, heranca, inventario  # noqa: E402
from uncle.cartografo import Cartografo, alvos_com_ia  # noqa: E402
from teste_cartografo import Falso, repo_sintetico  # noqa: E402


def main() -> None:
    with tempfile.TemporaryDirectory() as d:
        r = Path(d)
        repo_sintetico(r)
        s = config.Sistema(nome="t", titulo="T", repositorio=r, saida=r / "saida")
        inv1 = inventario.montar(s)
        p1 = inventario.gravar(inv1, s)
        ids = alvos_com_ia(inv1, s.tipos_com_ia)
        c = Cartografo(p1, r, "T", Falso(inv1))
        c.iniciar(ids, "claude-sonnet-5-5", "direto", 1.0)
        c.rodar_direto(ids, "claude-sonnet-5-5", 1.0)
        assert c.estado["feitos"] == len(ids) == 4
        assert all("contexto_sha" in json.loads(f.read_text(encoding="utf-8")) for f in (p1 / "fichas").glob("*.json"))
        # muda só a tchau: a ficha dela não pode ser herdada, as outras sim
        (r / "supabase/functions/tchau/index.ts").write_text('export default 2;\nawait admin.from("contacts").select();\n')
        time.sleep(1.1)  # o nome da rodada vem do relógio
        inv2 = inventario.montar(s)
        p2 = inventario.gravar(inv2, s)
        assert heranca.rodada_com_fichas_anterior(p2) == p1
        h = heranca.herdar(p2, p1, r, "T", s.tipos_com_ia)
        assert h["herdadas"] == 3 and h["mudaram"] == ["servidor.tchau"], h
        assert all(json.loads(f.read_text(encoding="utf-8"))["herdada_de"] == p1.name for f in (p2 / "fichas").glob("*.json"))
        # rodar de novo não duplica nada
        h2 = heranca.herdar(p2, p1, r, "T", s.tipos_com_ia)
        assert h2["herdadas"] == 0
    print("teste_heranca: ok")


if __name__ == "__main__":
    main()
