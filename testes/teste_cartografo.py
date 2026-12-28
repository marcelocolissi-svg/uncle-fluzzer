"""Teste do cartógrafo e da cobertura com um cliente falso da API (sem rede, sem gasto)."""

import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from uncle import cobertura, config, inventario  # noqa: E402
from uncle.cartografo import Cartografo, alvos_com_ia, chave_objeto, contexto, estimar  # noqa: E402


def ficha(oid, prova, alvo="tabela.contacts"):
    return {"faz": f"Faz algo em {oid}.", "estado": {"valor": "ligado", "motivo": "é chamado", "prova": prova},
            "dispara": [{"alvo": alvo, "como": "lê", "prova": prova}], "e_disparado_por": [],
            "riscos": [], "afirmacoes": [{"texto": "existe", "prova": prova, "rotulo": "fato"}], "duvidas": []}


class Falso:
    """Responde como a API: prova boa para quase todos e uma prova ruim de propósito."""
    def __init__(self, inv):
        self.inv, self.lotes, self.pedidos = inv, {}, 0

    def _resp(self, params):
        texto = params["messages"][0]["content"]
        oid = texto.split("ID: ", 1)[1].split("\n", 1)[0]
        arq = self.inv["objetos"][oid]["arquivos"][0]["caminho"]
        prova = "nao/existe.ts:9" if oid == "servidor.ola" else f"{arq}:1"
        alvo = "tabela.nao_existe" if oid == "servidor.ola" else "externo:Zernio"
        assert params["output_config"]["format"]["type"] == "json_schema"
        return {"content": [{"type": "text", "text": json.dumps(ficha(oid, prova, alvo))}], "stop_reason": "end_turn",
                "usage": {"input_tokens": 1000, "output_tokens": 200}}

    def mensagem(self, params):
        self.pedidos += 1
        return self._resp(params)

    def criar_lote(self, pedidos):
        self.lotes["l1"] = pedidos
        return {"id": "l1", "processing_status": "in_progress"}

    def ver_lote(self, i):
        return {"processing_status": "ended", "results_url": "u", "request_counts": {"succeeded": len(self.lotes[i])}}

    def resultados_lote(self, url):
        return [{"custom_id": p["custom_id"], "result": {"type": "succeeded", "message": self._resp(p["params"])}} for p in self.lotes["l1"]]


def repo_sintetico(r: Path):
    (r / "supabase/functions/_shared").mkdir(parents=True)
    (r / "supabase/functions/ola").mkdir()
    (r / "supabase/functions/tchau").mkdir()
    (r / "supabase/functions/_shared/util.ts").write_text('export const x = 1;\n')
    (r / "supabase/functions/ola/index.ts").write_text('import { x } from "../_shared/util.ts";\nawait admin.from("contacts").select("*");\n')
    (r / "supabase/functions/tchau/index.ts").write_text('export default 1;\n')
    (r / "src/pages").mkdir(parents=True)
    (r / "src/pages/Inicio.tsx").write_text('supabase.functions.invoke("ola");\n')
    (r / "src/pages/Inicio.test.tsx").write_text('test("x", () => {});\n')
    (r / "src/integrations/supabase").mkdir(parents=True)
    (r / "src/integrations/supabase/types.ts").write_text('export type X = 1;\n')


def main() -> None:
    with tempfile.TemporaryDirectory() as d:
        r = Path(d)
        repo_sintetico(r)
        s = config.Sistema(nome="t", titulo="T", repositorio=r, saida=r / "saida")
        inv = inventario.montar(s)
        pasta = inventario.gravar(inv, s)
        ids = alvos_com_ia(inv, s.tipos_com_ia)
        assert set(ids) == {"servidor.ola", "servidor.tchau", "compartilhado.util.ts", "tela.pages/Inicio.tsx"}, ids
        ctx = contexto("servidor.ola", inv, r, "T")
        assert "    2| await admin.from(\"contacts\")" in ctx and "tela.pages/Inicio.tsx" in ctx
        e = estimar(inv, r, "T", s.tipos_com_ia)
        assert e["objetos"] == 4 and e["por_modelo"]["claude-sonnet-5-5"]["lote"] > 0

        cob0 = cobertura.medir(pasta, s.tipos_com_ia)
        assert cob0["obrigatorios"] == 4 and cob0["com_ficha"] == 0 and not cob0["fecha"]

        # direto, metade
        falso = Falso(inv)
        c = Cartografo(pasta, r, "T", falso)
        c.iniciar(ids[:2], "claude-sonnet-5-5", "direto", 1.0)
        c.rodar_direto(ids[:2], "claude-sonnet-5-5", 1.0, paralelo=2)
        assert c.estado["feitos"] == 2 and c.estado["situacao"] == "concluido"
        # lote, o resto
        c2 = Cartografo(pasta, r, "T", falso)
        c2.iniciar(ids[2:], "claude-haiku-5-5", "lote", 1.0)
        c2.enviar_lote(ids[2:], "claude-haiku-5-5")
        c2.acompanhar_lote(cada=0)
        assert c2.estado["feitos"] == 2 and c2.estado["situacao"] == "concluido"
        assert abs(c2.estado["custo_usd"] - 2 * (1000 * 0.10 + 200 * 0.50) / 1e6 * 0.5) < 1e-9

        ruim = json.loads((pasta / "fichas" / f"{chave_objeto('servidor.ola')}.json").read_text(encoding="utf-8"))
        assert ruim["conferencia_mecanica"]["provas_ruins"] == ["nao/existe.ts:9"]
        assert ruim["conferencia_mecanica"]["ids_desconhecidos"] == ["tabela.nao_existe"]
        boa = json.loads((pasta / "fichas" / f"{chave_objeto('servidor.tchau')}.json").read_text(encoding="utf-8"))
        assert boa["conferencia_mecanica"]["ok"], boa["conferencia_mecanica"]

        cob = cobertura.medir(pasta, s.tipos_com_ia)
        assert cob["com_ficha"] == 4 and cob["percentual"] == 100.0 and cob["prova_ruim"] == 1
        assert cob["por_tipo"]["teste"]["mecanica"] == 1
        assert not cob["fecha"] and "foto do banco ausente" in cob["por_que_nao_fecha"]

        # resposta cortada: vira falha, mas o uso entra no custo
        class Cortador(Falso):
            def mensagem(self, params):
                return {"content": [{"type": "text", "text": "{"}], "stop_reason": "max_tokens", "usage": {"input_tokens": 500, "output_tokens": 16000}}
        import shutil
        shutil.rmtree(pasta / "fichas")
        c4 = Cartografo(pasta, r, "T", Cortador(inv))
        c4.iniciar(ids[:1], "claude-sonnet-5-5", "direto", 5.0)
        c4.rodar_direto(ids[:1], "claude-sonnet-5-5", 5.0)
        assert c4.estado["falhas"] == 1 and c4.estado["tokens_saida"] == 16000 and c4.estado["custo_usd"] > 0.16

        # teto: com teto zero o direto não gasta nada
        c3 = Cartografo(pasta, r, "T", Falso(inv))
        c3.iniciar(ids, "claude-sonnet-5-5", "direto", 0.0)
        c3.rodar_direto(ids, "claude-sonnet-5-5", 0.0)
        assert c3.cliente.pedidos == 0 and c3.estado["situacao"] == "parado"
    print("ok: cartógrafo direto e em lote, conferência das provas, cobertura e teto")


if __name__ == "__main__":
    main()
