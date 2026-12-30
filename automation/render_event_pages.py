from __future__ import annotations

import json
import re
import shutil
from datetime import date
from html import escape
from pathlib import Path
from urllib.parse import quote

from event_utils import event_end_date, event_is_past, event_type_label, performer_display_name, performer_profile_id, event_public_title, occurrence_status, actual_artist_ids, validate_occurrences
from publication_guard import event_publishable, public_cancellation_notice, verified_flyer_path

ROOT = Path(__file__).resolve().parents[1]
EVENTS_FILE = ROOT / "data" / "events.json"
ARTISTS_FILE = ROOT / "data" / "artists.json"
EVENTS_DIR = ROOT / "events"
BASE_URL = "https://www.bardolphin-kanazawa.com"


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def root_asset(path: str) -> str:
    if not path:
        return ""
    if path.startswith(("http://", "https://", "/")):
        return path
    return "/" + path.lstrip("/")


def event_flyer_path(event: dict) -> str:
    return root_asset(verified_flyer_path(event, ROOT))


def event_url(event: dict) -> str:
    return f"/events/{event['id']}/"


def performer_name(performer: dict) -> str:
    return " ".join(filter(None, [performer.get("instrument"), performer_display_name(performer)])).strip()


def existing_artist_profile_ids(artists_by_id: dict[str, dict], root: Path) -> set[str]:
    """A link target must be both a current roster member and a generated page."""
    result = set()
    for artist_id in artists_by_id:
        if not re.fullmatch(r"[a-z0-9-]+", artist_id):
            continue
        path = root / "artists" / artist_id / "index.html"
        if not path.is_file():
            continue
        html = path.read_text(encoding="utf-8-sig")
        canonical = f'<link rel="canonical" href="{BASE_URL}/artists/{artist_id}/">'
        if "GENERATED: DOLPHIN ARTIST" in html and canonical in html:
            result.add(artist_id)
    return result


def json_ld(event: dict, artists_by_id: dict[str, dict], today: date | None = None,
            profile_ids: set[str] | None = None) -> str:
    occurrence = occurrence_status(event, today)
    end = event_end_date(event)
    start_date = event["date"] + (f"T{event['start']}:00+09:00" if event.get("start") else "")
    payload = {
        "@context": "https://schema.org",
        "@type": "MusicEvent",
        "name": event_public_title(event),
        "url": f"{BASE_URL}{event_url(event)}",
        "startDate": start_date,
        "eventAttendanceMode": "https://schema.org/OfflineEventAttendanceMode",
        "organizer": {"@type": "Organization", "@id": f"{BASE_URL}/#organizer", "name": "Jazz & Bar Dolphin", "url": f"{BASE_URL}/"},
        "location": {
            "@type": "MusicVenue",
            "@id": f"{BASE_URL}/#dolphin",
            "name": "Jazz & Bar Dolphin",
            "address": {
                "@type": "PostalAddress",
                "addressLocality": "金沢市",
                "addressRegion": "石川県",
                "postalCode": "920-0981",
                "streetAddress": "片町2-13-11 ミリオンビル4階",
                "addressCountry": "JP"
            }
        }
    }
    # A date-only end on the start day is misleading when there is an exact start time.
    # Do not invent an ending time; preserve explicit multi-day boundaries.
    if event.get("end_date") and end.isoformat() != event["date"]:
        payload["endDate"] = end.isoformat()
    if event.get("status") == "cancelled" or occurrence == "cancelled":
        payload["eventStatus"] = "https://schema.org/EventCancelled"
    elif not event_is_past(event, today):
        payload["eventStatus"] = "https://schema.org/EventScheduled"
        # Only expose an unambiguous published admission amount. Do not infer the
        # total with a drink minimum, pay-what-you-wish or a mixed-price condition.
        charge = re.fullmatch(r"(?:Charge|Music Charge|MC|チャージ)\s*:?\s*¥\s*([0-9]+(?:,[0-9]{3})*)", str(event.get("charge") or "").strip(), re.I)
        if charge:
            payload["offers"] = {
                "@type": "Offer", "name": "Published admission charge",
                "price": int(charge.group(1).replace(",", "")), "priceCurrency": "JPY",
                "url": f"{BASE_URL}{event_url(event)}"
            }
    if event.get("description"):
        payload["description"] = event["description"]
    flyer = event_flyer_path(event) if event.get("status") != "cancelled" else ""
    if flyer:
        payload["image"] = [f"{BASE_URL}{flyer}"]
    performers = []
    for performer in event.get("performers") or []:
        item = {"@type": "Person", "name": performer_display_name(performer) or performer_name(performer)}
        artist_id = performer_profile_id(performer, artists_by_id, profile_ids)
        if artist_id:
            item["url"] = f"{BASE_URL}/artists/{artist_id}/"
        performers.append(item)
    if occurrence == "held":
        # A confirmed event does not establish that each scheduled musician played.
        performers = []
        for i in actual_artist_ids(event, today):
            if i not in artists_by_id:
                continue
            item = {"@type": "Person", "name": artists_by_id[i]["artist_name"]}
            if profile_ids is None or i in profile_ids:
                item["url"] = f"{BASE_URL}/artists/{i}/"
            performers.append(item)
    elif occurrence == "cancelled":
        performers = []
    if performers:
        payload["performer"] = performers
    return json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")


