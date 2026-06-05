from datetime import UTC, datetime


def utc_now() -> datetime:
    return datetime.now(UTC)


def from_millis(value: int | str) -> datetime:
    return datetime.fromtimestamp(int(value) / 1000, tz=UTC)


def to_millis(value: datetime) -> int:
    return int(value.timestamp() * 1000)
