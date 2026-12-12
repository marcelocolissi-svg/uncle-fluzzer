"""Teste do auditor e do rastreador com clientes falsos da API (sem rede, sem gasto)."""

import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from uncle import config, heranca, inventario, precos, rastreador  # noqa: E402
from uncle.auditor import Auditor, ficha_numerada, pendentes, sha_ficha  # noqa: E402
from uncle.cartografo import Cartografo, alvos_com_ia, chave_objeto  # noqa: E402
from uncle.servidor import Estado  # noqa: E402
from teste_cartografo import Falso, repo_sintetico  # noqa: E402


class AuditorFalso:
    """Confirma o estado, corrige a primeira afirmação, chama de falso o primeiro 'dispara' e esquece um item de propósito."""
    def __init__(self):
        self.pedidos, self.lotes = 0, {}

    def _resp(self, params):
        texto = params["messages"][0]["content"]
        assert "# Ficha a auditar" in texto and "[afirmacoes 0]" in texto and "[dispara 0]" in texto
        oid = texto.split("ID: ", 1)[1].split("\n", 1)[0]
        prova = texto.split("prova: ", 1)[1].split("\n", 1)[0].strip()
        r = {"estado": {"veredito": "confirmado", "valor_correto": "ligado", "motivo": "é chamado", "prova": prova},
             "itens": [{"secao": "afirmacoes", "indice": 0, "veredito": "corrigido", "correcao": "existe e lê contatos", "prova": prova}],
             "faltou": []}
        if oid != "servidor.tchau":
            r["itens"].append({"secao": "dispara", "indice": 0, "veredito": "falso", "correcao": "não lê nada", "prova": prova})
        return {"content": [{"type": "text", "text": json.dumps(r)}], "stop_reason": "end_turn",
                "usage": {"input_tokens": 2000, "output_tokens": 300}}

    def mensagem(self, params):
        self.pedidos += 1
        return self._resp(params)

    def criar_lote(self, pedidos):
        self.lotes["a1"] = pedidos
        return {"id": "a1", "processing_status": "in_progress"}

    def ver_lote(self, i):
        return {"processing_status": "ended", "results_url": "u", "request_counts": {"succeeded": len(self.lotes[i])}}

    def resultados_lote(self, url):
        return [{"custom_id": p["custom_id"], "result": {"type": "succeeded", "message": self._resp(p["params"])}} for p in self.lotes["a1"]]


class RastreadorFalso:
    """Lê um arquivo, busca um texto, abre uma ficha e entrega; confere o cache de prompt e as ferramentas."""
    def __init__(self, arquivo):
        self.arquivo, self.passo, self.pedidos = arquivo, 0, []

    def mensagem(self, params):
        self.pedidos.append(params)
        assert params["system"][0]["cache_control"] == {"type": "ephemeral"}
        ultimo = params["messages"][-1]["content"][-1]
        assert ultimo.get("cache_control") == {"type": "ephemeral"}
        marcas = sum(1 for m in params["messages"] for b in m["content"] if "cache_control" in b)
        assert marcas == 1, marcas
        self.passo += 1
        uso = {"input_tokens": 300, "output_tokens": 100, "cache_creation_input_tokens": 1000, "cache_read_input_tokens": 2000 * (self.passo - 1)}
        if self.passo == 1:
            c = [{"type": "tool_use", "id": "t1", "name": "ler_arquivo", "input": {"caminho": self.arquivo, "de": 1, "ate": 5}},
                 {"type": "tool_use", "id": "t2", "name": "buscar", "input": {"texto": "contacts"}}]
        elif self.passo == 2:
            res = params["messages"][-1]["content"]
            assert "    2| await admin.from" in res[0]["content"], res[0]["content"]
            assert "ola/index.ts:2" in res[1]["content"], res[1]["content"]
            c = [{"type": "tool_use", "id": "t3", "name": "ficha", "input": {"id": "servidor.ola"}},
                 {"type": "tool_use", "id": "t4", "name": "ler_arquivo", "input": {"caminho": "../../etc/passwd"}}]
        else:
            res = params["messages"][-1]["content"]
            assert '"auditoria"' in res[0]["content"] and "não encontrado" in res[1]["content"]
            rel = {"resumo": "a tela chama ola, que lê contatos", "duvidas": [],
                   "passos": [{"ordem": 1, "peca": "tela.pages/Inicio.tsx", "o_que_acontece": "chama ola", "prova": "src/pages/Inicio.tsx:1"},
                              {"ordem": 2, "peca": "servidor.ola", "o_que_acontece": "lê contatos", "prova": f"{self.arquivo}:2"}],
                   "pontos_de_falha": [{"onde": "servidor.ola", "o_que": "erro do select ignorado", "efeito_no_lead": "nenhum aviso",
                                        "prova": f"{self.arquivo}:2", "rotulo": "inferencia"}],
                   "divergencias_com_fichas": [{"peca": "servidor.ola", "a_ficha_diz": "x", "o_codigo_mostra": "y", "prova": "nao/existe.ts:3"}]}
            c = [{"type": "tool_use", "id": "t5", "name": "entregar_relatorio", "input": rel}]
        return {"content": c, "stop_reason": "tool_use", "usage": uso}