def render_artist_profiles(profiles: list[dict]) -> str:
    if not profiles:
        return ""
    lines = [
        '<section class="event-extra event-profiles" aria-labelledby="event-profiles-title">',
        '<h2 id="event-profiles-title">出演者プロフィール</h2>',
    ]
    for profile in profiles:
        lines.append('<article class="event-profile">')
        lines.append(f'<h3>{escape(profile["name"])}</h3>')
        lines.extend(f'<p>{escape(paragraph)}</p>' for paragraph in profile["paragraphs"])
        lines.append('</article>')
    lines.append('</section>')
    return "\n".join(lines)


def render_cancelled_notice(event: dict, notice: dict) -> str:
    """Retain an approved cancellation at its original URL with no booking action or flyer."""
    canonical = f"{BASE_URL}{event_url(event)}"
    title = f"【中止 / Cancelled】{event_public_title(event)} | Jazz & Bar Dolphin 金沢"
    description = notice["ja"]
    cancelled_schema = json_ld(dict(event, description=description), {})
    return "\n".join([
        '<!-- GENERATED: DOLPHIN EVENT -->',
        '<!DOCTYPE html>', '<html lang="ja">', '<head>',
        '<meta charset="UTF-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1.0">',
        f'<title>{escape(title)}</title>',
        f'<meta name="description" content="{escape(description, quote=True)}">',
        f'<link rel="canonical" href="{escape(canonical, quote=True)}">',
        '<meta property="og:type" content="website">',
        f'<meta property="og:title" content="{escape(title, quote=True)}">',
        f'<meta property="og:description" content="{escape(description, quote=True)}">',
        f'<meta property="og:url" content="{escape(canonical, quote=True)}">',
        '<link rel="stylesheet" href="/style.css">',
        '<link rel="stylesheet" href="/event-page.css">',
        '<link rel="icon" type="image/png" href="/logo_new.png">',
        f'<script type="application/ld+json">{cancelled_schema}</script>',
        '</head>', '<body class="event-page">',
        '<main class="event-detail">',
        '<div class="event-copy">',
        '<p class="event-status">中止 / Cancelled</p>',
        f'<h1>{escape(event_public_title(event))}</h1>',
        f'<p class="event-description">{escape(description)}</p>',
        f'<p class="event-description" lang="en">{escape(notice["en"])}</p>',
        '<a class="event-action" href="/schedule.html">公演予定 / Schedule</a>',
        '</div>', '</main>', '</body>', '</html>',
    ])


