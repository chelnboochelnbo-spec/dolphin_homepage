from __future__ import annotations

import json
import re
from datetime import date
from html import escape
from pathlib import Path

from event_utils import event_is_past, event_type_label, normalize_event_type, performer_display_name, event_public_title, occurrence_status
from publication_guard import event_publishable, verified_flyer_path

ROOT = Path(__file__).resolve().parents[1]
EVENTS_FILE = ROOT / "data" / "events.json"
ARCHIVE_DIR = ROOT / "archive"
ARCHIVE_ALIAS = ROOT / "archive.html"
INDEX_FILE = ROOT / "index.html"
BASE_URL = "https://www.bardolphin-kanazawa.com"


def load_events() -> list[dict]:
    payload = json.loads(EVENTS_FILE.read_text(encoding="utf-8-sig"))
    return [event for event in payload.get("events", []) if event_publishable(event, ROOT)]


def root_asset(path: str) -> str:
    if not path:
        return ""
    if path.startswith(("http://", "https://", "/")):
        return path
    return "/" + path.lstrip("/")


def event_flyer_path(event: dict) -> str:
    return root_asset(verified_flyer_path(event, ROOT))


def performer_labels(event: dict) -> list[str]:
    labels = []
    for performer in event.get("performers") or []:
        label = " ".join(filter(None, [performer.get("instrument"), performer_display_name(performer)])).strip()
        if label:
            labels.append(label)
    return labels


def time_label(event: dict) -> str:
    bits = []
    if event.get("open"):
        bits.append(f"Open {event['open']}")
    if event.get("start"):
        bits.append(f"Start {event['start']}")
    return " / ".join(bits)


def event_url(event: dict) -> str:
    return f"/events/{event['id']}/"


def event_card(event: dict, today: date | None = None) -> str:
    occurrence = occurrence_status(event, today)
    start = date.fromisoformat(event["date"])
    end_raw = event.get("end_date")
    if end_raw and end_raw != event["date"]:
        end = date.fromisoformat(end_raw)
        date_text = f"{start.month:02d}.{start.day:02d} — {end.month:02d}.{end.day:02d}"
    else:
        date_text = f"{start.month:02d}.{start.day:02d}"

    performers = performer_labels(event)
    search_text = " ".join([event_public_title(event), *performers]).strip()
    flyer = event_flyer_path(event)
    if flyer:
        media = (
            f'<a class="archive-card-media" href="{event_url(event)}">'
            f'<img src="{escape(flyer, quote=True)}" alt="{escape(event_public_title(event), quote=True)} Flyer" loading="lazy">'
            f'</a>'
        )
        card_class = "archive-card"
    else:
        media = ""
        card_class = "archive-card no-image"

    meta = []
    t = time_label(event)
    if t:
        meta.append(f'<span>{escape(t)}</span>')
    if event.get("charge"):
        meta.append(f'<span>{escape(event["charge"])}</span>')

    performers_html = ""
    if performers:
        performers_html = f'<p class="archive-card-performers">{escape(" / ".join(performers))}</p>'

    card_lines = [
        f'<article class="{card_class}" data-event-id="{escape(event["id"], quote=True)}" data-archive-card data-year="{start.year}" data-event-type="{normalize_event_type(event)}" data-search="{escape(search_text, quote=True)}">',
    ]
    if media:
        card_lines.append(media)
    card_lines.extend([
        '<div class="archive-card-body">',
        '<div class="archive-card-topline">',
        f'<time datetime="{event["date"]}" class="archive-card-date">{date_text}</time>',
        f'<span class="archive-type">{event_type_label(event)}</span>',
        '</div>',
        f'<h2 class="archive-card-title"><a href="{event_url(event)}">{escape(event_public_title(event))}</a></h2>',
    ])
    if occurrence != "unknown":
        label = "開催確認済 / Verified held" if occurrence == "held" else "中止確認済 / Verified cancelled"
        card_lines.append(f'<p class="archive-card-performers">{label}</p>')
        if performers_html:
            card_lines.append('<p class="archive-card-performers">公演掲載時の出演者 / Listed performers</p>')
    if performers_html:
        card_lines.append(performers_html)
    card_lines.extend([
        f'<div class="archive-card-meta">{"".join(meta)}</div>',
        f'<a class="archive-card-link" href="{event_url(event)}">View Event</a>',
        '</div>',
        '</article>',
    ])
    return "\n".join(card_lines)


