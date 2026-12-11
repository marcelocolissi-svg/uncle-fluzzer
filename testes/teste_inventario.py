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
        (r / "supabase/functions/_shared/varios.ts").write_text('export const a = 1;\nexport const b = 2;\n')
        (r / "supabase/functions/multi").mkdir()
        (r / "supabase/functions/multi/index.ts").write_text(
            'import {\n  a,\n  b,\n} from "../_shared/varios.ts";\n'
            'await supabase.functions.invoke(\n  "ola",\n  { body: {} },\n);\n'
            'await supabase.storage\n  .from("fotos").list();\n'
            'await supabase\n  .functions\n  .invoke<Resp>("ola", {});\n'
            'const fn = x ? "ola" : "outra";\n'
            'const src = `${base}/multi?form=1`;\n')
        (r / "supabase/config.toml").write_text('[functions.ola]\nverify_jwt = false\n')
        s = config.Sistema(nome="t", titulo="T", repositorio=r, saida=r / "saida")
        inv = inventario.montar(s)
        o = inv["objetos"]
        assert o["servidor.ola"]["verify_jwt"] is False
        assert "compartilhado.util.ts" in o and "tela.pages/Inicio.tsx" in o
        tipos = {(a["de"], a["para"], a["tipo"]) for a in inv["arestas"]}
        provas = {(a["de"], a["para"]): a["prova"] for a in inv["arestas"]}
        # import e chamada em várias linhas (bug achado na rodada de 11/12): a prova é a linha do nome
        assert ("servidor.multi", "compartilhado.varios.ts", "importa") in tipos
        assert provas[("servidor.multi", "compartilhado.varios.ts")] == "supabase/functions/multi/index.ts:4"
        assert ("servidor.multi", "servidor.ola", "chama_servidor") in tipos
        assert {"supabase/functions/multi/index.ts:6", "supabase/functions/multi/index.ts:13"} <= {
            a["prova"] for a in inv["arestas"] if a["de"] == "servidor.multi" and a["para"] == "servidor.ola"}
        # invoke com tipo genérico e quebrado em linhas (a prova é a do primeiro invoke achado, linha 6)
        assert sum(1 for a in inv["arestas"] if a["de"] == "servidor.multi" and a["para"] == "servidor.ola" and a["tipo"] == "chama_servidor") == 2
        # nome citado como texto: conta como chamador; a própria função não se cita
        assert ("tela.pages/Inicio.tsx", "servidor.ola", "chama_servidor") in tipos
        assert ("servidor.multi", "servidor.multi", "cita_nome_da_funcao") not in tipos
        assert ("servidor.multi", "bucket.fotos", "usa_bucket") in tipos and ("servidor.multi", "tabela.fotos", "acessa_tabela") not in tipos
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