def related_cancellation_notices(event: dict) -> str:
    """Only notices paired to this exact active event may appear here."""
    if not event_publishable(event, ROOT) or not EVENTS_FILE.is_file():
        return ""
    notices = []
    # Query the small tombstone ledger before loading the entire event database.
    items = load(ROOT / "data/publication_tombstones.json").get("events", []) if (ROOT / "data/publication_tombstones.json").is_file() else []
    related_ids = {item["event_id"] for item in items if (item.get("public_notice") or {}).get("related_event_id") == event["id"]}
    if not related_ids:
        return ""
    for candidate in load(EVENTS_FILE).get("events", []):
        if candidate["id"] not in related_ids:
            continue
        notice = public_cancellation_notice(candidate, ROOT)
        if notice and notice.get("related_event_id") == event["id"]:
            notices.append(
                '<section class="event-extra" aria-label="公演中止のお知らせ / Cancellation notice">'
                f'<p>{escape(notice["ja"])}</p><p lang="en">{escape(notice["en"])}</p>'
                f'<a href="{escape(event_url(candidate), quote=True)}">中止のお知らせ / Cancellation notice</a>'
                '</section>'
            )
    return "".join(notices)


def render(event: dict, artists_by_id: dict[str, dict], today: date | None = None,
           profile_ids: set[str] | None = None) -> str:
    start = date.fromisoformat(event["date"])
    end = event_end_date(event)
    is_past = event_is_past(event, today)
    occurrence = occurrence_status(event, today)
    canonical = f"{BASE_URL}{event_url(event)}"
    title = f"{event_public_title(event)} | Jazz & Bar Dolphin 金沢"
    date_text_for_description = f"{start.year}年{start.month}月{start.day}日"
    event_name_for_description = event_public_title(event)
    fallback = (
        f"{date_text_for_description}にJazz & Bar Dolphin（金沢）で予定されていた「{event_name_for_description}」の掲載記録。"
        if is_past else
        f"{date_text_for_description}、Jazz & Bar Dolphin（金沢）で開催予定の「{event_name_for_description}」。"
    )
    description = event.get("description") or fallback
    if occurrence == "held":
        description = f"{date_text_for_description}にJazz & Bar Dolphin（金沢）で開催を確認した「{event_name_for_description}」。"
    elif occurrence == "cancelled":
        description = f"{date_text_for_description}に予定されていた「{event_name_for_description}」は中止を確認しました。"
    flyer = event_flyer_path(event)
    og_image = f"{BASE_URL}{flyer}" if flyer else ""

    if flyer:
        media = f'<img class="event-flyer" src="{escape(flyer, quote=True)}" alt="{escape(event_public_title(event), quote=True)} Flyer">'
    else:
        media = '<div class="event-flyer-empty">No Image</div>'

    performers = []
    for performer in event.get("performers") or []:
        label = performer_name(performer)
        artist_id = performer_profile_id(performer, artists_by_id, profile_ids)
        if artist_id:
            performers.append(f'<li><a href="/artists/{escape(artist_id, quote=True)}/">{escape(label)}</a></li>')
        else:
            performers.append(f'<li>{escape(label)}</li>')
    performer_html = "".join(performers) or "<li>出演者情報は未登録です。</li>"

    date_text = f"{start.year}.{start.month:02d}.{start.day:02d}"
    if end != start:
        date_text += f" — {end.year}.{end.month:02d}.{end.day:02d}"

    meta = []
    if event.get("open"):
        meta.append(f"OPEN {event['open']}")
    if event.get("start"):
        meta.append(f"START {event['start']}")
    if event.get("charge"):
        meta.append(event["charge"])

    archive_data = event.get("archive") or {}
    extras = []
    if archive_data.get("comment"):
        extras.append(f'<section class="event-extra"><h2>Note</h2><p>{escape(archive_data["comment"])}</p></section>')
    if archive_data.get("setlist"):
        items = "".join(f"<li>{escape(str(item))}</li>" for item in archive_data["setlist"])
        extras.append(f'<section class="event-extra"><h2>Setlist</h2><ol>{items}</ol></section>')
    external = []
    for label, url in (("YOUTUBE", archive_data.get("youtube")), ("INSTAGRAM", archive_data.get("instagram"))):
        if url:
            external.append(f'<a href="{escape(url, quote=True)}" target="_blank" rel="noopener noreferrer">{label}</a>')
    for item in archive_data.get("external_links") or []:
        if isinstance(item, dict) and item.get("url"):
            external.append(f'<a href="{escape(item["url"], quote=True)}" target="_blank" rel="noopener noreferrer">{escape(item.get("label") or "LINK")}</a>')
    if external:
        extras.append(f'<section class="event-extra"><h2>Links</h2><div class="event-links">{"".join(external)}</div></section>')

    action = '<a class="event-action" href="/archive/">Back to Live Archive</a>' if is_past else f'<a class="event-action" href="/?event_id={quote(event["id"])}#reservation">Reservation</a> <a class="event-action" href="/en/?event_id={quote(event["id"])}#reservation" lang="en">Reserve in English</a>'
    status = "PAST LISTING" if is_past else "UPCOMING"
    description_html = f'<p class="event-description">{escape(event.get("description") or "")}</p>' if event.get("description") else ""
    if is_past:
        description_html = '<p class="event-description">過去の公演掲載情報です。実際の開催・出演を確認した記録とは限りません。</p>' + description_html
    occurrence_html = ""
    if occurrence == "held":
        status = "VERIFIED HELD｜開催確認済"
        description_html = '<p class="event-description">この公演の開催を確認しました。上記は掲載時の出演者情報で、実際の出演者は別途確認した範囲のみ表示します。</p>' + (f'<p class="event-description">{escape(event.get("description"))}</p>' if event.get("description") else "")
        actual = []
        for i in actual_artist_ids(event, today):
            if i not in artists_by_id:
                continue
            name = escape(artists_by_id[i]["artist_name"])
            if profile_ids is None or i in profile_ids:
                actual.append(f'<li><a href="/artists/{i}/">{name}</a></li>')
            else:
                actual.append(f'<li>{name}</li>')
        occurrence_html = '<section class="event-extra"><h2>Verified Performers｜確認済み出演者</h2>'
        occurrence_html += f'<ul class="event-performers">{"".join(actual)}</ul>' if actual else '<p>公開可能な確認済み出演者情報はありません。</p>'
        occurrence_html += '</section>'
    elif occurrence == "cancelled":
        status = "VERIFIED CANCELLED｜中止確認済"
        description_html = '<p class="event-description">この公演は中止を確認しました。上記は公演掲載時の情報です。</p>' + (f'<p class="event-description">{escape(event.get("description"))}</p>' if event.get("description") else "")
    extras_html = occurrence_html + "".join(extras)

    lines = [
        '<!-- GENERATED: DOLPHIN EVENT -->',
        '<!DOCTYPE html>',
        '<html lang="ja">',
        '<head>',
        '<meta charset="UTF-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1.0">',
        f'<title>{escape(title)}</title>',
        f'<meta name="description" content="{escape(description, quote=True)}">',
        f'<link rel="canonical" href="{canonical}">',
        '<meta property="og:type" content="website">',
        f'<meta property="og:title" content="{escape(title, quote=True)}">',
        f'<meta property="og:description" content="{escape(description, quote=True)}">',
        f'<meta property="og:url" content="{canonical}">',
        *([f'<meta property="og:image" content="{og_image}">'] if og_image else []),
        '<link rel="preconnect" href="https://fonts.googleapis.com">',
        '<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>',
        '<link href="https://fonts.googleapis.com/css2?family=Josefin+Sans:ital,wght@0,300;0,400;0,600;0,700;1,300;1,400&family=Noto+Sans+JP:wght@300;400;500&family=Lato:wght@300;400&display=swap" rel="stylesheet">',
        '<link rel="stylesheet" href="/style.css">',
        '<link rel="stylesheet" href="/event-types.css">',
        '<link rel="stylesheet" href="/event-page.css">',
        '<link rel="icon" type="image/png" href="/logo_new.png">',
        f'<script type="application/ld+json">{json_ld(event, artists_by_id, today, profile_ids)}</script>',
        '</head>',
        '<body class="event-page">',
        '<nav class="main-nav">',
        '<div class="logo"><a href="/">DOLPHIN</a></div>',
        '<div class="nav-right"><ul class="nav-links">',
        '<li><a href="/">Home</a></li><li><a href="/schedule.html">Schedule</a></li><li><a href="/artists/">Artists</a></li><li><a href="/archive/">Archive</a></li>',
        '</ul><button class="menu-toggle" aria-label="Toggle Menu"><span class="bar"></span><span class="bar"></span><span class="bar"></span></button></div>',
        '</nav>',
        '<main class="event-detail">',
        '<div class="event-detail-grid">',
        f'<div class="event-media">{media}</div>',
        '<div class="event-copy">',
        f'<div class="event-status-row"><span class="event-type-inline">{event_type_label(event)}</span><span class="event-status">{status}</span></div>',
        f'<p class="event-date">{date_text}</p>',
        f'<h1>{escape(event_public_title(event))}</h1>',
        f'<p class="event-meta">{escape(" / ".join(meta))}</p>',
        *(['<p class="event-description">公演掲載時の出演者 / Listed performers</p>'] if occurrence != "unknown" else []),
        f'<ul class="event-performers">{performer_html}</ul>',
    ]
    if not is_past and re.search(r"\b2\s*Order\s*Minimum\b", event.get("charge") or "", re.I):
        lines.append('<p class="event-description">2オーダー制：お一人につきドリンク・フードいずれも対象で2品。ミュージックチャージとは別途精算です。<br><span lang="en">Two items per person: food and drinks both count toward the 2-order minimum; items are charged separately from admission. Any separately listed student drink minimum still applies.</span></p>')
    if description_html:
        lines.append(description_html)
    notice_html = related_cancellation_notices(event)
    if notice_html:
        lines.append(notice_html)
    lines.extend([action, '</div>', '</div>'])
    profiles_html = render_artist_profiles(event.get("artist_profiles") or [])
    if profiles_html:
        if occurrence != "unknown":
            profiles_html = profiles_html.replace("出演者プロフィール", "公演掲載時の出演者プロフィール")
        lines.append(profiles_html)
    if extras_html:
        lines.append(extras_html)
    lines.extend(['</main>', '<script src="/script.js"></script>', '</body>', '</html>'])
    return "\n".join(lines)