def render_archive(events: list[dict], today: date | None = None) -> str:
    past = sorted(
        (event for event in events if event_publishable(event, ROOT) and event_is_past(event, today)),
        key=lambda event: (event.get("end_date") or event["date"], event["date"], event["title"]),
        reverse=True,
    )
    years = sorted({date.fromisoformat(event["date"]).year for event in past}, reverse=True)

    year_controls = ""
    if len(years) > 1:
        buttons = ['<button type="button" class="archive-filter active" data-archive-year="ALL">All Years</button>']
        buttons.extend(
            f'<button type="button" class="archive-filter" data-archive-year="{year}">{year}</button>'
            for year in years
        )
        year_controls = f'<div class="archive-filter-group archive-year-filters" aria-label="年で絞り込み">{"".join(buttons)}</div>'

    type_controls = (
        '<div class="archive-filter-group" aria-label="イベントタイプで絞り込み">'
        '<button type="button" class="archive-filter active" data-archive-type="ALL">All</button>'
        '<button type="button" class="archive-filter" data-archive-type="live">Live</button>'
        '<button type="button" class="archive-filter" data-archive-type="session">Session</button>'
        '<button type="button" class="archive-filter" data-archive-type="live_session">LIVE &amp; SESSION</button>'
        '</div>'
    )
    controls_html = "\n        ".join(control for control in (year_controls, type_controls) if control)

    sections = []
    for year in years:
        cards = "\n".join(
            event_card(event, today) for event in past if date.fromisoformat(event["date"]).year == year
        )
        sections.append(f'''<section class="archive-year" data-archive-year-section="{year}">
    <h2 class="archive-year-title">{year}</h2>
    <div class="archive-grid">{cards}</div>
</section>''')

    if not sections:
        sections.append('<p class="archive-empty-state">過去の公演掲載記録はこれからここに蓄積されていきます。</p>')

    title = "Live Archive | Jazz & Bar Dolphin 金沢"
    description = "Jazz & Bar Dolphin（金沢）の過去のライブ・セッション掲載記録。予定日を過ぎた公演情報を掲載しています。実際の開催・出演を確認した記録とは限りません。"
    canonical = f"{BASE_URL}/archive/"
    return f'''<!-- GENERATED: DOLPHIN LIVE ARCHIVE -->
<!DOCTYPE html>
<html lang="ja">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{escape(title)}</title>
    <meta name="description" content="{escape(description, quote=True)}">
    <link rel="canonical" href="{canonical}">
    <meta property="og:type" content="website">
    <meta property="og:title" content="{escape(title, quote=True)}">
    <meta property="og:description" content="{escape(description, quote=True)}">
    <meta property="og:url" content="{canonical}">
    <meta property="og:image" content="{BASE_URL}/logo_new.png">
    <link rel="preconnect" href="https://fonts.googleapis.com">
    <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
    <link href="https://fonts.googleapis.com/css2?family=Josefin+Sans:ital,wght@0,300;0,400;0,600;0,700;1,300;1,400&family=Noto+Sans+JP:wght@300;400;500&family=Lato:wght@300;400&display=swap" rel="stylesheet">
    <link rel="stylesheet" href="/style.css">
    <link rel="stylesheet" href="/archive.css">
    <link rel="icon" type="image/png" href="/logo_new.png">
</head>
<body class="live-archive-page">
<nav class="main-nav">
    <div class="logo"><a href="/">DOLPHIN</a></div>
    <div class="nav-right">
        <ul class="nav-links">
            <li><a href="/">Home</a></li>
            <li><a href="/schedule.html">Schedule</a></li>
            <li><a href="/artists/">Artists</a></li>
            <li><a href="/archive/" class="active">Archive</a></li>
        </ul>
        <button class="menu-toggle" aria-label="Toggle Menu">
            <span class="bar"></span><span class="bar"></span><span class="bar"></span>
        </button>
    </div>
</nav>

<header class="archive-hero">
    <div class="archive-inner">
        <p class="archive-kicker">Dolphin Music History</p>
        <h1>Live Archive</h1>
        <p class="archive-lead">過去の公演掲載記録。予定日を過ぎたライブやセッションの情報を時系列でご覧いただけます。実際の開催・出演を確認した記録とは限りません。</p>
    </div>
</header>

<main class="archive-main">
    <div class="archive-tools">
        <input type="search" class="archive-search" placeholder="イベント名・アーティスト名で検索" aria-label="アーカイブを検索" data-archive-search>
        {controls_html}
    </div>
    {''.join(sections)}
    <p class="archive-no-results" data-archive-empty>該当するイベントはありません。</p>
</main>

<script src="/script.js"></script>
<script src="/archive.js"></script>
</body>
</html>
'''


def ensure_home_archive_link() -> None:
    if not INDEX_FILE.exists():
        return
    html = INDEX_FILE.read_text(encoding="utf-8-sig")
    marker = '<a href="/archive/" class="lineup-archive-link">Live Archive</a>'
    if marker in html:
        return
    target = re.search(
        r'(<a href="schedule\.html" class="lineup-reserve-btn">View Full Lineup</a>)',
        html,
    )
    if not target:
        return
    replacement = target.group(1) + '\n                <a href="/archive/" class="lineup-archive-link">Live Archive</a>'
    html = html[:target.start()] + replacement + html[target.end():]
    INDEX_FILE.write_text(html, encoding="utf-8")


def main() -> None:
    events = load_events()
    html = render_archive(events)
    ARCHIVE_DIR.mkdir(exist_ok=True)
    (ARCHIVE_DIR / "index.html").write_text(html, encoding="utf-8")
    ARCHIVE_ALIAS.write_text(html, encoding="utf-8")
    ensure_home_archive_link()


if __name__ == "__main__":
    main()
