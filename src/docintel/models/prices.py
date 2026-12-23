"""Model prices in US dollars per 1 million tokens (input, output).

Amazon Bedrock on-demand prices, us-east-1, checked on 24 December 2026 against the AWS public price list.
Prices change. An unknown model costs 0 here, and the ops page then says "price unknown" instead of guessing.
"""

PRICES: dict[str, tuple[float, float]] = {
    "offline": (0, 0),
    "amazon.nova-micro-v1": (0.035, 0.14),
    "amazon.nova-lite-v1": (0.06, 0.24),
    "amazon.nova-2-lite-v1": (0.33, 2.75),
    "anthropic.claude-haiku-5-5": (0.11, 0.55),
    "amazon.titan-embed-text-v2": (0.02, 0),
    "text-embedding-3-small": (0.02, 0),
    "openai:gpt-6-luna": (0.10, 0.50),              # developers.openai.com/api/docs/pricing, 24 December 2026
    "openai:gpt-5.4-nano": (0.20, 1.25),
    "openai:gpt-5.4-mini": (0.75, 4.50),
}


def price_of(model: str) -> tuple[float, float] | None:
    return next((p for key, p in PRICES.items() if key in model), None)


def cost_usd(model: str, input_tokens: int, output_tokens: int) -> float:
    price = price_of(model) or (0, 0)
    return (input_tokens * price[0] + output_tokens * price[1]) / 1_000_000