def main() -> None:
    all_events = load(EVENTS_FILE).get("events", [])
    events = [event for event in all_events if event_publishable(event, ROOT)]
    notices = [(event, notice) for event in all_events
               if (notice := public_cancellation_notice(event, ROOT)) is not None]
    artists = load(ARTISTS_FILE).get("artists", [])
    artists_by_id = {artist["id"]: artist for artist in artists}
    profile_ids = existing_artist_profile_ids(artists_by_id, ROOT)
    validate_occurrences(all_events, ROOT)
    EVENTS_DIR.mkdir(exist_ok=True)

    valid = {event["id"] for event in events} | {event["id"] for event, _ in notices}
    for child in EVENTS_DIR.iterdir():
        if child.is_dir() and child.name not in valid:
            marker = child / "index.html"
            if marker.exists() and "GENERATED: DOLPHIN EVENT" in marker.read_text(encoding="utf-8-sig"):
                shutil.rmtree(child)

    for event in events:
        target = EVENTS_DIR / event["id"]
        target.mkdir(exist_ok=True)
        (target / "index.html").write_text(render(event, artists_by_id, profile_ids=profile_ids), encoding="utf-8")

    for event, notice in notices:
        target = EVENTS_DIR / event["id"]
        target.mkdir(exist_ok=True)
        (target / "index.html").write_text(render_cancelled_notice(event, notice), encoding="utf-8")


if __name__ == "__main__":
    main()
