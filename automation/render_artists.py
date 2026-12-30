from __future__ import annotations

from publication_guard import event_publishable, is_tombstoned
from event_utils import current_jst_date, event_end_date, event_public_title, actual_artist_ids, validate_occurrences

import json
import re
import shutil
import unicodedata
from datetime import date
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ARTISTS_FILE = ROOT / "data" / "artists.json"
EVENTS_FILE = ROOT / "data" / "events.json"
ARTISTS_DIR = ROOT / "artists"
EVENTS_DIR = ROOT / "events"
INDEX_FILE = ROOT / "index.html"
SCHEDULE_FILE = ROOT / "schedule.html"
ARCHIVE_FILE = ROOT / "archive.html"
BASE_URL = "https://www.bardolphin-kanazawa.com"

INSTRUMENT_ORDER = ["Vocal", "Piano", "Guitar", "Bass", "Drums", "Sax", "Trumpet", "Trombone", "Violin", "Electronics", "Other"]
EVENT_TYPE_LABELS = {
    "live": "LIVE",
    "session": "SESSION",
    "live_session": "LIVE & SESSION",
}


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def normalize_name(value: str) -> str:
    return unicodedata.normalize("NFKC", value or "").strip().casefold()


def compact_name(value: str) -> str:
    """Match exact public names independent of whitespace, not fuzzy identity."""
    return "".join(normalize_name(value).split())


def load_artists() -> list[dict]:
    artists = load_json(ARTISTS_FILE).get("artists", [])
    ids: set[str] = set()
    names: set[str] = set()
    aliases: dict[str, str] = {}
    for artist in artists:
        for key in (
            "id", "artist_name", "artist_name_en", "instrument", "photo", "profile",
            "website", "instagram", "youtube", "appearances"
        ):
            if key not in artist:
                raise ValueError(f"Artist missing required field: {key}")
        if not re.fullmatch(r"[a-z0-9-]+", artist["id"]):
            raise ValueError(f"Invalid artist id: {artist['id']}")
        if artist["id"] in ids:
            raise ValueError(f"Duplicate artist id: {artist['id']}")
        ids.add(artist["id"])

        canonical = normalize_name(artist["artist_name"])
        if canonical in names:
            raise ValueError(f"Duplicate artist name: {artist['artist_name']}")
        names.add(canonical)
        for name in [artist["artist_name"], artist["artist_name_en"], *artist.get("event_name_aliases", [])]:
            key = compact_name(name)
            if not key:
                continue
            if key in aliases and aliases[key] != artist["id"]:
                raise ValueError(f"Ambiguous artist identity: {name}")
            aliases[key] = artist["id"]

        for appearance in artist.get("appearances", []):
            date.fromisoformat(appearance["date"])
    return artists


def load_events() -> list[dict]:
    if not EVENTS_FILE.exists():
        return []
    return load_json(EVENTS_FILE).get("events", [])


def artist_event_ids(event: dict) -> list[str]:
    ids = list(event.get("artist_ids") or [])
    for performer in event.get("performers") or []:
        artist_id = performer.get("artist_id")
        if artist_id and artist_id not in ids:
            ids.append(artist_id)
    return ids


def event_url(event: dict) -> str:
    return f"/events/{event['id']}/"


def merged_appearances(artist: dict, events: list[dict]) -> list[dict]:
    appearances = []
    by_url = {event_url(event): event for event in events}
    by_key = {}
    for event in events:
        for title in {event["title"], event_public_title(event)}:
            by_key.setdefault((event["date"], title), []).append(event)
    seen_ids = set()
    seen = set()
    for original in artist.get("appearances") or []:
        item = dict(original)
        key = (item.get("date"), item.get("event_title"))
        matching = by_key.get(key, [])
        event = by_url.get(item.get("event_url")) or (matching[0] if len(matching) == 1 else None)
        # A cancelled, draft or tombstoned canonical event cannot be revived by a legacy appearance.
        legacy_id = (item.get("event_url") or "").removeprefix("/events/").removesuffix("/")
        if is_tombstoned({"id": legacy_id, "date": item.get("date"), "title": item.get("event_title")}, ROOT):
            continue
        if event is not None and not event_publishable(event, ROOT):
            continue
        if event is None and matching and not any(event_publishable(e, ROOT) for e in matching):
            continue
        if event is not None:
            if event["id"] in seen_ids:
                continue
            item["event_id"] = event["id"]
            item["end_date"] = event_end_date(event).isoformat()
            item["event_url"] = event_url(event)
            seen_ids.add(event["id"])
        elif key in seen:
            continue
        appearances.append(item)
        seen.add(key)
    event_names = {compact_name(name) for name in [artist["artist_name"], artist["artist_name_en"], *artist.get("event_name_aliases", [])] if name}
    reviewed_event_ids = set(artist.get("event_ids") or [])
    for event in events:
        if not event_publishable(event, ROOT):
            continue
        # Events are the canonical public source. Explicit IDs win; exact-name
        # matching fills legacy omissions without altering flyer fact fingerprints.
        linked = artist["id"] in artist_event_ids(event) or event["id"] in reviewed_event_ids
        named = any(not performer.get("artist_id") and compact_name(performer.get("name", "")) in event_names
                    for performer in event.get("performers") or [])
        if not (linked or named):
            continue
        if event["id"] in seen_ids:
            continue
        appearances.append({
            "date": event["date"],
            "end_date": event_end_date(event).isoformat(),
            "event_id": event["id"],
            "event_title": event_public_title(event),
            "event_url": event_url(event),
        })
        seen_ids.add(event["id"])
    appearances.sort(key=lambda item: item["date"], reverse=True)
    return appearances


