"""Teste das visões (0.3.0): fluxo em BPMN 2.0, mapa mental, vizinhança com origens e trecho de código, sem IA.

Usa o repositório sintético da conferência de uso e um relatório de rastreador escrito à mão, com peça em texto
livre ("servidor.conector (registro)", caminho de arquivo, texto sem objeto), falhas presas pelas linhas e uma solta.
Também sobe o servidor do painel numa porta livre e confere as rotas novas e a /api/fluxo (que não achava o arquivo)."""

import json
import sys
import tempfile
import threading
import urllib.request
import xml.etree.ElementTree as ET
from http.server import ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from uncle import config, inventario, rastreador, uso, visoes  # noqa: E402
from teste_uso import ARQUIVOS, FICHAS, gravar_ficha  # noqa: E402

RELATORIO = {
    "id": "teste", "titulo": "Da tela ao adaptador", "pergunta": "Siga do clique ao adaptador.", "modelo": "claude-sonnet-5-5",
    "escrito_em": "2026-12-12T18:00:00+00:00", "passos_usados": 5, "ferramentas_usadas": [], "custo_usd": 0.5,
    "conferencia_mecanica": {"provas": 5, "provas_ruins": [], "ok": True},
    "relatorio": {
        "resumo": "A tela usa o hook, o hook lê a tabela e o servidor chama o adaptador.",
        "passos": [
            {"ordem": 1, "peca": "tela.pages/Pagina.tsx", "o_que_acontece": "A página chama o hook. Depois desenha.", "prova": "src/pages/Pagina.tsx:3"},
            {"ordem": 2, "peca": "src/hooks/useDados.ts (useDados)", "o_que_acontece": "O hook lê contatos.", "prova": "src/hooks/useDados.ts:2"},
            {"ordem": 3, "peca": "servidor.conector (registro)", "o_que_acontece": "A função pega o adaptador.", "prova": "conector/index.ts:2"},
            {"ordem": 4, "peca": "resolução do adaptador", "o_que_acontece": "O índice devolve o adaptador do mapa.", "prova": "supabase/functions/_shared/crm/index.ts:2-3"},
        ],
        "pontos_de_falha": [
            {"onde": "src/hooks/useDados.ts:2", "o_que": "Erro da consulta não é tratado.", "efeito_no_lead": "Nada aparece.", "prova": "src/hooks/useDados.ts:2", "rotulo": "fato"},
            {"onde": "supabase/functions/_shared/crm/index.ts:3 e :2", "o_que": "Chave errada devolve undefined.", "efeito_no_lead": "Sem envio.", "prova": "supabase/functions/_shared/crm/index.ts:3", "rotulo": "inferencia"},
            {"onde": "rotina que ninguém viu", "o_que": "Nada agenda a reconciliação.", "efeito_no_lead": "Atraso.", "prova": "catalogo:rotina.nao_existe", "rotulo": "inferencia"},
        ],
        "divergencias_com_fichas": [], "duvidas": ["Não li o adaptador."],
    },
}


