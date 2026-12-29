from __future__ import annotations

import json
import unicodedata
from functools import lru_cache
from pathlib import Path
from datetime import date, datetime
from zoneinfo import ZoneInfo

JST = ZoneInfo("Asia/Tokyo")
EVENT_TYPE_LABELS = {
    "live": "LIVE",
    "session": "SESSION",
    "live_session": "LIVE & SESSION",
}


def normalize_event_type(event: dict) -> str:
    value = event.get("event_type")
    if value in EVENT_TYPE_LABELS:
        return value
    legacy = str(event.get("type") or "").strip().upper().replace(" ", "")
    if "LIVE" in legacy and "SESSION" in legacy:
        return "live_session"
    if "SESSION" in legacy:
        return "session"
    if legacy == "LIVE":
        return "live"
    raise ValueError(f"Unknown event_type for {event.get('id')}: {value or event.get('type')}")


def event_type_label(event_or_type) -> str:
    if isinstance(event_or_type, dict):
        value = normalize_event_type(event_or_type)
    else:
        value = str(event_or_type)
    return EVENT_TYPE_LABELS[value]


def current_jst_date(now: datetime | None = None) -> date:
    if now is None:
        now = datetime.now(JST)
    elif now.tzinfo is None:
        now = now.replace(tzinfo=JST)
    else:
        now = now.astimezone(JST)
    return now.date()


def event_end_date(event: dict) -> date:
    return date.fromisoformat(event.get("end_date") or event["date"])


def event_start_date(event: dict) -> date:
    return date.fromisoformat(event["date"])


def event_is_past(event: dict, today: date | None = None) -> bool:
    # Archive only after the full local calendar day (or end_date for multi-day events) has ended.
    today = today or current_jst_date()
    return event_end_date(event) < today


def event_is_upcoming_or_current(event: dict, today: date | None = None) -> bool:
    return not event_is_past(event, today=today)


def _display_key(value: str) -> str:
    return "".join(unicodedata.normalize("NFKC", value or "").casefold().split())


@lru_cache(maxsize=1)
def _approved_performer_display_names() -> tuple[dict, dict]:
    # A display-name override is separate from immutable historical event facts.
    source = Path(__file__).resolve().parents[1] / "data" / "artists.json"
    by_id, by_name = {}, {}
    if source.exists():
        for artist in json.loads(source.read_text(encoding="utf-8-sig")).get("artists", []):
            display = artist.get("event_display_name")
            if not display:
                continue
            identity = (artist["id"], display)
            by_id[artist["id"]] = identity
            for name in [artist["artist_name"], artist.get("artist_name_en", ""), *artist.get("event_name_aliases", [])]:
                key = _display_key(name)
                if not key:
                    continue
                if key in by_name and by_name[key] != identity:
                    raise ValueError("Ambiguous approved display name: " + name)
                by_name[key] = identity
    return by_id, by_name


def _performer_display_identity(performer: dict) -> tuple:
    by_id, by_name = _approved_performer_display_names()
    artist_id = performer.get("artist_id")
    if artist_id:
        return by_id.get(artist_id, (artist_id, performer.get("name") or ""))
    return by_name.get(_display_key(performer.get("name") or ""), (None, performer.get("name") or ""))


def performer_display_name(performer: dict) -> str:
    return _performer_display_identity(performer)[1]


def performer_public_artist_id(performer: dict) -> str | None:
    return _performer_display_identity(performer)[0]


def event_public_title(event: dict) -> str:
    """Presentation only; keep canonical titles used by reservations, guard, IDs."""
    title = event.get("title") or ""
    for performer in event.get("performers") or []:
        original = performer.get("name") or ""
        display = performer_display_name(performer)
        if original and display and original != display:
            title = title.replace(original, display)
    return title
