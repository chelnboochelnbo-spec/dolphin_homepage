"""Render truthful search metadata and the crawlable visitor event list.

Event data, operating rules and cancellation tombstones remain authoritative.
The generated snapshot supplements, not replaces, the live booking UI.
"""
from __future__ import annotations

import hashlib
import json
import re
import xml.etree.ElementTree as ET
from datetime import date, timedelta
from html import escape
from pathlib import Path
from urllib.parse import quote

from event_utils import current_jst_date, event_end_date, performer_display_name, event_public_title, occurrence_status, validate_occurrences
from publication_guard import event_publishable
from render_operating_schedule import preview_labels, regular_closure, validate_operations

ROOT = Path(__file__).resolve().parents[1]
BASE = "https://www.bardolphin-kanazawa.com"
SITEMAP_NS = "http://www.sitemaps.org/schemas/sitemap/0.9"
XHTML_NS = "http://www.w3.org/1999/xhtml"
ET.register_namespace("", SITEMAP_NS)
ET.register_namespace("xhtml", XHTML_NS)
LANGUAGES = {"ja": "/", "en": "/en/", "zh-Hant": "/zh-tw/", "x-default": "/"}
PAGES = {"ja": "index.html", "en": "en/index.html", "zh-Hant": "zh-tw/index.html"}
DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
DESCRIPTIONS = {
    "ja": "金沢・片町のジャズバー。地元ミュージシャンのライブ、ジャムセッション、レコードとお酒を楽しめます。一人旅、鑑賞だけの方も歓迎。営業日・料金は公式スケジュールをご確認ください。",
    "en": "A fourth-floor jazz bar in Katamachi, Kanazawa. Enjoy local live jazz, jam sessions, records and drinks. Solo travelers and listeners are welcome. Check the schedule for opening days, events and admission.",
    "zh-Hant": "位於日本金澤片町四樓的爵士酒吧，提供當地音樂家的現場演出、Jam Session、唱片與飲品。歡迎一人旅行與只想聆聽的客人。營業日與費用請查閱官方日程。"
}


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def public_events(events, root):
    return [e for e in events if event_publishable(e, root)]


def day_events(events, day):
    return [e for e in events if date.fromisoformat(e["date"]) <= day <= event_end_date(e)]


def date_is_closed(day, operations):
    return operations.get("overrides", {}).get(day.isoformat(), {}).get("state") in {"closed", "private"}


def schema_business(language, operations, events, today):
    validate_operations(operations)
    standard = operations["standard_hours"]
    # Published weekly opening nights are Tue–Sat under the current policy. The
    # special-hours record below derives departures from the canonical calendar.
    weekly_closed = operations.get("weekly_closure") or {}
    blocked = set(weekly_closed.get("iso_weekdays", [])) if today.isoformat() >= weekly_closed.get("effective_from", "9999-12-31") else set()
    if operations["closed_policy"] == "sunday_holiday_end" and today.isoformat() >= operations["closure_rule"]["effective_from"]:
        blocked.add(7)
    baseline = [n for i, n in enumerate(DAYS, 1) if i not in blocked]

    address = {
        "@type": "PostalAddress", "postalCode": "920-0981",
        "streetAddress": "片町2-13-11 ミリオンビル4階" if language == "ja" else "Million Building 4F, 2-13-11 Katamachi",
        "addressLocality": "金沢市" if language == "ja" else "Kanazawa",
        "addressRegion": "石川県" if language == "ja" else "Ishikawa", "addressCountry": "JP"
    }
    payload = {
        "@context": "https://schema.org", "@type": ["BarOrPub", "MusicVenue"],
        "@id": BASE + "/#dolphin", "name": "Jazz & Bar Dolphin", "url": BASE + "/",
        "description": DESCRIPTIONS[language], "telephone": "+81-80-3895-0821",
        "address": address, "priceRange": "¥¥",
        "logo": BASE + "/logo_new.png",
        "hasMap": "https://maps.google.com/maps?cid=519287684358445094",
        "sameAs": ["https://www.instagram.com/dolphin_kanazawa", "https://www.facebook.com/p/Jazz-Bar-Dolphin-61573853794592/"],
        "openingHoursSpecification": [{"@type": "OpeningHoursSpecification", "dayOfWeek": baseline,
                                        "opens": standard["open"], "closes": standard["close"]}],
        "subjectOf": {"@type": "WebPage", "url": BASE + "/schedule.html", "name": "Opening days and event schedule"}
    }
    specials = []
    # A 90-day horizon is regenerated daily. A public preview alone must not be
    # mistaken for a confirmed change in opening hours.
    for delta in range(91):
        day = today + timedelta(days=delta)
        iso = day.isoformat()
        override = operations.get("overrides", {}).get(iso, {}).get("state")
        baseline_open = day.isoweekday() not in blocked
        matches = day_events(events, day)
        if override in {"closed", "private"}:
            actual_open = False
        elif matches or override in {"open", "bar"}:
            actual_open = True
        elif iso in preview_labels(operations):
            continue
        else:
            try:
                actual_open = not regular_closure(day, operations)
            except ValueError:
                continue
        if actual_open != baseline_open or override in {"closed", "private", "open", "bar"}:
            specials.append({"@type": "OpeningHoursSpecification", "validFrom": iso, "validThrough": iso,
                             "opens": standard["open"] if actual_open else "00:00",
                             "closes": standard["close"] if actual_open else "00:00"})
    if specials:
        payload["specialOpeningHoursSpecification"] = specials
    return payload


