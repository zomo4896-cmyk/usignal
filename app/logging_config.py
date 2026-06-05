import logging
import re
from typing import Any

from pythonjsonlogger import jsonlogger

TELEGRAM_BOT_TOKEN_RE = re.compile(r"bot\d+:[A-Za-z0-9_-]+")

SENSITIVE_KEYS = {
    "authorization",
    "bitunix_api_key",
    "bitunix_secret_key",
    "secret",
    "secret_key",
    "telegram_bot_token",
    "token",
    "x-admin-api-key",
}


def mask_secret_text(value: object) -> object:
    if isinstance(value, str):
        return TELEGRAM_BOT_TOKEN_RE.sub("bot***", value)
    return value


class SecretMaskingFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        for key, value in list(record.__dict__.items()):
            if key.lower() in SENSITIVE_KEYS and value:
                setattr(record, key, "***")
            else:
                setattr(record, key, mask_secret_text(value))
        record.msg = mask_secret_text(record.msg)
        if isinstance(record.args, dict):
            record.args = {
                key: ("***" if key.lower() in SENSITIVE_KEYS else mask_secret_text(value))
                for key, value in record.args.items()
            }
        elif isinstance(record.args, tuple):
            record.args = tuple(mask_secret_text(value) for value in record.args)
        return True


def configure_logging(level: str = "INFO") -> None:
    handler = logging.StreamHandler()
    formatter = jsonlogger.JsonFormatter(
        "%(asctime)s %(levelname)s %(name)s %(message)s",
        rename_fields={"asctime": "timestamp", "levelname": "level"},
    )
    handler.setFormatter(formatter)
    handler.addFilter(SecretMaskingFilter())
    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(level.upper())
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)


def log_event(logger: logging.Logger, level: int, message: str, **extra: Any) -> None:
    logger.log(level, message, extra=extra)
