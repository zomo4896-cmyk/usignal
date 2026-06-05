from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession

from app.bitunix.schemas import TradingPair
from app.db.repositories import upsert_symbol_universe


@dataclass(frozen=True)
class SymbolUniverseResult:
    active_symbols: list[str]
    ignored_symbols: dict[str, str]


def liquidity_score(
    quote_volume_24h: Decimal | None, recent_quote_volume: Decimal | None = None
) -> Decimal:
    volume = max(quote_volume_24h or Decimal("0"), recent_quote_volume or Decimal("0"))
    if volume >= Decimal("50000000"):
        return Decimal("95")
    if volume >= Decimal("10000000"):
        return Decimal("80")
    if volume >= Decimal("1000000"):
        return Decimal("60")
    if volume >= Decimal("250000"):
        return Decimal("40")
    if volume > 0:
        return Decimal("20")
    return Decimal("0")


def risk_tier_from_liquidity(score: Decimal) -> str:
    if score >= 80:
        return "LOW"
    if score >= 45:
        return "MEDIUM"
    return "HIGH"


async def build_symbol_universe(
    session: AsyncSession,
    approved_symbols: list[str],
    trading_pairs: list[TradingPair],
) -> SymbolUniverseResult:
    pair_by_symbol = {pair.symbol.upper(): pair for pair in trading_pairs}
    active: list[str] = []
    ignored: dict[str, str] = {}
    for symbol in sorted({item.upper() for item in approved_symbols}):
        pair = pair_by_symbol.get(symbol)
        if pair is None:
            reason = "unsupported_by_bitunix"
            await _persist(session, symbol, None, False, False, reason)
            ignored[symbol] = reason
            continue
        status = (pair.symbol_status or "OPEN").upper()
        if status == "STOP":
            reason = "stopped"
            await _persist(session, symbol, pair, True, False, reason)
            ignored[symbol] = reason
            continue
        if status == "CANCEL_ONLY":
            reason = "cancel_only"
            await _persist(session, symbol, pair, True, False, reason)
            ignored[symbol] = reason
            continue
        if status not in {"OPEN", "TRADING"}:
            reason = f"inactive:{status.lower()}"
            await _persist(session, symbol, pair, True, False, reason)
            ignored[symbol] = reason
            continue
        await _persist(session, symbol, pair, True, True, "active")
        active.append(symbol)
    return SymbolUniverseResult(active_symbols=active, ignored_symbols=ignored)


async def _persist(
    session: AsyncSession,
    symbol: str,
    pair: TradingPair | None,
    supported: bool,
    active: bool,
    reason: str,
) -> None:
    quote = pair.quote_asset if pair else "USDT"
    base = pair.base_asset if pair else symbol.removesuffix(quote)
    score = Decimal("0")
    await upsert_symbol_universe(
        session,
        {
            "symbol": symbol,
            "base_asset": base,
            "quote_asset": quote,
            "is_approved": True,
            "is_supported_by_bitunix": supported,
            "is_active": active,
            "symbol_status": pair.symbol_status if pair else None,
            "quote_volume_24h": None,
            "base_volume_24h": None,
            "liquidity_score": score,
            "risk_tier": risk_tier_from_liquidity(score),
            "reason": reason,
        },
    )