def main() -> None:
    # provas em texto livre
    existe = lambda c: c in {"supabase/functions/x/index.ts", "src/a.ts"}  # noqa: E731
    assert visoes.localizar("x/index.ts:191-215, 287-331 (obs) e src/a.ts:4; :9", existe) == [
        ("supabase/functions/x/index.ts", 191, 215), ("supabase/functions/x/index.ts", 287, 331), ("src/a.ts", 4, 4), ("src/a.ts", 9, 9)]
    assert visoes._quebrar("um dois três quatro cinco seis sete oito nove dez onze doze treze", 12, 2) == ["um dois três", "quatro…"]

    with tempfile.TemporaryDirectory() as d:
        r = Path(d)
        for rel, txt in ARQUIVOS.items():
            (r / rel).parent.mkdir(parents=True, exist_ok=True)
            (r / rel).write_text(txt, encoding="utf-8")
        s = config.Sistema(nome="t", titulo="Sistema T", repositorio=r, saida=r / "saida")
        pasta = inventario.gravar(inventario.montar(s), s)
        for oid, e in FICHAS.items():
            gravar_ficha(pasta, oid, *e)
        uso.conferir(pasta, r)
        (pasta / "fluxos").mkdir()
        (pasta / "fluxos" / "teste.json").write_text(json.dumps(RELATORIO, ensure_ascii=False), encoding="utf-8")

        rd = visoes.Rodada(pasta, r)
        assert rd.tem_uso and rd.estados["componente.components/SoImportado.tsx"] == ("sem_uso", "uso")
        assert rd.peca_id({"peca": "servidor.conector (registro)"}) == "servidor.conector"
        assert rd.peca_id({"peca": "src/hooks/useDados.ts (useDados)"}) == "hook.hooks/useDados.ts"
        assert rd.peca_id({"peca": "resolução do adaptador", "prova": "supabase/functions/_shared/crm/index.ts:2"}) == "compartilhado.crm/index.ts"
        assert rd.peca_id({"peca": "nada", "prova": "nada"}) is None

        m = visoes.modelo_fluxo(rd, "teste")
        assert [x["id"] for x in m["raias"]] == ["tela.pages/Pagina.tsx", "hook.hooks/useDados.ts", "servidor.conector", "compartilhado.crm/index.ts"]
        assert [t["raia"] for t in m["tarefas"]] == [0, 1, 2, 3] and m["tarefas"][2]["papel"] == "registro"
        assert m["tarefas"][0]["titulo"] == "A página chama o hook." and m["tarefas"][2]["locais"] == [["supabase/functions/conector/index.ts", 2, 2]] or \
            m["tarefas"][2]["locais"] == [("supabase/functions/conector/index.ts", 2, 2)]
        assert [f["passo"] for f in m["falhas"]] == [2, 4, None] and m["falhas_soltas"] == [2]
        assert m["tarefas"][1]["falhas"] == [0] and m["tarefas"][3]["falhas"] == [1]
        assert any(a["id"] == "tabela.contatos" for a in m["tarefas"][1]["aciona"])  # o hook aciona a tabela
        assert visoes.modelo_fluxo(rd, "nao-existe") == {"erro": "fluxo ainda não rastreado"}

        # BPMN 2.0 bem formado, com raias, tarefas, eventos de erro e o desenho de cada elemento
        x = visoes.bpmn_xml(m)
        raiz = ET.fromstring(x.encode())
        ns = {"bpmn": "http://www.omg.org/spec/BPMN/20100524/MODEL", "bpmndi": "http://www.omg.org/spec/BPMN/20100524/DI"}
        proc = raiz.find("bpmn:process", ns)
        assert len(proc.findall("bpmn:task", ns)) == 4 and len(proc.findall("bpmn:sequenceFlow", ns)) == 5
        assert len(proc.findall("bpmn:boundaryEvent", ns)) == 2 and len(proc.findall("bpmn:textAnnotation", ns)) == 3
        assert len(proc.find("bpmn:laneSet", ns).findall("bpmn:lane", ns)) == 4
        ids = {e.get("id") for e in proc.iter() if e.get("id")}
        desenhados = {e.get("bpmnElement") for e in raiz.iter("{http://www.omg.org/spec/BPMN/20100524/DI}BPMNShape")} | \
                     {e.get("bpmnElement") for e in raiz.iter("{http://www.omg.org/spec/BPMN/20100524/DI}BPMNEdge")}
        faltam = {i for i in ids if not i.startswith(("Raias", "erro_", "Processo_"))} - desenhados
        assert not faltam, faltam
        assert raiz.find("bpmn:process/bpmn:boundaryEvent", ns).get("attachedToRef") == "passo_2"

        # mapa mental: camadas, testes e migrações fora, contagem das peças com falha
        sm = visoes.modelo_sistema(rd, "Sistema T")
        camadas = {c["nome"]: c for c in sm["filhos"]}
        assert "Telas" in camadas and "Componentes" in camadas and sm["fora_do_mapa"].get("teste") == 1
        assert camadas["Hooks e contextos"]["contagem"]["com_falha"] == 1
        no_hook = next(n for n in camadas["Hooks e contextos"]["filhos"] if n["id"] == "hook.hooks/useDados.ts")
        assert no_hook["falhas"] == 1 and no_hook["estado"] == "ligado"

        # vizinhança e origens
        v = visoes.vizinhanca(rd, "componente.components/Usado.tsx")
        assert [n["id"] for n in v["entra"]] == ["frente_outro.App.tsx"] and v["entra"][0]["aciona"]
        assert v["origens"] == [{"caminho": ["frente_outro.main.tsx", "frente_outro.App.tsx", "componente.components/Usado.tsx"],
                                 "origem": "entrada da frente (o navegador abre o app)"}]
        vt = visoes.vizinhanca(rd, "componente.components/Tipos.tsx")
        assert vt["entra"][0]["uso"] == "so_tipo" and not vt["entra"][0]["aciona"]
        assert vt["origens"][0]["origem"].startswith("nada")  # só importado como tipo: nada o aciona
        va = visoes.vizinhanca(rd, "compartilhado.crm/a.ts")
        assert va["origens"][0]["caminho"] == ["servidor.conector", "compartilhado.crm/index.ts", "compartilhado.crm/a.ts"]
        vc = visoes.vizinhanca(rd, "tabela.contatos")
        assert vc["origens"][0]["caminho"][0] == "frente_outro.main.tsx" and vc["origens"][0]["caminho"][-2:] == ["hook.hooks/useDados.ts", "tabela.contatos"]
        assert visoes.vizinhanca(rd, "nada.x") == {"erro": "objeto não existe nesta rodada"}

        # trecho: só arquivo do inventário, faixa marcada, arquivo que mudou avisado
        t = visoes.trecho(r, rd.inv, "src/App.tsx", 18, 18, 2)
        assert t["de"] == 16 and t["ate"] == 20 and t["linhas"][2] == [18, "      <Usado />"] and not t["mudou"]
        assert visoes.trecho(r, rd.inv, "../fora.txt", 1, 1)["erro"]
        (r / "src/App.tsx").write_text(ARQUIVOS["src/App.tsx"] + "// mudou\n", encoding="utf-8")
        assert visoes.trecho(r, rd.inv, "src/App.tsx", 1, 1)["mudou"]
        (r / "src/App.tsx").write_text(ARQUIVOS["src/App.tsx"], encoding="utf-8")

        # rotas do painel
        from uncle import servidor
        original, fluxos = config.carregar, rastreador.fluxos_do_sistema
        config.carregar = lambda nome, *x, **k: s
        rastreador.fluxos_do_sistema = lambda sistema: []
        try:
            est = servidor.Estado("t")
            srv = ThreadingHTTPServer(("127.0.0.1", 0), servidor._handler(est))
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            base = f"http://127.0.0.1:{srv.server_address[1]}"
            pega = lambda c: json.loads(urllib.request.urlopen(base + c, timeout=10).read())  # noqa: E731
            assert pega("/api/fluxo?id=teste")["relatorio"]["resumo"].startswith("A tela")
            assert pega("/api/visao/fluxos") == [{"id": "teste", "titulo": "Da tela ao adaptador", "falhas": 3, "passos": 4}]
            mf = pega("/api/visao/fluxo?id=teste")
            assert mf["medidas"]["col"] == visoes.COL and len(mf["tarefas"]) == 4
            resp = urllib.request.urlopen(base + "/api/visao/fluxo.bpmn?id=teste", timeout=10)
            assert "attachment" in resp.headers["content-disposition"] and ET.fromstring(resp.read()) is not None
            assert pega("/api/visao/sistema")["nome"] == "Sistema T"
            assert pega("/api/visao/peca?id=tabela.contatos")["no"]["estado"] == "ligado"
            assert pega("/api/trecho?arquivo=src/App.tsx&ini=18&fim=18")["linhas"]
            for caminho in ("/api/trecho?arquivo=../../etc/passwd&ini=1", "/api/visao/fluxo?id=../x", "/api/visao/peca?id=x"):
                try:
                    urllib.request.urlopen(base + caminho, timeout=10)
                    raise AssertionError(caminho)
                except urllib.error.HTTPError as e:
                    assert e.code == 404, (caminho, e.code)
            srv.shutdown()
        finally:
            config.carregar, rastreador.fluxos_do_sistema = original, fluxos
    print("ok: visões (BPMN 2.0, mapa mental, vizinhança, origens, trecho e rotas do painel)")


if __name__ == "__main__":
    main()
