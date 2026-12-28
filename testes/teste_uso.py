"""Teste da conferência de uso (0.2.5): sem IA, sem rede, num repositório sintético pequeno.

Cobre os casos que apareceram no Trilo: desenho no JSX, chamada de hook, namespace, valor num objeto, import só de
tipo, import sem uso, nome só em comentário, em texto entre aspas e em texto do JSX, template com dois ${} colados,
comparação com <, rota com lazy, entrada com import(), reexportação, peça usada só por peça sem uso, só pelos testes,
adaptador registrado num mapa e usado por uma função do servidor ligada, e função do servidor de estado desconhecido."""

import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from uncle import auditor, config, inventario, rastreador, uso  # noqa: E402
from uncle.cartografo import chave_objeto  # noqa: E402
from uncle.servidor import Estado  # noqa: E402

ARQUIVOS = {
    "src/main.tsx": '''import { createRoot } from "react-dom/client";
void import("./App.tsx").then(({ default: App }) => {
  createRoot(document.getElementById("root")!).render(<App />);
});
''',
    "src/App.tsx": '''import { lazy } from "react";
import { Usado } from "@/components/Usado";
import { SoImportado } from "@/components/SoImportado";
import type { Tipo } from "@/components/Tipos";
import * as Util from "@/lib/util";
import { itens } from "@/lib/menu";
import { FUNDO } from "@/lib/barril";
import { LIMITE } from "@/lib/limite";
const Pagina = lazy(() => import("./pages/Pagina"));
// <SoImportado /> num comentário não conta
const texto = "<SoImportado />";
export default function App() {
  const t: Tipo | null = null;
  const s = `${FUNDO}${t}`;
  return (
    <div>
      <p>Usar SoImportado aqui</p>
      <Usado />
      {Util.formatar(s)}
      <Pagina />
      {itens.length}{LIMITE}
    </div>
  );
}
''',
    "src/components/Usado.tsx": 'export function Usado() { return <span>ok</span>; }\n',
    "src/components/SoImportado.tsx": 'export function SoImportado() { return <span>nunca</span>; }\n',
    "src/components/Tipos.tsx": 'export type Tipo = string;\nexport function ComTipo() { return null; }\n',
    "src/components/Orfao.tsx": 'import { Morto } from "./Morto";\nexport function Orfao() { return <Morto />; }\n',
    "src/components/Morto.tsx": 'export function Morto() { return <b>morto</b>; }\n',
    "src/components/Icone.tsx": 'export function Icone() { return <i />; }\n',
    "src/components/SoTeste.tsx": 'export function SoTeste() { return null; }\n',
    "src/components/SoTeste.test.tsx": 'import { SoTeste } from "./SoTeste";\ntest("x", () => { SoTeste(); });\n',
    "src/lib/util.ts": 'export function formatar(s: string) { return s; }\n',
    "src/lib/menu.ts": 'import { Icone } from "@/components/Icone";\nexport const itens = [{ icone: Icone, nome: "a" }];\n',
    "src/lib/barril.ts": 'export * from "./fundo";\n',
    "src/lib/fundo.ts": 'export const FUNDO = 1;\n',
    "src/lib/limite.ts": 'import { MAXIMO } from "./maximo";\nexport const LIMITE = Date.now() < MAXIMO ? 1 : 2;\n',
    "src/lib/maximo.ts": 'export const MAXIMO = 10;\n',
    "src/pages/Pagina.tsx": '''import { useDados } from "@/hooks/useDados";
export default function Pagina() {
  const d = useDados();
  return d ? <span /> : null;
}
''',
    "src/hooks/useDados.ts": 'export function useDados() {\n  return supabase.from("contatos").select("*");\n}\n',
    "supabase/functions/_shared/crm/a.ts": 'export const a = { nome: "a" };\n',
    "supabase/functions/_shared/crm/index.ts": '''import { a } from "./a.ts";
const MAPA = { a };
export function pegar(k: string) { return (MAPA as Record<string, unknown>)[k]; }
''',
    "supabase/functions/conector/index.ts": 'import { pegar } from "../_shared/crm/index.ts";\nDeno.serve(() => new Response(String(pegar("a"))));\n',
    "supabase/functions/_shared/so_despachante.ts": 'export function x() { return 1; }\n',
    "supabase/functions/despachante/index.ts": 'import { x } from "../_shared/so_despachante.ts";\nDeno.serve(() => new Response(String(x())));\n',
}

