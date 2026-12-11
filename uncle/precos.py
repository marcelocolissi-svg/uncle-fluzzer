"""Preços da API da Anthropic em dólares por milhão de tokens.

Conferidos em 11/12/2026 em https://platform.claude.com/docs/en/about-claude/pricing.
O lote (Message Batches) custa metade. O Haiku 5.5 muda de faixa acima de 100 mil tokens por pedido,
e o cartógrafo corta o contexto bem abaixo disso."""

MODELOS = {
    "claude-haiku-5-5": {"nome": "Haiku 5.5", "entrada": 0.10, "saida": 0.50},
    "claude-sonnet-5-5": {"nome": "Sonnet 5.5", "entrada": 2.00, "saida": 10.00},
    "claude-opus-5-5": {"nome": "Opus 5.5", "entrada": 4.00, "saida": 20.00},
}
PADRAO = "claude-sonnet-5-5"
DESCONTO_LOTE = 0.5


def custo(modelo: str, entrada: int, saida: int, lote: bool) -> float:
    p = MODELOS[modelo]
    v = (entrada * p["entrada"] + saida * p["saida"]) / 1_000_000
    return v * (DESCONTO_LOTE if lote else 1.0)