def event_route(event):
    return "/events/" + quote(event["id"], safe="-_") + "/"


def event_page_exists(event, root):
    # Use the repository's permanent event IDs; never synthesize new bookings.
    event_id = event["id"]
    return bool(re.fullmatch(r"\d{4}-\d{2}-\d{2}_[A-Za-z0-9._-]+", event_id)) and (root / "events" / event_id / "index.html").is_file()


def relevant_events(events, operations, today, root, horizon=None):
    result = []
    for event in events:
        if event_end_date(event) < today or not event_page_exists(event, root):
            continue
        start = date.fromisoformat(event["date"])
        if date_is_closed(start, operations):
            continue
        if horizon is not None and start > today + timedelta(days=horizon):
            continue
        result.append(event)
    return sorted(result, key=lambda e: (e["date"], e.get("start") or "", e["id"]))


def charge_english(value):
    if not value or not value.strip():
        return "Admission to be confirmed — please contact us."
    value = re.sub(r"投げ銭|Choose Your Price", "pay-what-you-wish contribution", value, flags=re.I)
    for a, b in (("学生", "Students"), ("予約", "Advance reservation"), ("当日", "At the door"), ("参加費", "Admission")):
        value = value.replace(a, b)
    value = re.sub(r"前売り?", "Advance", value)
    value = re.sub(r"(\d+)\s*Drink\s*Order", r"\1-drink minimum", value, flags=re.I)
    value = re.sub(r"\b(\d+)\s*Order\s*Minimum\b", r"\1-item minimum (food or drinks)", value, flags=re.I)
    value = value.replace("各種おつまみ・年越しそば付き", "snacks and New Year's Eve soba included")
    value = re.sub(r"\+(\d+)d\b", r"+ \1-drink minimum", value, flags=re.I)
    return re.sub(r"^(?:Charge\s*:?\s*(?:MC\s*)?|MC\s*|チャージ\s*)", "Admission: ", value, flags=re.I)


def static_event_list(events, operations, today, root):
    cards = [f'<p class="small">Published events as of <time datetime="{today.isoformat()}">{today.isoformat()}</time> (Japan time); first 30 days. Please check for changes before visiting. <a href="/schedule.html">Full schedule</a>.</p>']
    for event in relevant_events(events, operations, today, root, horizon=30):
        start = event["date"]
        period = start if not event.get("end_date") or event["end_date"] == start else f'{start} – {event["end_date"]}'
        times = " / ".join(x for x in (f'Doors {event["open"]}' if event.get("open") else "", f'Starts {event["start"]}' if event.get("start") else "") if x)
        names = " / ".join(" ".join(filter(None, (p.get("instrument"), performer_display_name(p)))) for p in event.get("performers") or [])
        performers_html = '<p class="small">' + escape(names) + '</p>' if names else ""
        cards.append(f'<article class="card"><h3><a href="{escape(event_route(event), quote=True)}">{escape(event_public_title(event))}</a></h3>'
                     f'<p class="small">{escape(period)}{escape(" · " + times + " JST") if times else ""}</p>'
                     f'<p class="event-charge">{escape(charge_english(event.get("charge")))}</p>'
                     f'<p class="small">Check admission and any order or drink minimum for each event.</p>'
                     f'{performers_html}'
                     f'</article>')
    return "\n".join(cards)