def main() -> None:
    with tempfile.TemporaryDirectory() as d:
        r = Path(d)
        repo_sintetico(r)
        s = config.Sistema(nome="t", titulo="T", repositorio=r, saida=r / "saida")
        inv = inventario.montar(s)
        pasta = inventario.gravar(inv, s)
        ids = alvos_com_ia(inv, s.tipos_com_ia)
        c = Cartografo(pasta, r, "T", Falso(inv))
        c.iniciar(ids, "claude-sonnet-5-5", "direto", 1.0)
        c.rodar_direto(ids, "claude-sonnet-5-5", 1.0, paralelo=2)
        assert c.estado["feitos"] == 4

        fx = json.loads((pasta / "fichas" / f"{chave_objeto('servidor.ola')}.json").read_text(encoding="utf-8"))
        num = ficha_numerada(fx["ficha"])
        assert "[afirmacoes 0] texto: existe | rotulo: fato" in num and "[dispara 0]" in num
        assert sorted(pendentes(pasta)) == sorted(ids)
        # partes: back-end e front-end separam todas as pendentes, sem sobra e sem repetição
        from uncle.auditor import da_parte
        tipo = lambda i: inv["objetos"][i]["tipo"]  # noqa: E731
        be = Estado.ids_auditoria(pasta, inv, None, "backend")
        fe = Estado.ids_auditoria(pasta, inv, None, "frontend")
        assert sorted(be + fe) == sorted(ids) and not set(be) & set(fe) and be and fe, (be, fe)
        assert all(tipo(i) in ("servidor", "compartilhado", "funcao_banco", "gatilho", "rotina", "tabela") for i in be)
        assert da_parte("servidor", "backend") and da_parte("hook", "frontend") and da_parte("hook", None)
        assert Estado.ids_auditoria(pasta, inv, 1, "frontend") == fe[:1] or len(Estado.ids_auditoria(pasta, inv, 1, "frontend")) == 1

        # direto metade, lote o resto
        falso = AuditorFalso()
        a = Auditor(pasta, r, "T", falso)
        a.iniciar(ids[:2], "claude-sonnet-5-5", "direto", 1.0)
        a.rodar_direto(ids[:2], "claude-sonnet-5-5", 1.0, paralelo=2)
        assert a.estado["feitos"] == 2 and a.estado["situacao"] == "concluido", a.estado
        a2 = Auditor(pasta, r, "T", falso)
        a2.iniciar(ids[2:], "claude-haiku-5-5", "lote", 1.0)
        a2.enviar_lote(ids[2:], "claude-haiku-5-5")
        a2.acompanhar_lote(cada=0)
        assert a2.estado["feitos"] == 2 and pendentes(pasta) == []
        assert (pasta / "auditor.json").exists() and (pasta / "cartografo.json").exists()

        aud = json.loads((pasta / "auditorias" / f"{chave_objeto('servidor.tchau')}.json").read_text(encoding="utf-8"))
        assert aud["ficha_sha"] == sha_ficha(json.loads((pasta / "fichas" / f"{chave_objeto('servidor.tchau')}.json").read_text(encoding="utf-8"))["ficha"])
        assert aud["resumo"]["corrigido"] == 1 and aud["resumo"]["nao_julgados"] == ["dispara 0"] and aud["resumo"]["divergencias"] == 1
        assert aud["conferencia_mecanica"]["ok"], aud["conferencia_mecanica"]

        resumo = Estado.auditoria(pasta)
        assert resumo["auditadas"] == 4 and resumo["vereditos"]["falso"] == 3 and resumo["vereditos"]["corrigido"] == 4
        assert resumo["divergencias"][0]["veredito"] == "falso" and resumo["divergencias"][0]["original"] in ("tabela.nao_existe", "externo:Zernio")

        # ficha refeita: a auditoria antiga deixa de valer e a ficha volta a ficar pendente
        f = pasta / "fichas" / f"{chave_objeto('servidor.tchau')}.json"
        x = json.loads(f.read_text(encoding="utf-8")); x["ficha"]["faz"] = "outra coisa"; f.write_text(json.dumps(x), encoding="utf-8")
        assert pendentes(pasta) == ["servidor.tchau"]
        assert Estado.auditoria(pasta)["desatualizadas"] == 1

        # herança: rodada nova idêntica herda fichas e auditorias válidas
        pasta2 = pasta.parent / (pasta.name + "b")
        pasta2.mkdir()
        (pasta2 / "inventario.json").write_text((pasta / "inventario.json").read_text(encoding="utf-8"), encoding="utf-8")
        h = heranca.herdar(pasta2, pasta, r, "T", s.tipos_com_ia)
        assert h["herdadas"] == 4 and h["auditorias_herdadas"] == 3, h

        # custo com cache: escrita 1,25x, leitura 0,1x
        uso = {"input_tokens": 1000, "output_tokens": 0, "cache_creation_input_tokens": 1000, "cache_read_input_tokens": 10000}
        assert abs(precos.custo_uso("claude-sonnet-5-5", uso, False) - (1000 * 2 + 1000 * 2 * 1.25 + 10000 * 2 * 0.1) / 1e6) < 1e-12

        # rastreador
        arq = "supabase/functions/ola/index.ts"
        rf = RastreadorFalso(arq)
        ra = rastreador.Rastreador(pasta, r, "T", rf)
        fl = [{"id": "teste", "titulo": "Teste", "pergunta": "Da tela ao banco.", "inicio": ["tela.pages/Inicio.tsx"]}]
        ra.rodar(fl, "claude-sonnet-5-5", 5.0)
        assert ra.estado["feitos"] == 1 and ra.estado["situacao"] == "concluido", ra.estado
        rel = json.loads((pasta / "fluxos" / "teste.json").read_text(encoding="utf-8"))
        assert rel["passos_usados"] == 3 and len(rel["ferramentas_usadas"]) == 4
        assert rel["conferencia_mecanica"]["provas_ruins"] == ["nao/existe.ts:3"]
        # reconferir não muda nada quando a regra não mudou, e aceita várias provas no mesmo campo
        from uncle.reconferir import reconferir
        assert reconferir(pasta, r)["mudaram"]["fluxos"] == 0
        rel["relatorio"]["passos"][0]["prova"] = "src/pages/Inicio.tsx:1, supabase/functions/ola/index.ts:1-2"
        rel["conferencia_mecanica"]["provas_ruins"].append(rel["relatorio"]["passos"][0]["prova"])
        (pasta / "fluxos" / "teste.json").write_text(json.dumps(rel), encoding="utf-8")
        assert reconferir(pasta, r)["mudaram"]["fluxos"] == 1
        assert json.loads((pasta / "fluxos" / "teste.json").read_text(encoding="utf-8"))["conferencia_mecanica"]["provas_ruins"] == ["nao/existe.ts:3"]
        assert rel["custo_usd"] > 0 and abs(rel["custo_usd"] - ra.estado["custo_usd"]) < 1e-9
        # teto zero: não chama a API
        rz = rastreador.Rastreador(pasta, r, "T", RastreadorFalso(arq))
        rz.rodar(fl, "claude-sonnet-5-5", 0.0)
        assert rz.cliente.pedidos == [] and rz.estado["falhas"] == 1
        # perto do limite de passos, o rastreador obriga a entrega
        class Teimoso(RastreadorFalso):
            def mensagem(self, params):
                self.pedidos.append(params)
                if params.get("tool_choice"):
                    return {"content": [{"type": "tool_use", "id": "z", "name": "entregar_relatorio", "input": {
                        "resumo": "parcial", "passos": [], "pontos_de_falha": [], "divergencias_com_fichas": [], "duvidas": ["acabaram os passos"]}}],
                        "usage": {"input_tokens": 10, "output_tokens": 10}}
                return {"content": [{"type": "tool_use", "id": f"b{len(self.pedidos)}", "name": "buscar", "input": {"texto": "x"}}],
                        "usage": {"input_tokens": 10, "output_tokens": 10}}
        rt = rastreador.Rastreador(pasta, r, "T", Teimoso(arq))
        rt.rodar(fl, "claude-haiku-5-5", 5.0)
        assert rt.estado["feitos"] == 1 and len(rt.cliente.pedidos) == rastreador.MAX_PASSOS - 2
        assert rastreador.estimar(fl)["por_modelo"]["claude-sonnet-5-5"]["baixo"] > 0
    print("ok: auditor direto e em lote, vereditos, auditoria desatualizada, herança, cache e rastreador")


if __name__ == "__main__":
    main()
