from functools import lru_cache
from typing import Any

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

APPROVED_SYMBOLS_DEFAULT = (
    "BTCUSDT,ETHUSDT,SOLUSDT,VVVUSDT,WLDUSDT,XRPUSDT,BNBUSDT,DOGEUSDT,ADAUSDT,"
    "SUIUSDT,ONDOUSDT,INJUSDT,FILUSDT,LINKUSDT,XLMUSDT,TONUSDT,AAVEUSDT,XMRUSDT,"
    "AVAXUSDT,DOTUSDT,UNIUSDT,TRXUSDT,PENGUUSDT,BANUSDT,PAXGUSDT,JTOUSDT,"
    "TRUMPUSDT,OPUSDT,TRBUSDT,HBARUSDT,ARBUSDT,1000SHIBUSDT,WIFUSDT,ATOMUSDT,"
    "JUPUSDT,GRASSUSDT,ORDIUSDT,TURBOUSDT,LDOUSDT,BERAUSDT,POLUSDT,CRVUSDT,"
    "DOGSUSDT,DYDXUSDT,RUNEUSDT,NOTUSDT,AIXBTUSDT,PEOPLEUSDT,SPELLUSDT,ACTUSDT,"
    "COOKIEUSDT,MELANIAUSDT"
)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        enable_decoding=False,
        protected_namespaces=(),
    )

    app_env: str = "production"
    log_level: str = "INFO"
    postgres_db: str
    postgres_user: str
    postgres_password: SecretStr
    database_url: str
    telegram_bot_token: SecretStr
    telegram_chat_id: str
    admin_api_key: SecretStr
    bitunix_rest_base_url: str = "https://fapi.bitunix.com"
    bitunix_ws_public_url: str = "wss://fapi.bitunix.com/public"
    bitunix_api_key: SecretStr | None = None
    bitunix_secret_key: SecretStr | None = None
    approved_signal_symbols: list[str] = Field(
        default_factory=lambda: [item.strip() for item in APPROVED_SYMBOLS_DEFAULT.split(",")]
    )
    validate_symbols_on_startup: bool = True
    liquidity_filter_enabled: bool = False
    min_24h_quote_volume_usd: float = 0
    timeframes: list[str] = Field(default_factory=lambda: ["15m", "1h", "4h"])
    warmup_candle_limit: int = 200
    signal_cooldown_minutes: int = 120
    volume_multiplier: float = 1.2
    stop_atr_multiplier: float = 2.0
    tp1_atr_multiplier: float = 2.0
    tp2_atr_multiplier: float = 3.5
    tp3_atr_multiplier: float = 5.0
    min_confidence_score: int = 65
    min_game_optimal_score: int = 60
    min_quality_score: float = 60
    min_expected_value: float = 0
    min_probability_win: float = 0.50
    max_spread: float = 0
    max_slippage: float = 0.02
    min_liquidity_score: int = 45
    min_regime_score: int = 50
    min_risk_reward_1: float = 1.0
    min_risk_reward_2: float = 1.5
    max_daily_signals: int = 25
    max_open_signals_per_symbol: int = 3
    signal_expiry_minutes: int = 240
    reconciliation_interval_minutes: int = 15
    eod_summary_time: str = "23:55"
    model_auto_promotion_enabled: bool = False
    model_min_improvement_threshold: float = 0.05
    dry_run: bool = True
    active_model_version: str = "rule_goss_v1"
    max_risk_pct_per_signal: float = 1.0
    default_account_risk_pct: float = 0.5
    fractional_kelly_multiplier: float = 0.25
    min_goss_improvement_for_repeat: int = 10
    min_price_move_atr_multiple: float = 1.0
    telegram_dry_run: bool = True
    telegram_enable_commands: bool = False
    telegram_admin_user_ids: list[int] = Field(default_factory=list)
    telegram_admin_ids: list[int] = Field(default_factory=list)
    admin_session_ttl_minutes: int = 15
    signal_provider: str = "existing"
    market_data_provider: str = "ticker"
    trade_monitor_interval_seconds: int = 30
    default_risk_per_trade_percent: float = 1.0
    default_max_daily_loss_percent: float = 5.0
    default_max_open_positions: int = 3
    trade_execution_enabled: bool = False
    web_concurrency: int = 1
    api_host: str = "0.0.0.0"
    api_port: int = 8000
    domain: str = "signals.example.com"
    cors_origins: list[str] = Field(default_factory=list)

    @field_validator("approved_signal_symbols", "timeframes", "cors_origins", mode="before")
    @classmethod
    def split_csv(cls, value: Any) -> list[str]:
        if value in (None, ""):
            return []
        if isinstance(value, str):
            return [item.strip() for item in value.split(",") if item.strip()]
        return value

    @field_validator("telegram_admin_user_ids", "telegram_admin_ids", mode="before")
    @classmethod
    def split_admin_ids(cls, value: Any) -> list[int]:
        if value in (None, ""):
            return []
        if isinstance(value, str):
            return [int(item.strip()) for item in value.split(",") if item.strip()]
        return value

    @property
    def admin_telegram_ids(self) -> list[int]:
        return sorted({*self.telegram_admin_user_ids, *self.telegram_admin_ids})

    @field_validator("approved_signal_symbols")
    @classmethod
    def normalize_symbols(cls, value: list[str]) -> list[str]:
        return sorted({symbol.upper() for symbol in value})

    @field_validator("timeframes")
    @classmethod
    def validate_timeframes(cls, value: list[str]) -> list[str]:
        allowed = {
            "1m",
            "3m",
            "5m",
            "15m",
            "30m",
            "1h",
            "2h",
            "4h",
            "6h",
            "8h",
            "12h",
            "1d",
            "3d",
            "1w",
            "1M",
        }
        invalid = sorted(set(value) - allowed)
        if invalid:
            raise ValueError(f"Unsupported timeframes: {', '.join(invalid)}")
        return value

    def safe_config(self) -> dict[str, Any]:
        password = self.postgres_password.get_secret_value()
        database_url = self.database_url.replace(password, "***") if password else self.database_url
        return {
            "app_env": self.app_env,
            "log_level": self.log_level,
            "postgres_db": self.postgres_db,
            "postgres_user": self.postgres_user,
            "database_url": database_url,
            "bitunix_rest_base_url": self.bitunix_rest_base_url,
            "bitunix_ws_public_url": self.bitunix_ws_public_url,
            "bitunix_api_key_configured": self.bitunix_api_key is not None,
            "bitunix_secret_key_configured": self.bitunix_secret_key is not None,
            "approved_signal_symbols_count": len(self.approved_signal_symbols),
            "timeframes": self.timeframes,
            "validate_symbols_on_startup": self.validate_symbols_on_startup,
            "liquidity_filter_enabled": self.liquidity_filter_enabled,
            "min_24h_quote_volume_usd": self.min_24h_quote_volume_usd,
            "warmup_candle_limit": self.warmup_candle_limit,
            "signal_cooldown_minutes": self.signal_cooldown_minutes,
            "min_confidence_score": self.min_confidence_score,
            "min_game_optimal_score": self.min_game_optimal_score,
            "min_quality_score": self.min_quality_score,
            "min_expected_value": self.min_expected_value,
            "min_probability_win": self.min_probability_win,
            "max_daily_signals": self.max_daily_signals,
            "max_open_signals_per_symbol": self.max_open_signals_per_symbol,
            "signal_expiry_minutes": self.signal_expiry_minutes,
            "model_auto_promotion_enabled": self.model_auto_promotion_enabled,
            "active_model_version": self.active_model_version,
            "min_liquidity_score": self.min_liquidity_score,
            "min_regime_score": self.min_regime_score,
            "telegram_dry_run": self.telegram_dry_run,
            "telegram_enable_commands": self.telegram_enable_commands
            and bool(self.admin_telegram_ids),
            "signal_provider": self.signal_provider,
            "market_data_provider": self.market_data_provider,
            "trade_monitor_interval_seconds": self.trade_monitor_interval_seconds,
            "trade_execution_enabled": self.trade_execution_enabled,
            "domain": self.domain,
            "api_host": self.api_host,
            "api_port": self.api_port,
            "cors_origins": self.cors_origins,
        }


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
