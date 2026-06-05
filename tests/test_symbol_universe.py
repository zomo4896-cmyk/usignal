import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.bitunix.schemas import TradingPair
from app.bitunix.symbol_universe import build_symbol_universe
from app.db.models import Base, SymbolUniverse


@pytest.mark.asyncio
async def test_symbol_universe_filters_and_persists() -> None:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    async with session_factory() as session:
        result = await build_symbol_universe(
            session,
            ["BTCUSDT", "STOPUSDT", "MISSINGUSDT"],
            [
                TradingPair("BTCUSDT", "BTC", "USDT", "OPEN"),
                TradingPair("STOPUSDT", "STOP", "USDT", "STOP"),
            ],
        )
        await session.commit()
        assert result.active_symbols == ["BTCUSDT"]
        assert result.ignored_symbols["STOPUSDT"] == "stopped"
        assert result.ignored_symbols["MISSINGUSDT"] == "unsupported_by_bitunix"
        rows = (await session.scalars(__import__("sqlalchemy").select(SymbolUniverse))).all()
        assert len(rows) == 3
    await engine.dispose()