def operating_snapshot(day, events, operations, root):
    """Resolve only published events and authoritative operating rules."""
    override = operations.get("overrides", {}).get(day.isoformat(), {}).get("state")
    if override in {"closed", "private"}:
        return override, []
    matches = sorted((e for e in day_events(events, day) if e.get("status") != "archived"),
                     key=lambda e: (e["date"], e.get("start") or "", e["title"], e["id"]))
    if matches:
        return "event", matches
    if day.isoformat() in preview_labels(operations):
        return "coming-soon", []
    try:
        if override not in {"open", "bar"} and regular_closure(day, operations):
            return "closed", []
        return "bar", []
    except ValueError:
        return "unknown", []


def bar_hours(operations):
    hours = operations["standard_hours"]
    return f'{hours["open"]}–{hours["close"]}' + (" (next day)" if hours["close"] <= hours["open"] else "")


def details_link(event, root):
    return event_route(event) if event_page_exists(event, root) else "/schedule.html"


def event_snapshot(event, root, english=False):
    title = escape(event_public_title(event))
    if (event.get("display") or {}).get("subtitle"):
        title += " — " + escape(event["display"]["subtitle"])
    url = escape(details_link(event, root), quote=True)
    if english:
        times = " / ".join((f'Doors {event["open"]}' if event.get("open") else "Doors to be confirmed",
                            f'Starts {event["start"]}' if event.get("start") else "Start time to be confirmed"))
        charge = charge_english(event.get("charge"))
    else:
        times = " / ".join((f'開場 {event["open"]}' if event.get("open") else "開場時間未定",
                            f'開演 {event["start"]}' if event.get("start") else "開演時間未定"))
        charge = event.get("charge") or "料金は詳細をご確認ください"
    return title, url, escape(times), escape(charge)


def static_week(events, operations, today, root, english=False):
    labels = ({"bar": "Bar Night (records; no confirmed live event)", "closed": "Closed", "private": "Private — not open to the public",
               "coming-soon": "Coming Soon — programme not confirmed", "unknown": "Opening information not confirmed"}
              if english else {"bar": "通常営業（生演奏の確定公演なし）", "closed": "休業", "private": "貸切",
                               "coming-soon": "公演未確定", "unknown": "営業情報未確認"})
    rows = []
    for offset in range(7):
        day = today + timedelta(days=offset)
        iso = day.isoformat()
        state, matches = operating_snapshot(day, events, operations, root)
        date_label = iso
        if english:
            parts = [f'<article class="card night-card" data-date="{iso}" data-state="{state}"><h3 class="night-date"><time datetime="{iso}">{date_label}</time></h3>']
        else:
            parts = [f'<li><time datetime="{iso}">{iso}</time>：']
        if state == "event":
            for e in matches:
                title, link, times, charge = event_snapshot(e, root, english)
                if english:
                    parts.append(f'<div class="night-event"><h3><a href="{link}">{title}</a></h3><p class="small">{times} (JST)</p><p class="event-charge">{charge}</p><p class="small">Check admission and order minimum before visiting.</p></div>')
                else:
                    parts.append(f'<div><a href="{link}">{title}</a> {times} / {charge}</div>')
        else:
            parts.append(f'<p class="night-type">{labels[state]}</p>' if english else labels[state])
            if state == "bar":
                hours = escape(bar_hours(operations))
                charge = escape(operations.get("bar_charge") or ("to be confirmed" if english else "要確認"))
                if english:
                    parts.append(f'<p class="small">{hours} (JST)</p><p class="event-charge">Bar charge {charge}</p><p class="small">Food and drinks are separate.</p>')
                else:
                    parts.append(f' {hours.replace(" (next day)", "（翌日）")} / 通常チャージ {charge}（飲食代別）')
        parts.append("</article>" if english else "</li>")
        rows.append("".join(parts))
    date_note = (f'Published as of {today.isoformat()} (JST). Check for changes before visiting.'
                 if english else f'{today.isoformat()}（日本時間）掲載時点。来店前に最新の予定をご確認ください。')
    note = f'<p class="small">{date_note} <a href="/schedule.html">{"Full schedule" if english else "最新スケジュール"}</a></p>'
    return note + "\n" + "\n".join(rows) if english else note + "<ul>" + "\n".join(rows) + "</ul>"