# estado de cada ficha: (o que o cartógrafo disse, o que a auditoria deixou)
FICHAS = {
    "componente.components/Usado.tsx": ("ligado", "desconhecido"),
    "componente.components/SoImportado.tsx": ("ligado", "desconhecido"),
    "componente.components/Tipos.tsx": ("ligado", "desconhecido"),
    "componente.components/Orfao.tsx": ("desconhecido", "desconhecido"),
    "componente.components/Morto.tsx": ("ligado", "desconhecido"),
    "componente.components/Icone.tsx": ("ligado", "desconhecido"),
    "componente.components/SoTeste.tsx": ("ligado", "desconhecido"),
    "lib.lib/util.ts": ("ligado", "desconhecido"),
    "lib.lib/fundo.ts": ("ligado", "desconhecido"),
    "lib.lib/maximo.ts": ("ligado", "desconhecido"),
    "tela.pages/Pagina.tsx": ("ligado", "desconhecido"),
    "hook.hooks/useDados.ts": ("ligado", "ligado"),
    "tabela.contatos": ("ligado", "desconhecido"),
    "compartilhado.crm/a.ts": ("desconhecido", "desconhecido"),
    "compartilhado.so_despachante.ts": ("ligado", "desconhecido"),
    "servidor.conector": ("ligado", "ligado"),
    "servidor.despachante": ("desconhecido", "desconhecido"),
}


def gravar_ficha(pasta: Path, oid: str, estado_ficha: str, estado_final: str) -> None:
    ficha = {"faz": "x", "estado": {"valor": estado_ficha, "motivo": "m", "prova": "src/main.tsx:1"}, "dispara": [],
             "e_disparado_por": [], "riscos": [], "afirmacoes": [], "duvidas": []}
    (pasta / "fichas").mkdir(exist_ok=True)
    (pasta / "auditorias").mkdir(exist_ok=True)
    (pasta / "fichas" / f"{chave_objeto(oid)}.json").write_text(json.dumps(
        {"id": oid, "modelo": "m", "ficha": ficha, "conferencia_mecanica": {"provas": 1, "provas_ruins": [], "ids_desconhecidos": [], "ok": True},
         "contexto_sha": "x"}), encoding="utf-8")
    veredito = "confirmado" if estado_ficha == estado_final else "corrigido"
    au = {"estado": {"veredito": veredito, "valor_correto": estado_final, "motivo": "só o import", "prova": "src/main.tsx:1"},
          "itens": [], "faltou": []}
    (pasta / "auditorias" / f"{chave_objeto(oid)}.json").write_text(json.dumps(
        {"id": oid, "modelo": "m", "lote": None, "ficha_sha": auditor.sha_ficha(ficha),
         "conferencia_mecanica": {"provas": 1, "provas_ruins": [], "ok": True}, "resumo": auditor.resumo(au, ficha), "auditoria": au}),
        encoding="utf-8")