def root_asset(path: str) -> str:
    if not path:
        return "/logo_new.png"
    if path.startswith(("http://", "https://", "/")):
        return path
    return "/" + path.lstrip("/")


def initials(artist: dict) -> str:
    source = artist.get("artist_name_en") or artist.get("artist_name") or "D"
    words = [word for word in re.split(r"\s+", source.strip()) if word]
    if len(words) >= 2:
        return escape((words[0][0] + words[-1][0]).upper())
    return escape(source[:2].upper())


def nav_html(active: str = "") -> str:
    def item(label: str, href: str, key: str) -> str:
        class_attr = ' class="active"' if active == key else ""
        return f'<li><a href="{href}"{class_attr}>{label}</a></li>'
    return "\n".join([
        item("Home", "/", "home"),
        item("Schedule", "/schedule.html", "schedule"),
        item("Artists", "/artists/", "artists"),
        item("Archive", "/archive.html", "archive"),
    ])


def shell_head(title: str, description: str, canonical: str, og_image: str, extra_css: str = "") -> str:
    return f'''<!DOCTYPE html>
<html lang="ja">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{escape(title)}</title>
    <meta name="description" content="{escape(description, quote=True)}">
    <link rel="canonical" href="{escape(canonical, quote=True)}">
    <meta property="og:type" content="website">
    <meta property="og:title" content="{escape(title, quote=True)}">
    <meta property="og:description" content="{escape(description, quote=True)}">
    <meta property="og:url" content="{escape(canonical, quote=True)}">
    <meta property="og:image" content="{escape(og_image, quote=True)}">
    <link rel="preconnect" href="https://fonts.googleapis.com">
    <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
    <link href="https://fonts.googleapis.com/css2?family=Josefin+Sans:ital,wght@0,300;0,400;0,600;0,700;1,300;1,400&family=Noto+Sans+JP:wght@300;400;500&family=Lato:wght@300;400&display=swap" rel="stylesheet">
    <link rel="stylesheet" href="/style.css">
    <link rel="stylesheet" href="/artists.css">
    {extra_css}
    <link rel="icon" type="image/png" href="/logo_new.png">
</head>'''


def nav_block(active: str = "") -> str:
    return f'''<nav class="main-nav">
    <div class="logo"><a href="/">DOLPHIN</a></div>
    <div class="nav-right">
        <ul class="nav-links">
            {nav_html(active)}
        </ul>
        <button class="menu-toggle" aria-label="Toggle Menu">
            <span class="bar"></span><span class="bar"></span><span class="bar"></span>
        </button>
    </div>
</nav>'''


def instagram_link(artist: dict) -> str:
    url = (artist.get("instagram") or "").strip()
    if not re.fullmatch(r"https://www\.instagram\.com/[A-Za-z0-9_.]+/?", url):
        return ""
    name = escape(artist["artist_name"], quote=True)
    return f'<a class="artist-instagram-link" href="{escape(url, quote=True)}" target="_blank" rel="noopener noreferrer" aria-label="{name}のInstagramを開く（新しいタブ）">Instagram <span aria-hidden="true">↗</span></a>'