def static_tonight(html, events, operations, today, root):
    state, matches = operating_snapshot(today, events, operations, root)
    title, opens, starts, charge, href, action = "", "", "", "", "schedule.html", "日程を確認"
    note = f"{today.isoformat()}（日本時間）掲載時点。来店前に最新の予定をご確認ください。"
    if state == "event":
        event = matches[0]
        title = event_public_title(event)
        opens = "開場 " + event["open"] if event.get("open") else "開場時間未定"
        starts = "開演 " + event["start"] if event.get("start") else "開演時間未定"
        charge = event.get("charge") or "料金は詳細へ"
        href, action = details_link(event, root), "公演詳細"
        for other in matches[1:]:
            note += " 本日のその他の公演：" + event_public_title(other) + " / " + (other.get("start") or "開演時間未定") + " / " + (other.get("charge") or "料金要確認")
    elif state == "bar":
        title = "通常営業（生演奏の確定公演なし）"
        opens = bar_hours(operations).replace(" (next day)", "（翌日）")
        charge = "通常チャージ " + (operations.get("bar_charge") or "料金要確認")
        note += " 飲食代は別途いただきます。"
        href, action = "#menu", "メニューを見る"
    else:
        title = {"closed": "休業", "private": "貸切",
                 "coming-soon": "予定未確定", "unknown": "営業情報未確認"}[state]
    html = replace_one(html, r'<div id="tonight-card"[^>]*>', f'<div id="tonight-card" data-state="{state}" data-snapshot-date="{today.isoformat()}">')
    html = replace_one(html, r'<time id="tonight-date"[^>]*>.*?</time>', f'<time id="tonight-date" datetime="{today.isoformat()}">{today.isoformat()}</time>')
    for tag, id_, value in (("h2", "tonight-title", title), ("span", "tonight-open", opens),
                            ("span", "tonight-start", starts), ("strong", "tonight-price", charge), ("p", "tonight-note", note)):
        html = replace_one(html, rf'<{tag} id="{id_}">.*?</{tag}>', f'<{tag} id="{id_}">{escape(value)}</{tag}>')
    return replace_one(html, r'<a id="tonight-link"[^>]*>.*?</a>',
                       f'<a id="tonight-link" class="tonight-link" href="{escape(href, quote=True)}">{escape(action)}</a>')


SITEMAP_STATE = "data/search_sitemap_state.json"
LASTMOD_FIELDS = ("date", "end_date", "title", "event_type", "open", "start", "charge",
                  "performers", "description", "display", "reservation_url")


