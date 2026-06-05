from dataclasses import dataclass


@dataclass(frozen=True)
class AdminCallback:
    parts: list[str]

    @property
    def action(self) -> str:
        return self.parts[1] if len(self.parts) > 1 else ""


def parse_admin_callback(data: str) -> AdminCallback | None:
    if len(data.encode("utf-8")) > 64:
        return None
    parts = data.split(":")
    if not parts or parts[0] != "adm":
        return None
    if any(not part for part in parts):
        return None
    return AdminCallback(parts=parts)


def int_part(callback: AdminCallback, index: int) -> int | None:
    if len(callback.parts) <= index:
        return None
    try:
        return int(callback.parts[index])
    except ValueError:
        return None