def render_artist_card(artist: dict, appearance_count: int) -> str:
    photo = artist.get("photo") or ""
    if photo:
        media = f'<img src="{escape(root_asset(photo), quote=True)}" alt="{escape(artist["artist_name"], quote=True)}">'
    else:
        media = f'<div class="artist-photo-placeholder" aria-label="Photo pending">{initials(artist)}</div>'
    search_text = " ".join([artist["artist_name"], artist.get("artist_name_en", ""), artist.get("instrument", ""), *artist.get("event_name_aliases", [])])
    instagram = instagram_link(artist)
    instagram_html = f"\n    {instagram}" if instagram else ""
    return f'''<article class="artist-card" data-artist-card data-instrument="{escape(artist['instrument'].upper(), quote=True)}" data-search="{escape(search_text, quote=True)}">
    <a class="artist-card-link" href="/artists/{escape(artist['id'], quote=True)}/">
        <div class="artist-card-media">{media}</div>
        <div class="artist-card-meta">
            <h2 class="artist-card-name">{escape(artist['artist_name'])}</h2>
            <p class="artist-card-en">{escape(artist.get('artist_name_en') or '')}</p>
            <p class="artist-card-instrument">{escape(artist['instrument'])}</p>
            <p class="artist-card-count">{appearance_count} listed event{'s' if appearance_count != 1 else ''}</p>
        </div>
    </a>{instagram_html}
</article>'''


def render_artists_index(artists: list[dict], events: list[dict]) -> str:
    available = {artist["instrument"] for artist in artists}
    filter_buttons = ['<button class="artist-filter active" type="button" data-artist-filter="ALL" aria-pressed="true">All</button>']
    ordered_instruments = INSTRUMENT_ORDER + sorted(available.difference(INSTRUMENT_ORDER), key=str.casefold)
    for instrument in ordered_instruments:
        if instrument in available:
            filter_buttons.append(
                f'<button class="artist-filter" type="button" data-artist-filter="{escape(instrument.upper(), quote=True)}" aria-pressed="false">{escape(instrument.upper())}</button>'
            )
    cards = "\n".join(render_artist_card(artist, len(merged_appearances(artist, events))) for artist in artists)
    title = "Artists | Jazz & Bar Dolphin 金沢"
    description = "Jazz & Bar Dolphin（金沢）の過去の公演掲載記録・出演予定のミュージシャン。公演の記録と予定をご覧いただけます。"
    canonical = f"{BASE_URL}/artists/"
    return f'''<!-- GENERATED: DOLPHIN ARTISTS INDEX -->
{shell_head(title, description, canonical, f'{BASE_URL}/logo_new.png')}
<body class="artists-page">
{nav_block('artists')}
<header class="artists-hero">
    <div class="artists-hero-inner">
        <p class="artists-kicker">Dolphin Music Archive</p>
        <h1 class="artists-title">Artists</h1>
        <p class="artists-lead">Dolphinの過去の公演掲載記録・出演予定に登場するミュージシャン。公演の記録と予定をご覧いただけます。</p>
    </div>
</header>
<main class="artists-main">
    <div class="artists-tools">
        <input class="artist-search" type="search" placeholder="名前で検索" aria-label="アーティストを名前で検索" data-artist-search>
        <div class="artist-filter-list" aria-label="楽器・パートで絞り込み">{' '.join(filter_buttons)}</div>
    </div>
    <div class="artists-grid">{cards}</div>
    <p class="artists-empty" data-artists-empty>該当するアーティストはありません。</p>
</main>
<script src="/script.js"></script>
<script src="/artists.js"></script>
</body>
</html>
'''


def artist_json_ld(artist: dict, canonical: str) -> str:
    payload: dict = {
        "@context": "https://schema.org",
        "@type": "Person",
        "name": artist["artist_name"],
        "url": canonical,
    }
    if artist.get("artist_name_en"):
        payload["alternateName"] = artist["artist_name_en"]
    if artist.get("photo"):
        payload["image"] = f"{BASE_URL}{root_asset(artist['photo'])}"
    same_as = [artist.get("website"), artist.get("instagram"), artist.get("youtube")]
    same_as = [url for url in same_as if url]
    if same_as:
        payload["sameAs"] = same_as
    return json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")


