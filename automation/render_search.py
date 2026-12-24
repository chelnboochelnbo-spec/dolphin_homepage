"""Render truthful search metadata and the crawlable visitor event list.

Event data, operating rules and cancellation tombstones remain authoritative.
The generated snapshot supplements, not replaces, the live booking UI.
"""
from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from datetime import date, timedelta
from html import escape
from pathlib import Path
from urllib.parse import quote

from event_utils import current_jst_date, event_end_date
from publication_guard import event_publishable
from render_operating_schedule import regular_closure, validate_operations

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
        elif iso in operations.get("coming_soon", []):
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
        names = " / ".join(" ".join(filter(None, (p.get("instrument"), p.get("name")))) for p in event.get("performers") or [])
        performers_html = '<p class="small">' + escape(names) + '</p>' if names else ""
        cards.append(f'<article class="card"><h3><a href="{escape(event_route(event), quote=True)}">{escape(event["title"])}</a></h3>'
                     f'<p class="small">{escape(period)}{escape(" · " + times + " JST") if times else ""}</p>'
                     f'<p class="event-charge">{escape(charge_english(event.get("charge")))}</p>'
                     f'<p class="small">Check admission and any order or drink minimum for each event.</p>'
                     f'{performers_html}'
                     f'</article>')
    return "\n".join(cards)


def render_sitemap(events, operations, today, root):
    tag = lambda value: f"{{{SITEMAP_NS}}}{value}"
    doc = ET.Element(tag("urlset"))
    routes = ["/", "/en/", "/zh-tw/", "/schedule.html", "/weekly-sessions/",
              "/artists/", "/archive/", "/legal.html"]
    routes += [event_route(e) for e in relevant_events(events, operations, today, root)]
    for route in dict.fromkeys(routes):
        if route in ("/", "/en/", "/zh-tw/", "/schedule.html", "/legal.html"):
            pass
        elif not (root / route.strip("/") / "index.html").is_file():
            continue
        entry = ET.SubElement(doc, tag("url"))
        ET.SubElement(entry, tag("loc")).text = BASE + route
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
    events = public_events(read_json(root / "data/events.json")["events"], root)
    for language, relative in PAGES.items():
        path = root / relative
        html = path.read_text(encoding="utf-8-sig")
        payload = json.dumps(schema_business(language, operations, events, today), ensure_ascii=False).replace("</", "<\\/")
        html = replace_one(html, r'<script id="dolphin-business-data" type="application/ld\+json">.*?</script>',
                           '<script id="dolphin-business-data" type="application/ld+json">' + payload + '</script>')
        if language == "en":
            html = replace_one(html, r'<!-- SEARCH-EVENTS:START -->.*?<!-- SEARCH-EVENTS:END -->',
                               '<!-- SEARCH-EVENTS:START -->\n' + static_event_list(events, operations, today, root) + '\n<!-- SEARCH-EVENTS:END -->')
        path.write_text(html, encoding="utf-8")
    (root / "sitemap.xml").write_text(render_sitemap(events, operations, today, root), encoding="utf-8")


if __name__ == "__main__":
    render()
