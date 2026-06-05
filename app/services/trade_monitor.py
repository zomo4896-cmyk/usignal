import asyncio
import logging

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.db.models import BotEvent, TradingAccount, User
from app.services.market_data_service import MarketDataProvider
from app.services.notification_service import format_tp_sl_alert
from app.services.trade_service import check_tp_sl_hit, list_active_trades, update_trade_status
from app.telegram.client import TelegramClient
from app.telegram.user_keyboards import trade_alert_keyboard

logger = logging.getLogger(__name__)


class TradeMonitor:
    def __init__(
        self,
        *,
        session_factory: async_sessionmaker[AsyncSession],
        telegram: TelegramClient,
        market_data_provider: MarketDataProvider,
        interval_seconds: int = 30,
    ) -> None:
        self._session_factory = session_factory
        self._telegram = telegram
        self._market_data_provider = market_data_provider
        self._interval_seconds = max(5, interval_seconds)
        self._running = False

    async def run(self) -> None:
        self._running = True
        while self._running:
            try:
                await self.check_once()
            except Exception:
                logger.exception("trade monitor check failed")
            await asyncio.sleep(self._interval_seconds)

    async def stop(self) -> None:
        self._running = False

    async def check_once(self) -> None:
        async with self._session_factory() as session:
            trades = await list_active_trades(session)
            for trade in trades:
                latest_price = await self._market_data_provider.get_latest_price(
                    session, trade.symbol
                )
                if latest_price is None:
                    continue
                hit_status = check_tp_sl_hit(trade, latest_price)
                if hit_status is None or hit_status == trade.status:
                    trade.last_checked_price = latest_price
                    continue
                await update_trade_status(
                    session, trade=trade, status=hit_status, latest_price=latest_price
                )
                account = await session.get(TradingAccount, trade.account_id)
                user = await session.get(User, trade.user_id)
                if account and user and user.telegram_id:
                    await self._telegram.send_message(
                        await format_tp_sl_alert(session, trade, account, latest_price),
                        chat_id=str(user.telegram_id),
                        reply_markup=trade_alert_keyboard(account.id, trade.id),
                    )
                    session.add(
                        BotEvent(
                            event_type="trade.alert.sent",
                            severity="info",
                            message=f"{trade.symbol} {hit_status} alert sent.",
                            payload={
                                "trade_id": trade.id,
                                "user_id": user.id,
                                "account_id": account.id,
                                "status": hit_status,
                                "latest_price": str(latest_price),
                            },
                        )
                    )
            await session.commit()
