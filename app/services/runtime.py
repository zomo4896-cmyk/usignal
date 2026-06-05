import argparse
import asyncio
from datetime import date

import uvicorn

from app.bitunix.rest_client import BitunixRestClient
from app.bitunix.symbol_universe import build_symbol_universe
from app.config import get_settings
from app.db.session import create_engine, create_session_factory, wait_for_database
from app.logging_config import configure_logging
from app.marketdata.warmup import warmup_historical_candles
from app.services.health import CollectorHealth
from app.telegram.client import TelegramClient


async def validate_symbols() -> None:
    settings = get_settings()
    configure_logging(settings.log_level)
    engine = create_engine(settings)
    await wait_for_database(engine)
    session_factory = create_session_factory(engine)
    rest = BitunixRestClient(settings.bitunix_rest_base_url)
    try:
        pairs = await rest.get_trading_pairs()
        async with session_factory() as session:
            result = await build_symbol_universe(session, settings.approved_signal_symbols, pairs)
            await session.commit()
        print(f"active={len(result.active_symbols)} ignored={len(result.ignored_symbols)}")
    finally:
        await rest.close()
        await engine.dispose()


async def warmup() -> None:
    settings = get_settings()
    configure_logging(settings.log_level)
    engine = create_engine(settings)
    await wait_for_database(engine)
    session_factory = create_session_factory(engine)
    rest = BitunixRestClient(settings.bitunix_rest_base_url)
    try:
        await warmup_historical_candles(
            rest,
            session_factory,
            settings.approved_signal_symbols,
            settings.timeframes,
            CollectorHealth(),
            settings.warmup_candle_limit,
        )
    finally:
        await rest.close()
        await engine.dispose()


async def send_test_telegram() -> None:
    settings = get_settings()
    configure_logging(settings.log_level)
    client = TelegramClient(
        settings.telegram_bot_token.get_secret_value(),
        settings.telegram_chat_id,
        settings.telegram_dry_run,
    )
    try:
        await client.send_message(
            "<b>Bitunix curated signal bot test</b>\nSignal-only mode is configured."
        )
    finally:
        await client.close()


async def score_test_signal() -> None:
    from app.api.routes_signals import _sample_signal

    signal = _sample_signal()
    print(
        f"{signal.symbol} {signal.direction} confidence={signal.score.confidence_score} "
        f"goss={signal.score.game_optimal_score} ev={signal.score.expected_value_r}"
    )


async def reconcile_signals_command(
    target_date: date | None,
    symbol: str | None,
    dry_run: bool,
) -> None:
    from app.services.reconciliation import reconcile_signals

    settings = get_settings()
    configure_logging(settings.log_level)
    engine = create_engine(settings)
    await wait_for_database(engine)
    session_factory = create_session_factory(engine)
    try:
        async with session_factory() as session:
            stats = await reconcile_signals(
                session,
                target_date=target_date,
                symbol=symbol,
                dry_run=dry_run,
            )
            print(
                "checked={checked} updated={updated} open={open} expired={expired} "
                "wins={wins} losses={losses}".format(**stats.__dict__)
            )
    finally:
        await engine.dispose()


async def eod_summary_command(target_date: date, send: bool) -> None:
    from app.services.eod_summary import format_eod_summary, generate_eod_summary

    settings = get_settings()
    configure_logging(settings.log_level)
    engine = create_engine(settings)
    await wait_for_database(engine)
    session_factory = create_session_factory(engine)
    telegram = TelegramClient(
        settings.telegram_bot_token.get_secret_value(),
        settings.telegram_chat_id,
        settings.telegram_dry_run,
    )
    try:
        async with session_factory() as session:
            summary = await generate_eod_summary(session, target_date=target_date, save=True)
            message = format_eod_summary(summary)
            print(message)
            if send:
                await telegram.send_message(message)
    finally:
        await telegram.close()
        await engine.dispose()