def render_artist_detail(artist: dict, events: list[dict], today: date | None = None) -> str:
    appearances = merged_appearances(artist, events)
    today = today or current_jst_date()
    canonical = f"{BASE_URL}/artists/{artist['id']}/"
    title = f"{artist['artist_name']} | Artists | Jazz & Bar Dolphin 金沢"
    description_parts = [artist["artist_name"]]
    if artist.get("instrument"):
        description_parts.append(artist["instrument"])
    description = " / ".join(description_parts) + "。Jazz & Bar Dolphin（金沢）での過去の公演掲載記録と出演予定を掲載しています。"
    og_image = f"{BASE_URL}{root_asset(artist.get('photo') or 'logo_new.png')}"

    if artist.get("photo"):
        photo_html = f'<img src="{escape(root_asset(artist["photo"]), quote=True)}" alt="{escape(artist["artist_name"], quote=True)}">'
    else:
        photo_html = f'<div class="artist-photo-placeholder" aria-label="Photo pending">{initials(artist)}</div>'

    profile = escape(artist.get("profile") or "")
    profile_html = profile if profile else "プロフィールは準備中です。"
    profile_class = "artist-profile" if profile else "artist-profile is-empty"

    past_html = []
    upcoming_html = []
    for item in appearances:
        d = date.fromisoformat(item["date"])
        end = date.fromisoformat(item.get("end_date") or item["date"])
        date_label = f"{d.year}.{d.month:02d}.{d.day:02d}"
        if end != d:
            date_label += f" — {end.year}.{end.month:02d}.{end.day:02d}"
        if item.get("event_url"):
            title_html = f'<a href="{escape(item["event_url"], quote=True)}">{escape(item["event_title"])}</a>'
        else:
            title_html = escape(item["event_title"])
        line = f'<li class="appearance-item"><time class="appearance-date" datetime="{item["date"]}">{date_label}</time><div class="appearance-title">{title_html}</div></li>'
        if end < today:
            past_html.append(line)
        elif item.get("event_id"):
            upcoming_html.append(line)
    upcoming_html.reverse()
    empty = '<li class="appearance-item"><div class="appearance-title">掲載公演はありません。</div></li>'
    past_html = past_html or [empty]
    upcoming_html = upcoming_html or [empty]

    # Actual appearances come solely from explicit, individually verified IDs.
    verified = []
    for event in events:
        if artist["id"] not in actual_artist_ids(event, today) or not event_publishable(event, ROOT):
            continue
        verified.append(event)
    verified.sort(key=lambda event: (event["date"], event["id"]), reverse=True)
    verified_html = ""
    if verified:
        lines = "".join(
            f'<li class="appearance-item"><time class="appearance-date" datetime="{event["date"]}">{event["date"]}</time>'
            f'<div class="appearance-title"><a href="{escape(event_url(event), quote=True)}">{escape(event_public_title(event))}</a></div></li>'
            for event in verified)
        verified_html = ('<h2 class="artist-section-title">Verified Performances｜確認済み出演実績</h2>'
                         f'<ul class="appearance-list">{lines}</ul>')
    links = []
    for label, key in (("WEBSITE", "website"), ("Instagram", "instagram"), ("YOUTUBE", "youtube")):
        if key == "instagram":
            instagram = instagram_link(artist)
            if instagram:
                links.append(instagram)
        elif artist.get(key):
            links.append(f'<a href="{escape(artist[key], quote=True)}" target="_blank" rel="noopener noreferrer">{label}</a>')
    links_html = "".join(links) if links else '<span style="color:#666;font-size:.82rem;">External links are not registered.</span>'

    return f'''<!-- GENERATED: DOLPHIN ARTIST -->
{shell_head(title, description, canonical, og_image)}
<body class="artist-detail-page">
{nav_block('artists')}
<header class="artist-detail-hero">
    <div class="artist-detail-inner artist-detail-grid">
        <div class="artist-detail-photo">{photo_html}</div>
        <div>
            <p class="artist-eyebrow">Dolphin Artists Archive</p>
            <h1 class="artist-detail-name">{escape(artist['artist_name'])}</h1>
            <p class="artist-detail-name-en">{escape(artist.get('artist_name_en') or '')}</p>
            <p class="artist-detail-instrument">{escape(artist['instrument'])}</p>
        </div>
    </div>
</header>
<main class="artist-detail-content">
    <section>
        <h2 class="artist-section-title">Profile</h2>
        <p class="{profile_class}">{profile_html}</p>
        <div style="margin-top:2.5rem;">
            <h2 class="artist-section-title">Links</h2>
            <div class="artist-links">{links_html}</div>
        </div>
        <a class="artist-back" href="/artists/">← VIEW ALL ARTISTS</a>
    </section>
    <section>
        <h2 class="artist-section-title">Upcoming Shows｜今後の出演予定</h2>
        <ul class="appearance-list">{''.join(upcoming_html)}</ul>
        <h2 class="artist-section-title">Past Listings｜過去の公演掲載記録</h2>
        <p>過去の日付の掲載情報です。実際の開催・出演を確認した記録とは限りません。</p>
        <ul class="appearance-list">{''.join(past_html)}</ul>{verified_html}
    </section>
</main>
<script type="application/ld+json">{artist_json_ld(artist, canonical)}</script>
<script src="/script.js"></script>
</body>
</html>
'''


