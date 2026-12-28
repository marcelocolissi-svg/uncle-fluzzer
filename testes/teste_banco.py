"""Teste da leitura da foto do banco (formato do montador do Trilo), sem rede."""

import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from uncle import cobertura, config, inventario  # noqa: E402


def main() -> None:
    with tempfile.TemporaryDirectory() as d:
        r = Path(d)
        (r / "supabase/functions/ola").mkdir(parents=True)
        (r / "supabase/functions/agendada").mkdir(parents=True)
        (r / "supabase/functions/ola/index.ts").write_text('await admin.from("deals").select("*");\nawait admin.rpc("mover_negocio", {});\nawait admin.from("painel").select();\nawait supabase.storage\n  .from("fotos").list();\n')
        (r / "supabase/functions/agendada/index.ts").write_text('export default 1;\n')
        (r / "docs/banco").mkdir(parents=True)
        cat = {
            "origem": {"lido_em": "2026-12-11T04:24:28Z"},
            "tabelas": [{"id": "public.deals", "nome": "deals", "linhas": 35}, {"id": "public.activities", "nome": "activities", "linhas": 1}],
            "views": [{"id": "public.painel", "nome": "painel"}],
            "funcoes": [
                {"id": "public.mover_negocio(p_deal uuid)", "nome": "mover_negocio", "chama": [], "escreve_em": ["public.deals"], "le_de": ["public.deals"], "pg_net": []},
                {"id": "public.registrar()", "nome": "registrar", "chama": ["public.mover_negocio(p_deal uuid)"], "escreve_em": ["public.activities"], "le_de": [], "pg_net": [{"via": "public.chamar_function", "edge_function": "agendada"}]},
            ],
            "gatilhos": [{"id": "public.deals.trg_log", "tabela": "public.deals", "nome": "trg_log", "origem": "aplicacao", "funcao_id": "public.registrar()"},
                         {"id": "storage.buckets.protege", "tabela": "storage.buckets", "nome": "protege", "origem": "plataforma", "funcao_id": "storage.x()"}],
            "storage": {"buckets": [{"id": "fotos"}]},
            "rotinas_pg_cron": {"rotinas": [{"jobname": "manda", "chama": "edge function agendada"}, {"jobname": "limpa", "chama": "public.registrar()"}]},
        }
        (r / "docs/banco/catalogo.json").write_text(json.dumps(cat), encoding="utf-8")
        s = config.Sistema(nome="t", titulo="T", repositorio=r, saida=r / "saida")
        inv = inventario.montar(s)
        o, ar = inv["objetos"], {(a["de"], a["para"], a["tipo"]) for a in inv["arestas"]}
        assert inv["banco"]["estado"] == "lido"
        assert o["tabela.deals"]["origem"] == "catalogo_do_banco" and o["funcao_banco.mover_negocio"]["origem"] == "catalogo_do_banco"
        assert "view.painel" in o and "tabela.painel" not in o and ("servidor.ola", "view.painel", "acessa_tabela") in ar
        assert "bucket.fotos" in o and ("servidor.ola", "bucket.fotos", "usa_bucket") in ar and "tabela.fotos" not in o
        assert ("gatilho.deals.trg_log", "funcao_banco.registrar", "dispara_funcao") in ar
        assert ("gatilho.deals.trg_log", "tabela.deals", "vigia_tabela") in ar
        assert ("funcao_banco.registrar", "funcao_banco.mover_negocio", "chama_funcao") in ar
        assert ("funcao_banco.registrar", "tabela.activities", "grava_tabela") in ar
        assert ("funcao_banco.registrar", "servidor.agendada", "chama_servidor_pelo_banco") in ar
        assert ("rotina.manda", "servidor.agendada", "agenda_servidor") in ar and ("rotina.limpa", "funcao_banco.registrar", "agenda_funcao") in ar
        assert o["gatilho_plataforma.storage.buckets.protege"]["tipo"] == "gatilho_plataforma"
        avisos = {(a["tipo"], a["alvo"]) for a in inv["avisos"]}
        assert ("funcao_chamada_so_pelo_banco", "servidor.agendada") in avisos
        assert ("funcao_sem_chamador_no_codigo_nem_no_banco", "servidor.ola") in avisos
        assert all(a["prova"].startswith("catalogo:") or ":" in a["prova"] for a in inv["arestas"])
        pasta = inventario.gravar(inv, s)
        cob = cobertura.medir(pasta, s.tipos_com_ia)
        assert cob["esperando_banco"] == 0 and cob["por_que_nao_fecha"] == ["faltam fichas"]
    print("teste_banco: ok")


if __name__ == "__main__":
    main()
