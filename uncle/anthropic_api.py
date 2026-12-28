"""Cliente mínimo da API da Anthropic, só com a biblioteca padrão (nada para instalar).

A chave vem da variável ANTHROPIC_API_KEY do usuário; o Uncle nunca a grava nem a mostra."""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request

BASE = "https://api.anthropic.com"
VERSAO_API = "2023-06-01"


class ErroApi(Exception):
    def __init__(self, status: int, corpo: str):
        super().__init__(f"API {status}: {corpo[:400]}")
        self.status = status


def chave() -> str | None:
    v = os.environ.get("ANTHROPIC_API_KEY")
    if not v and os.name == "nt":  # variável gravada no usuário depois que o painel abriu
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as k:
                v = winreg.QueryValueEx(k, "ANTHROPIC_API_KEY")[0]
        except OSError:
            v = None
    return v or None


class Cliente:
    def __init__(self, chave_api: str | None = None, tentativas: int = 5):
        self.chave = chave_api or chave()
        if not self.chave:
            raise ErroApi(0, "variável ANTHROPIC_API_KEY ausente")
        self.tentativas = tentativas

    def _pedir(self, metodo: str, caminho: str, corpo: dict | None = None, bruto: bool = False):
        url = caminho if caminho.startswith("http") else BASE + caminho
        dados = json.dumps(corpo).encode("utf-8") if corpo is not None else None
        espera = 2.0
        for tentativa in range(self.tentativas):
            req = urllib.request.Request(url, data=dados, method=metodo, headers={
                "x-api-key": self.chave, "anthropic-version": VERSAO_API, "content-type": "application/json"})
            try:
                with urllib.request.urlopen(req, timeout=600) as r:
                    texto = r.read().decode("utf-8")
                    return texto if bruto else json.loads(texto)
            except urllib.error.HTTPError as e:
                texto = e.read().decode("utf-8", errors="replace")
                if e.code in (429, 500, 502, 503, 504, 529) and tentativa < self.tentativas - 1:
                    time.sleep(float(e.headers.get("retry-after") or espera))
                    espera *= 2
                    continue
                raise ErroApi(e.code, texto) from None
            except urllib.error.URLError as e:
                if tentativa < self.tentativas - 1:
                    time.sleep(espera)
                    espera *= 2
                    continue
                raise ErroApi(0, str(e.reason)) from None

    def mensagem(self, parametros: dict) -> dict:
        return self._pedir("POST", "/v1/messages", parametros)

    def criar_lote(self, pedidos: list[dict]) -> dict:
        return self._pedir("POST", "/v1/messages/batches", {"requests": pedidos})

    def ver_lote(self, lote_id: str) -> dict:
        return self._pedir("GET", f"/v1/messages/batches/{lote_id}")

    def resultados_lote(self, url: str) -> list[dict]:
        texto = self._pedir("GET", url, bruto=True)
        return [json.loads(l) for l in texto.splitlines() if l.strip()]

    def cancelar_lote(self, lote_id: str) -> dict:
        return self._pedir("POST", f"/v1/messages/batches/{lote_id}/cancel", {})
