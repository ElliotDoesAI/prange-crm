from __future__ import annotations
from dataclasses import dataclass


@dataclass(frozen=True)
class HealthSignals:
    calendar_disconnected: bool = False


_BANNER_SPECS = (
    (
        "calendar_disconnected",
        {
            "severity": "warning",
            "title": "Reconnect your calendar to resume booking sync.",
            "action_label": "Reconnect",
            "action_href": "/dashboard/settings/calendars",
        },
    ),
)


def assemble_banners(signals: HealthSignals) -> list[dict[str, str | None]]:
    banners: list[dict[str, str | None]] = []
    for attr, spec in _BANNER_SPECS:
        if getattr(signals, attr, False):
            banners.append({"key": attr, **spec})
    return banners
