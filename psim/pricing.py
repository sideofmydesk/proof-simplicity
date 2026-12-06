"""Turning token counts into dollars."""

from __future__ import annotations

from .config import Config


def usd(cfg: Config, model_key: str, tokens_in: int, tokens_out: int, *,
        cache_read: int = 0, cache_write: int = 0, batch: bool = True) -> float:
    m = cfg.model(model_key)
    factor = (m.price_factor if m.price_factor is not None else cfg.batch_discount) if batch else 1.0
    cost_in = (tokens_in + 1.25 * cache_write + 0.1 * cache_read) * m.usd_in
    cost_out = tokens_out * m.usd_out
    return factor * (cost_in + cost_out) / 1_000_000


def est_tokens(text: str) -> int:
    """Conservative token estimate for planning: about 3 characters per token."""
    return max(1, len(text) // 3)