def event_lastmods(events, operations, today, root):
    """Date of publication of changes to event facts; never invent historic dates."""
    path = root / SITEMAP_STATE
    old = read_json(path) if path.exists() else {"version": 1, "initialized": False, "events": {}}
    if old.get("version") != 1 or not isinstance(old.get("events"), dict):
        raise ValueError("Invalid sitemap state")
    current = {}
    for e in relevant_events(events, operations, today, root):
        route = event_route(e)
        facts = {k: e.get(k) for k in LASTMOD_FIELDS}
        facts["image"] = (e.get("flyer") or {}).get("github_path")
        fingerprint = hashlib.sha256(json.dumps(facts, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        previous = old["events"].get(route, {})
        if previous.get("fingerprint") == fingerprint:
            changed = previous.get("lastmod")
        elif old.get("initialized"):
            changed = today.isoformat()
        else:
            changed = None
        if changed and date.fromisoformat(changed) > today:
            raise ValueError("Sitemap lastmod cannot be in the future")
        current[route] = {"fingerprint": fingerprint, "lastmod": changed}
    path.write_text(json.dumps({"version": 1, "initialized": True, "events": current}, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    return {route: item["lastmod"] for route, item in current.items() if item["lastmod"]}


def artist_sitemap_routes(root):
    """Use only current artist records with generated, self-canonical public pages."""
    source = root / "data/artists.json"
    if not source.is_file():
        return []
    routes = []
    for artist in read_json(source)["artists"]:
        artist_id = artist["id"]
        if not re.fullmatch(r"[a-z0-9-]+", artist_id):
            continue
        route = f"/artists/{artist_id}/"
        page = root / "artists" / artist_id / "index.html"
        if not page.is_file():
            continue
        html = page.read_text(encoding="utf-8-sig")
        if ("<!-- GENERATED: DOLPHIN ARTIST -->" not in html
                or f'<link rel="canonical" href="{BASE}{route}">' not in html
                or re.search(r"""<meta\b(?=[^>]*\bname\s*=\s*["'](?:robots|googlebot)["'])(?=[^>]*\bcontent\s*=\s*["'][^"']*\b(?:noindex|none)\b)[^>]*>""", html, re.I)):
            continue
        routes.append(route)
    return routes


def held_past_event_routes(events, today, root):
    """Only verified held, past, public events with an existing canonical page."""
    routes = []
    for event in events:
        if (occurrence_status(event, today) != "held" or not event_publishable(event, root)
                or not event_page_exists(event, root)):
            continue
        route = event_route(event)
        html = (root / "events" / event["id"] / "index.html").read_text(encoding="utf-8-sig")
        if ("<!-- GENERATED: DOLPHIN EVENT -->" in html
                and "VERIFIED HELD" in html
                and f'<link rel="canonical" href="{BASE}{route}">' in html
                and not re.search(r'<meta\b[^>]*(?:noindex)[^>]*>', html, re.I)):
            routes.append(route)
    return routes


def render_sitemap(events, operations, today, root, lastmods=None):
    tag = lambda value: f"{{{SITEMAP_NS}}}{value}"
    doc = ET.Element(tag("urlset"))
    routes = ["/", "/en/", "/zh-tw/", "/schedule.html", "/weekly-sessions/",
              "/artists/", "/archive/", "/legal.html"]
    routes += artist_sitemap_routes(root)
    routes += [event_route(e) for e in relevant_events(events, operations, today, root)]
    routes += held_past_event_routes(events, today, root)
    for route in dict.fromkeys(routes):
        if route in ("/", "/en/", "/zh-tw/", "/schedule.html", "/legal.html"):
            pass
        elif not (root / route.strip("/") / "index.html").is_file():
            continue
        entry = ET.SubElement(doc, tag("url"))
        ET.SubElement(entry, tag("loc")).text = BASE + route
        if lastmods and route in lastmods:
            ET.SubElement(entry, tag("lastmod")).text = lastmods[route]
        if route in LANGUAGES.values():
            for lang, href in LANGUAGES.items():
                ET.SubElement(entry, f"{{{XHTML_NS}}}link", {"rel": "alternate", "hreflang": lang, "href": BASE + href})
    ET.indent(doc, space="  ")
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(doc, encoding="unicode") + "\n"


def replace_one(html, pattern, replacement):
    result, count = re.subn(pattern, lambda _: replacement, html, flags=re.S)
    if count != 1:
        raise ValueError(f"Expected one search markup placeholder; found {count}")
    return result


def render(root=ROOT, today=None):
    today = today or current_jst_date()
    operations = read_json(root / "data/operations.json")
    all_events = read_json(root / "data/events.json")["events"]
    validate_occurrences(all_events, root, today)
    events = public_events(all_events, root)
    for language, relative in PAGES.items():
        path = root / relative
        html = path.read_text(encoding="utf-8-sig")
        payload = json.dumps(schema_business(language, operations, events, today), ensure_ascii=False).replace("</", "<\\/")
        html = replace_one(html, r'<script id="dolphin-business-data" type="application/ld\+json">.*?</script>',
                           '<script id="dolphin-business-data" type="application/ld+json">' + payload + '</script>')
        if language == "ja":
            html = static_tonight(html, events, operations, today, root)
            fallback = '<!-- SEARCH-WEEK:START --><noscript>' + static_week(events, operations, today, root) + '</noscript><!-- SEARCH-WEEK:END -->'
            if '<!-- SEARCH-WEEK:START -->' in html:
                html = replace_one(html, r'<!-- SEARCH-WEEK:START -->.*?<!-- SEARCH-WEEK:END -->', fallback)
            else:
                html = replace_one(html, r'(<section id="about")', fallback + '\n    <section id="about"')
        if language == "en":
            week = '<div id="englishWeek" class="event-grid" aria-live="polite" aria-busy="false" data-snapshot-date="' + today.isoformat() + '">' + static_week(events, operations, today, root, True) + '</div>'
            html = replace_one(html, r'<div id="englishWeek"[^>]*>.*?</div>(?=\s*<noscript>)', week)
            html = replace_one(html, r'<!-- SEARCH-EVENTS:START -->.*?<!-- SEARCH-EVENTS:END -->',
                               '<!-- SEARCH-EVENTS:START -->\n' + static_event_list(events, operations, today, root) + '\n<!-- SEARCH-EVENTS:END -->')
        path.write_text(html, encoding="utf-8")
    (root / "sitemap.xml").write_text(render_sitemap(events, operations, today, root, event_lastmods(events, operations, today, root)), encoding="utf-8")


if __name__ == "__main__":
    render()