async def trade_summary_command(target_date: date, weekly: bool, send: bool) -> None:
    from app.services.trade_summary import (
        format_daily_trade_summary,
        format_weekly_trade_summary,
        generate_daily_trade_summary,
        generate_weekly_trade_summary,
    )

    settings = get_settings()
    configure_logging(settings.log_level)
    engine = create_engine(settings)
    await wait_for_database(engine)
    session_factory = create_session_factory(engine)
    telegram = TelegramClient(
        settings.telegram_bot_token.get_secret_value(),
        settings.telegram_chat_id,
        settings.telegram_dry_run,
    )
    try:
        async with session_factory() as session:
            if weekly:
                summary = await generate_weekly_trade_summary(session, week_start=target_date)
                message = format_weekly_trade_summary(summary)
            else:
                summary = await generate_daily_trade_summary(session, target_date=target_date)
                message = format_daily_trade_summary(summary)
            print(message)
            if send:
                await telegram.send_message(message)
    finally:
        await telegram.close()
        await engine.dispose()


async def train_model_command(start_date: date, end_date: date) -> None:
    from app.services.learning import train_model_version

    settings = get_settings()
    configure_logging(settings.log_level)
    engine = create_engine(settings)
    await wait_for_database(engine)
    session_factory = create_session_factory(engine)
    try:
        async with session_factory() as session:
            model = await train_model_version(
                session,
                settings,
                start_date=start_date,
                end_date=end_date,
            )
            print(f"trained version={model.version} active={model.active}")
    finally:
        await engine.dispose()


async def evaluate_model_command(version: str) -> None:
    from app.services.learning import evaluate_model

    settings = get_settings()
    configure_logging(settings.log_level)
    engine = create_engine(settings)
    await wait_for_database(engine)
    session_factory = create_session_factory(engine)
    try:
        async with session_factory() as session:
            metrics = await evaluate_model(session, version=version)
            print(metrics)
    finally:
        await engine.dispose()


async def promote_model_command(version: str) -> None:
    from app.services.learning import promote_model

    settings = get_settings()
    configure_logging(settings.log_level)
    engine = create_engine(settings)
    await wait_for_database(engine)
    session_factory = create_session_factory(engine)
    try:
        async with session_factory() as session:
            model = await promote_model(session, settings, version=version)
            print(f"promoted version={model.version}")
    finally:
        await engine.dispose()


def run_worker() -> None:
    settings = get_settings()
    uvicorn.run("app.main:app", host=settings.api_host, port=settings.api_port, reload=False)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "command",
        choices=[
            "warmup",
            "run-worker",
            "send-test-telegram",
            "score-test-signal",
            "validate-symbols",
            "reload-symbols",
            "reconcile-signals",
            "reconcile",
            "eod-summary",
            "trade-summary",
            "train-model",
            "evaluate-model",
            "promote-model",
        ],
    )
    parser.add_argument("--date")
    parser.add_argument("--symbol")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--send", action="store_true")
    parser.add_argument("--weekly", action="store_true")
    parser.add_argument("--start")
    parser.add_argument("--end")
    parser.add_argument("--version")
    args = parser.parse_args()
    if args.command == "warmup":
        asyncio.run(warmup())
    elif args.command == "send-test-telegram":
        asyncio.run(send_test_telegram())
    elif args.command == "score-test-signal":
        asyncio.run(score_test_signal())
    elif args.command in {"validate-symbols", "reload-symbols"}:
        asyncio.run(validate_symbols())
    elif args.command == "run-worker":
        run_worker()
    elif args.command in {"reconcile-signals", "reconcile"}:
        asyncio.run(
            reconcile_signals_command(
                _parse_date(args.date) if args.date else None,
                args.symbol,
                args.dry_run,
            )
        )
    elif args.command == "eod-summary":
        asyncio.run(eod_summary_command(_parse_date(args.date), args.send))
    elif args.command == "trade-summary":
        asyncio.run(trade_summary_command(_parse_date(args.date), args.weekly, args.send))
    elif args.command == "train-model":
        asyncio.run(train_model_command(_parse_date(args.start), _parse_date(args.end)))
    elif args.command == "evaluate-model":
        if not args.version:
            raise SystemExit("--version is required")
        asyncio.run(evaluate_model_command(args.version))
    elif args.command == "promote-model":
        if not args.version:
            raise SystemExit("--version is required")
        asyncio.run(promote_model_command(args.version))


def _parse_date(value: str | None) -> date:
    if not value:
        raise SystemExit("date is required")
    return date.fromisoformat(value)


if __name__ == "__main__":
    main()