def event_type_label(event: dict) -> str:
    value = event.get("event_type") or event.get("type") or "live"
    if value in EVENT_TYPE_LABELS:
        return EVENT_TYPE_LABELS[value]
    legacy = str(value).upper().replace("&", " & ")
    if "LIVE" in legacy and "SESSION" in legacy:
        return "LIVE & SESSION"
    if "SESSION" in legacy:
        return "SESSION"
    return "LIVE"


def render_event_detail(event: dict, artists_by_id: dict[str, dict],
                        profile_ids: set[str] | None = None) -> str:
    # One canonical event renderer owns media, OG and JSON-LD decisions.
    from render_event_pages import render
    return render(event, artists_by_id, profile_ids=profile_ids)


def write_generated_pages(artists: list[dict], events: list[dict]) -> None:
    validate_occurrences(events, ROOT)
    ARTISTS_DIR.mkdir(exist_ok=True)
    (ARTISTS_DIR / "index.html").write_text(render_artists_index(artists, events), encoding="utf-8")

    valid_ids = {artist["id"] for artist in artists}
    for child in ARTISTS_DIR.iterdir():
        if child.is_dir() and child.name not in valid_ids:
            marker = child / "index.html"
            if marker.exists() and "GENERATED: DOLPHIN ARTIST" in marker.read_text(encoding="utf-8-sig"):
                shutil.rmtree(child)

    for artist in artists:
        target = ARTISTS_DIR / artist["id"]
        target.mkdir(exist_ok=True)
        (target / "index.html").write_text(render_artist_detail(artist, events), encoding="utf-8")

    EVENTS_DIR.mkdir(exist_ok=True)
    artists_by_id = {artist["id"]: artist for artist in artists}
    from render_event_pages import existing_artist_profile_ids
    profile_ids = existing_artist_profile_ids(artists_by_id, ROOT)
    valid_event_ids = {event["id"] for event in events if event_publishable(event, ROOT)}
    for child in EVENTS_DIR.iterdir():
        if child.is_dir() and child.name not in valid_event_ids:
            marker = child / "index.html"
            if marker.exists() and "GENERATED: DOLPHIN EVENT" in marker.read_text(encoding="utf-8-sig"):
                shutil.rmtree(child)
    for event in events:
        if not event_publishable(event, ROOT):
            continue
        target = EVENTS_DIR / event["id"]
        target.mkdir(exist_ok=True)
        (target / "index.html").write_text(render_event_detail(event, artists_by_id, profile_ids), encoding="utf-8")


def ensure_artists_nav(path: Path) -> None:
    if not path.exists():
        return
    html = path.read_text(encoding="utf-8-sig")
    nav_match = re.search(r'(<ul class="nav-links">)(.*?)(</ul>)', html, re.S)
    if not nav_match:
        return
    if re.search(r'href=["\']/artists/?["\']', nav_match.group(0)):
        return
    new_block = nav_match.group(1) + nav_match.group(2) + '\n                <li><a href="/artists/">Artists</a></li>\n            ' + nav_match.group(3)
    html = html[:nav_match.start()] + new_block + html[nav_match.end():]
    path.write_text(html, encoding="utf-8")


def ensure_feature_slot() -> None:
    if not INDEX_FILE.exists():
        return
    html = INDEX_FILE.read_text(encoding="utf-8-sig")
    marker = "<!-- ARTISTS FEATURE SLOT: set featured=true in data/artists.json to activate -->"
    if marker in html:
        return
    schedule_end = html.find("</section>", html.find('id="schedule-preview"'))
    if schedule_end < 0:
        return
    schedule_end += len("</section>")
    html = html[:schedule_end] + "\n\n    " + marker + html[schedule_end:]
    INDEX_FILE.write_text(html, encoding="utf-8")


def main() -> None:
    artists = load_artists()
    events = load_events()

    known_ids = {artist["id"] for artist in artists}
    for event in events:
        for artist_id in artist_event_ids(event):
            if artist_id not in known_ids:
                raise ValueError(f"Event {event.get('id')} references unknown artist: {artist_id}")

    write_generated_pages(artists, events)
    for path in (INDEX_FILE, SCHEDULE_FILE, ARCHIVE_FILE):
        ensure_artists_nav(path)
    ensure_feature_slot()


if __name__ == "__main__":
    main()