def main() -> None:
    # partes do leitor de código
    c = uso.classes('const a = "x // y"; // fim\nconst b = `t ${c} ${`d ${e}`}`;\nif (x < y / 2) z(/a"b/);')
    t = 'const a = "x // y"; // fim\nconst b = `t ${c} ${`d ${e}`}`;\nif (x < y / 2) z(/a"b/);'
    vis = "".join(ch if k == 0 else "_" for ch, k in zip(t, c))
    assert vis.split("\n")[0] == "const a = ________; ______", vis
    assert "${c}" in vis.split("\n")[1] and "${e}" in vis.split("\n")[1], vis
    assert vis.split("\n")[2] == "if (x < y / 2) z(_____);", vis
    assert uso._clausula_import(" Padrao, { a, b as c, type T } ") == (False, [("a", "a", False), ("b", "c", False), ("T", "T", True), ("default", "Padrao", False)], None)
    assert uso._clausula_import(" type { T } ")[0] is True and uso._clausula_import(" * as NS ")[2] == "NS"
    assert uso._clausula_export(" * ") == (False, None, None) and uso._clausula_export(" { a as b } ")[1] == [("a", "b", False)]

    with tempfile.TemporaryDirectory() as d:
        r = Path(d)
        for rel, txt in ARQUIVOS.items():
            (r / rel).parent.mkdir(parents=True, exist_ok=True)
            # CRLF em metade dos arquivos: o clone do Windows não pode virar "arquivo mudou"
            (r / rel).write_bytes(txt.replace("\n", "\r\n").encode() if len(rel) % 2 else txt.encode())
        s = config.Sistema(nome="t", titulo="T", repositorio=r, saida=r / "saida")
        inv = inventario.montar(s)
        pasta = inventario.gravar(inv, s)
        for oid, e in FICHAS.items():
            if e:
                gravar_ficha(pasta, oid, *e)
        # o inventário leu com o fim de linha do disco; a conferência lê do mesmo jeito e aceita o outro
        for rel in ARQUIVOS:
            if len(rel) % 2:
                (r / rel).write_bytes(ARQUIVOS[rel].encode())

        res = uso.conferir(pasta, r)
        F = res["fichas"]
        assert res["arquivos_diferentes"] == [], res["arquivos_diferentes"]
        assert res["ligacoes"]["incerto"] == 0, res["ligacoes"]
        ok = lambda oid, estado, regra: (F[oid]["estado"], F[oid]["regra"]) == (estado, regra) or (_ for _ in ()).throw(AssertionError((oid, F[oid])))  # noqa: E731
        ok("componente.components/Usado.tsx", "ligado", "alcancado_pela_frente")
        assert F["componente.components/Usado.tsx"]["prova"] == "src/App.tsx:18", F["componente.components/Usado.tsx"]
        assert F["componente.components/Usado.tsx"]["caminho"] == ["frente_outro.main.tsx", "frente_outro.App.tsx", "componente.components/Usado.tsx"]
        ok("componente.components/SoImportado.tsx", "sem_uso", "importado_sem_uso")
        assert F["componente.components/SoImportado.tsx"]["prova"] == "src/App.tsx:3"
        ok("componente.components/Tipos.tsx", "sem_uso", "importado_sem_uso")
        ok("componente.components/Orfao.tsx", "sem_uso", "ninguem_importa")
        ok("componente.components/Morto.tsx", "sem_uso", "usado_so_por_pecas_sem_uso")
        ok("componente.components/Icone.tsx", "ligado", "alcancado_pela_frente")
        assert F["componente.components/Icone.tsx"]["prova"] == "src/lib/menu.ts:2"
        ok("componente.components/SoTeste.tsx", "sem_uso", "so_testes")
        ok("lib.lib/util.ts", "ligado", "alcancado_pela_frente")
        ok("lib.lib/fundo.ts", "ligado", "alcancado_pela_frente")
        assert F["lib.lib/fundo.ts"]["prova"] == "src/App.tsx:14" and "reexportação" in F["lib.lib/fundo.ts"]["motivo"], F["lib.lib/fundo.ts"]
        ok("lib.lib/maximo.ts", "ligado", "alcancado_pela_frente")
        ok("tela.pages/Pagina.tsx", "ligado", "alcancado_pela_frente")
        assert F["tela.pages/Pagina.tsx"]["prova"] == "src/App.tsx:20"
        ok("tabela.contatos", "ligado", "codigo_alcancado_pela_frente")
        assert F["tabela.contatos"]["prova"] == "src/hooks/useDados.ts:2"
        ok("compartilhado.crm/a.ts", "ligado", "alcancado_por_funcao_ligada")
        assert F["compartilhado.crm/a.ts"]["prova"] == "supabase/functions/_shared/crm/index.ts:2"
        ok("compartilhado.so_despachante.ts", "desconhecido", "funcao_de_estado_desconhecido")
        ok("servidor.despachante", "desconhecido", "fora_do_alcance")
        assert "hook.hooks/useDados.ts" not in F and "servidor.conector" not in F  # fora das desconhecidas
        assert res["resumo"]["desconhecidas"] == 15 and res["resumo"]["ligado"] == 8 and res["resumo"]["sem_uso"] == 5, res["resumo"]
        # toda prova da conferência aponta para arquivo e linha que existem
        from uncle.cartografo import prova_valida
        cache: dict = {}
        assert all(prova_valida(x["prova"], inv, r, cache) for x in F.values() if x["prova"]), [x["prova"] for x in F.values()]

        # painel: a divergência do estado resolvida sai da conta, e o mapa mostra o estado que vale
        a = Estado.auditoria(pasta)
        assert a["resolvidas_pela_conferencia_de_uso"] == 11 and a["estados_divergentes"] == 1, a  # 1: so_despachante
        assert a["divergencias"][0]["id"] == "compartilhado.so_despachante.ts" and not a["divergencias"][0]["resolvida"]
        assert all(x["resolvida"] for x in a["divergencias"][1:])
        original, fluxos = config.carregar, rastreador.fluxos_do_sistema
        config.carregar = lambda nome, *x, **k: s
        rastreador.fluxos_do_sistema = lambda sistema: []
        try:
            est = Estado("t")
            ob = {o["id"]: o for o in est.objetos(pasta.name)}
            assert ob["componente.components/Usado.tsx"]["estado"] == "ligado" and ob["componente.components/Usado.tsx"]["estado_fonte"] == "uso"
            assert ob["componente.components/SoImportado.tsx"]["estado"] == "sem_uso" and ob["componente.components/SoImportado.tsx"]["divergencias"] == 0
            assert ob["compartilhado.so_despachante.ts"]["estado"] == "desconhecido" and ob["compartilhado.so_despachante.ts"]["estado_fonte"] == "auditoria"
            assert ob["hook.hooks/useDados.ts"]["estado_fonte"] == "auditoria"
            o = est.objeto(pasta.name, "componente.components/Morto.tsx")
            assert o["uso"]["estado"] == "sem_uso" and "Orfao" in o["uso"]["motivo"]
            rr = est.conferir_uso(pasta)
            assert rr and any("conferência de uso" in e["texto"] for e in est.eventos) is False  # resumo igual: não repete o aviso
            est.conferir_uso(pasta, sempre_avisar=True)
            assert "8 voltaram a ligado e 5 ficaram sem uso" in est.eventos[-1]["texto"], est.eventos[-1]
            resumo = est.resumo(pasta.name)
            assert resumo["rodada"]["uso"]["resumo"]["ligado"] == 8 and resumo["rodada"]["uso"]["arquivos_diferentes"] == 0
        finally:
            config.carregar, rastreador.fluxos_do_sistema = original, fluxos

        # arquivo que mudou depois do inventário: a conferência não usa e não decide por ele
        (r / "src/components/Usado.tsx").write_text("export function Usado() { return <span>mudou</span>; }\n", encoding="utf-8")
        res2 = uso.conferir(pasta, r)
        assert res2["arquivos_diferentes"] == ["src/components/Usado.tsx"]
        assert res2["fichas"]["componente.components/Usado.tsx"]["estado"] == "ligado"  # a prova está no App, que não mudou
        (r / "src/App.tsx").write_text(ARQUIVOS["src/App.tsx"] + "\n// mudou\n", encoding="utf-8")
        res3 = uso.conferir(pasta, r)
        assert res3["fichas"]["componente.components/Usado.tsx"]["estado"] == "desconhecido", res3["fichas"]["componente.components/Usado.tsx"]
        assert res3["ligacoes"]["incerto"] > 0
    print("ok: conferência de uso (leitor de código, imports, alcance pela frente e pelo servidor, painel e arquivo que mudou)")


if __name__ == "__main__":
    main()
