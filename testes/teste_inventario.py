"""Teste do inventário com um repositório sintético mínimo (sem rede, sem IA)."""

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from uncle import config, inventario  # noqa: E402


def main() -> None:
    with tempfile.TemporaryDirectory() as d:
        r = Path(d)
        (r / "supabase/functions/_shared").mkdir(parents=True)
        (r / "supabase/functions/ola").mkdir()
        (r / "supabase/functions/_shared/util.ts").write_text('export const x = 1;\n')
        (r / "supabase/functions/ola/index.ts").write_text(
            'import { x } from "../_shared/util.ts";\n'
            'await admin.from("contacts").select("*");\n'
            'await admin.rpc("mover_negocio", {});\n'
            'fetch(url + "/functions/v1/nao-existe");\n')
        (r / "src/pages").mkdir(parents=True)
        (r / "src/pages/Inicio.tsx").write_text('supabase.functions.invoke("ola");\n')
        (r / "supabase/config.toml").write_text('[functions.ola]\nverify_jwt = false\n')
        s = config.Sistema(nome="t", titulo="T", repositorio=r, saida=r / "saida")
        inv = inventario.montar(s)
        o = inv["objetos"]
        assert o["servidor.ola"]["verify_jwt"] is False
        assert "compartilhado.util.ts" in o and "tela.pages/Inicio.tsx" in o
        tipos = {(a["de"], a["para"], a["tipo"]) for a in inv["arestas"]}
        assert ("servidor.ola", "tabela.contacts", "acessa_tabela") in tipos
        assert ("servidor.ola", "funcao_banco.mover_negocio", "chama_rpc") in tipos
        assert ("tela.pages/Inicio.tsx", "servidor.ola", "chama_servidor") in tipos
        assert ("servidor.ola", "compartilhado.util.ts", "importa") in tipos
        avisos = {(a["tipo"], a["alvo"]) for a in inv["avisos"]}
        assert ("chamada_para_funcao_inexistente", "servidor.nao-existe") in avisos
        assert ("catalogo_do_banco_ausente", "docs/banco/catalogo.json") in avisos
        assert all(":" in a["prova"] for a in inv["arestas"])
        pasta = inventario.gravar(inv, s)
        assert (pasta / "inventario.json").exists() and (pasta / "inventario.md").exists()
    print("teste_inventario: ok")


if __name__ == "__main__":
    main()
