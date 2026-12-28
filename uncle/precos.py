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


CACHE_ESCRITA = 1.25  # gravar no cache de prompt custa 25% a mais que a entrada normal
CACHE_LEITURA = 0.10  # ler do cache custa 10% da entrada normal


def custo(modelo: str, entrada: int, saida: int, lote: bool, cache_escrita: int = 0, cache_leitura: int = 0) -> float:
    p = MODELOS[modelo]
    v = (entrada * p["entrada"] + saida * p["saida"]
         + cache_escrita * p["entrada"] * CACHE_ESCRITA + cache_leitura * p["entrada"] * CACHE_LEITURA) / 1_000_000
    return v * (DESCONTO_LOTE if lote else 1.0)


def custo_uso(modelo: str, uso: dict, lote: bool) -> float:
    """Custo de uma resposta da API a partir do campo usage, contando o cache de prompt."""
    return custo(modelo, uso.get("input_tokens", 0), uso.get("output_tokens", 0), lote,
                 uso.get("cache_creation_input_tokens", 0) or 0, uso.get("cache_read_input_tokens", 0) or 0)
