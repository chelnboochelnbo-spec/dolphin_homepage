// Legacy and generated pages share this entry point.
if (document.head && !document.querySelector('script[src="/site-title-case.js"]')) {
    const siteTitleCase = document.createElement('script');
    siteTitleCase.src = '/site-title-case.js';
    document.head.append(siteTitleCase);
}

document.addEventListener('DOMContentLoaded', () => {
    initScheduleFilter();
    initEventReturn();

    initTonight();

    // --- Mobile Menu Toggle ---
    const menuToggle = document.querySelector('.menu-toggle');
    const navLinks = document.querySelector('.nav-links');
    const links = document.querySelectorAll('.nav-links a');

    if (menuToggle) {
        menuToggle.addEventListener('click', () => {
            menuToggle.classList.toggle('active');
            navLinks.classList.toggle('active');
            menuToggle.setAttribute('aria-expanded', String(navLinks.classList.contains('active')));
        });
    }

    if (menuToggle?.hasAttribute('aria-controls')) {
        document.addEventListener('keydown', e => {
            if (e.key === 'Escape' && navLinks.classList.contains('active')) {
                menuToggle.click();
                menuToggle.focus();
            }
        });
    }

    links.forEach(link => {
        link.addEventListener('click', () => {
            menuToggle.classList.remove('active');
            navLinks.classList.remove('active');
            menuToggle.setAttribute('aria-expanded', 'false');
        });
    });

    // --- Fade In Animation ---
    const observerOptions = { threshold: 0.1 };
    const observer = new IntersectionObserver((entries, observer) => {
        entries.forEach(entry => {
            if (entry.isIntersecting) {
                entry.target.classList.add('visible');
                observer.unobserve(entry.target);
            }
        });
    }, observerOptions);

    const fadeElements = document.querySelectorAll('.fade-in');
    fadeElements.forEach(el => observer.observe(el));
});

function getTokyoDateString() {
    const formatter = new Intl.DateTimeFormat('en-CA', {
        timeZone: 'Asia/Tokyo',
        year: 'numeric',
        month: '2-digit',
        day: '2-digit'
    });
    return formatter.format(new Date());
}

function formatTonightDate(dateString) {
    const [year, month, day] = dateString.split('-').map(Number);
    const date = new Date(Date.UTC(year, month - 1, day, 12));
    return new Intl.DateTimeFormat('ja-JP', {
        timeZone: 'Asia/Tokyo',
        year: 'numeric',
        month: 'long',
        day: 'numeric',
        weekday: 'short'
    }).format(date);
}

function isRegularClosure(day, operations) {
    const weekly = operations.weekly_closure;
    const isoWeekday = new Date(day + 'T12:00:00Z').getUTCDay() || 7;
    if (weekly && day >= weekly.effective_from && weekly.iso_weekdays.includes(isoWeekday)) return true;
    if (operations.closed_policy !== 'sunday_holiday_end') return false;
    const rule = operations.closure_rule;
    if (day < rule.effective_from) return false;
    const calendar = rule.holiday_calendar;
    if (day < calendar.valid_from || day > calendar.valid_through) {
        throw new Error('Verified Japanese holiday calendar needs updating');
    }
    const holidays = new Set(calendar.dates);
    const closure = new Date(day + 'T12:00:00Z');
    closure.setUTCDate(closure.getUTCDate() - closure.getUTCDay());
    const iso = value => value.toISOString().slice(0, 10);
    while (true) {
        const next = new Date(closure);
        next.setUTCDate(next.getUTCDate() + 1);
        if (!holidays.has(iso(next))) break;
        closure.setTime(next.getTime());
    }
    return iso(closure) === day;
}

async function initTonight() {
    const card = document.getElementById('tonight-card');
    if (!card) return;

    const dateEl = document.getElementById('tonight-date');
    const titleEl = document.getElementById('tonight-title');
    const noteEl = document.getElementById('tonight-note');
    const openEl = document.getElementById('tonight-open');
    const priceEl = document.getElementById('tonight-price');
    const linkEl = document.getElementById('tonight-link');
    const startEl = document.getElementById('tonight-start');
    const today = getTokyoDateString();
    function part(tag, text) {
        const el = document.createElement(tag);
        el.textContent = text;
        return el;
    }
    // Never present a cached snapshot as current after a date change or data error.
    for (const el of [openEl, startEl, priceEl, noteEl]) el.textContent = '';
    titleEl.textContent = '今夜の予定を確認しています';
    card.dataset.state = 'loading';
    linkEl.href = 'schedule.html';
    linkEl.textContent = '日程を確認';
    dateEl.dateTime = today;
    dateEl.setAttribute('aria-label', formatTonightDate(today));
    dateEl.textContent = formatTonightDate(today).replace(/^\d+年/, '');

    function show(state, title, note, href, action) {
        card.dataset.state = state;
        titleEl.textContent = title;
        noteEl.textContent = note;
        linkEl.href = href;
        linkEl.textContent = action;
    }
    function detail(event) {
        return '/events/' + encodeURIComponent(event.id) + '/';
    }
    function price(event) {
        return event.charge?.replace(/^Charge\s+(?=¥)/i, '') || '料金は詳細へ';
    }
    function row(event) {
        const link = document.createElement('a');
        link.href = detail(event);
        const date = part('time', event.date.slice(5).replace('-', '.'));
        date.dateTime = event.date;
        link.append(date, part('strong', event.title), part('span', event.start || '詳細へ'), part('span', price(event)));
        return link;
    }
    try {
        const [operations, data, guard] = await Promise.all(['operations', 'events', 'publication_tombstones'].map(async name => {
            const response = await fetch('data/' + name + '.json', { cache: 'no-store' });
            if (!response.ok) throw new Error('Today data unavailable');
            return response.json();
        }));
        if (!Array.isArray(guard.events) || !Array.isArray(data.events)) throw new Error('Invalid data');
        const { upcoming, operatingDay } = window.DolphinReservations;
        const events = upcoming(data.events, today, guard.events).filter(e => e.status !== 'archived');
        const current = operatingDay(today, events, operations);
        if (current.state === 'unknown') throw new Error('Invalid operations');
        if (current.state === 'event') {
            const [event, ...others] = current.events;
            show('event', event.title, '', detail(event),
                event.reservation_url ? '公演詳細・予約' : '公演詳細');
            const days = event.title.match(/\d+DAYS/);
            if (days) {
                const suffix = part('span', days[0]);
                suffix.className = 'days';
                titleEl.replaceChildren(event.title.slice(0, days.index), suffix, event.title.slice(days.index + days[0].length));
            }
            const open = event.open || operations.standard_hours?.open;
            openEl.textContent = open ? '開場 ' + open : '';
            startEl.textContent = event.start ? '開演 ' + event.start : '';
            priceEl.textContent = price(event);
            if (others.length) {
                const extra = part('div', '');
                extra.className = 'other-shows';
                extra.append(part('h3', '本日のその他の公演'), ...others.map(row));
                card.after(extra);
            }
        } else if (current.state === 'bar' && current.charge) {
            show('bar', '通常営業', '飲食代は別途いただきます。', '#menu', 'メニューを見る');
            openEl.textContent = current.hours.replace(' (next day)', '（翌日）');
            priceEl.textContent = '通常チャージ ' + current.charge;
        } else if (current.state === 'coming-soon') {
            show(current.state, '本日の予定は未定です', '', 'schedule.html', '日程を確認');
        } else if (['closed', 'private'].includes(current.state)) {
            const closed = current.state === 'closed';
            show(current.state, closed ? '本日は休業です' : '本日は貸切です',
                current.note || '', 'schedule.html', '今後の予定を見る');
        } else {
            throw new Error('Missing operating information');
        }
    } catch {
        for (const el of [openEl, startEl, priceEl]) el.textContent = '';
        show('unknown', '営業情報を取得できませんでした',
            'ご来店前に営業予定をご確認ください。', 'schedule.html', '日程を確認');
    }
}

/**
 * Reservation System Optimization
 */
/**
 * Schedule Filtering & Tab Logic
 */
function firstUpcomingDate(items, today) {
    return items.filter(item => (item.endDate || item.date) >= today)
        .map(item => item.date).sort()[0] || '9999-12-31';
}

const eventMonthPattern = /^\d{4}-(?:0[1-9]|1[0-2])$/;
const eventMonthTabs = ['jan','feb','mar','apr','may','jun','jul','aug','sep','oct','nov','dec'];

function carryCalendarMonth(link, source, month) {
    const url = new URL(link.href, window.location.href);
    if (url.origin !== window.location.origin || !/^\/events\/[^/]+\/(?:index\.html)?$/.test(url.pathname) ||
        !eventMonthPattern.test(month)) return;
    url.searchParams.set('fromCalendar', source);
    url.searchParams.set('calendarMonth', month);
    link.href = url.href;
}

function initScheduleFilter() {
    const filterBtns = document.querySelectorAll('.month-link');
    const todayStr = getTokyoDateString();
    const monthGroups = Array.from(document.querySelectorAll('.lineup-month-group'));
    const firstDate = group => firstUpcomingDate(Array.from(group.querySelectorAll('.lineup-item[data-date]'), item => item.dataset), todayStr);
    // ISO year-month keys keep same-named months distinct, including return links.
    // Support the old month ids during deployment of the regenerated HTML.
    const monthForGroup = group => eventMonthPattern.test(group.id) ? group.id : firstDate(group).slice(0, 7);
    monthGroups.sort((a, b) => monthForGroup(a).localeCompare(monthForGroup(b)));
    monthGroups.forEach(group => {
        // Move the existing nodes: preserve their links, content and listeners.
        group.parentElement.appendChild(group);
        const items = Array.from(group.querySelectorAll('.lineup-item[data-date]'));
        items.sort((a, b) => a.dataset.date.localeCompare(b.dataset.date));
        items.forEach(item => item.parentElement.appendChild(item));
        const button = document.querySelector('.month-link[data-month="' + group.id + '"]');
        if (button) {
            button.parentElement.appendChild(button);
            const date = firstDate(group);
            if (!eventMonthPattern.test(group.id) && date !== '9999-12-31') button.textContent = date.slice(0, 4) + ' ' + group.id.toUpperCase();
        }
    });

    if (window.location.pathname === '/schedule.html') {
        monthGroups.forEach(group => {
            group.querySelectorAll('.lineup-item[data-date] a[href]').forEach(link => {
                const month = monthForGroup(group);
                carryCalendarMonth(link, 'schedule', month);
            });
        });
    }

    // --- Tab Switching Logic ---
    function setActiveTab(targetId) {
        filterBtns.forEach(btn => {
            if (btn.dataset.month === targetId) {
                btn.classList.add('active');
                btn.setAttribute('aria-current', 'date');
            } else {
                btn.classList.remove('active');
                btn.removeAttribute('aria-current');
            }
        });

        monthGroups.forEach(group => {
            if (group.id === targetId) {
                group.classList.add('active');
                group.style.display = 'block';
            } else {
                group.classList.remove('active');
                group.style.display = 'none';
            }
        });
    }

    filterBtns.forEach(btn => {
        btn.addEventListener('click', event => {
            event.preventDefault();
            setActiveTab(btn.dataset.month);
            if (window.location.pathname === '/schedule.html') {
                const group = monthGroups.find(group => group.id === btn.dataset.month);
                if (!group) return;
                const month = monthForGroup(group);
                if (!eventMonthPattern.test(month)) return;
                const url = new URL(window.location.href);
                url.searchParams.set('month', month);
                url.hash = '';
                window.history.replaceState({ ...window.history.state, dolphinScheduleMonth: btn.dataset.month }, '', url);
            }
        });
    });

    // --- Date Acquisition ---


    // --- Schedule Item Logic (Hide Past, Highlight Today) ---
    const items = document.querySelectorAll('.lineup-item[data-date]');
    let todayEventTitle = "";

    items.forEach(item => {
        const itemDateStr = item.dataset.date;
        if (!itemDateStr) return;

        const endDateStr = item.dataset.endDate || itemDateStr;
        item.classList.remove('past-event');
        item.style.display = '';
        if (endDateStr < todayStr) {
            // 2. 過去の公演の自動非表示ロジック
            item.style.display = 'none';
            item.classList.add('past-event');
        } else if (itemDateStr === todayStr) {
            // 3. 当日の強調 (TODAYバッジ)
            item.classList.add('is-today');
            const info = item.querySelector('.lineup-info');
            if (info && !info.querySelector('.badge-today')) {
                const badge = document.createElement('span');
                badge.className = 'badge-today';
                badge.innerText = 'TODAY';
                info.prepend(badge);
            }

            // Ticker data
            const artist = item.querySelector('.lineup-artist')?.innerText || "";
            const time = item.querySelector('.lineup-details')?.innerText.match(/\d{2}:\d{2}/)?.[0] || "";
            todayEventTitle += `【TODAY】${time} ${artist} `;
        }
    });

    // Update Ticker
    const ticker = document.querySelector('.ticker-content');
    if (ticker) {
        if (todayEventTitle) {
            ticker.innerText = "TODAY'S EVENT: " + todayEventTitle + " | 皆様のご来店をお待ちしております。";
        } else {
            ticker.innerText = "本日の営業情報を確認しています。";
        }
    }

    // --- Empty Month Message & Dynamic Button Visibility ---
    let firstAvailableMonthId = null;

    monthGroups.forEach(group => {
        const visibleItems = group.querySelectorAll('.lineup-item:not(.past-event)');
        const monthId = group.id;
        const btn = document.querySelector(`.month-link[data-month="${monthId}"]`);

        if (visibleItems.length === 0) {
            // Hide the button if no future events
            if (btn) btn.style.display = 'none';

            const list = group.querySelector('.lineup-list');
            if (list && !list.querySelector('.no-events-msg')) {
                const msg = document.createElement('p');
                msg.className = 'no-events-msg';
                msg.style.padding = '2rem';
                msg.style.textAlign = 'center';
                msg.style.color = '#888';
                msg.innerText = '公演情報は現在準備中です。';
                list.appendChild(msg);
            }
        } else {
            // Show the button and track the first available month
            group.querySelector('.no-events-msg')?.remove();
            if (btn) btn.style.display = 'inline-block';
            if (!firstAvailableMonthId) {
                firstAvailableMonthId = monthId;
            }
        }
    });

    // The earliest upcoming event determines the initial tab, even across years.
    const savedMonth = window.location.pathname === '/schedule.html' ? window.history.state?.dolphinScheduleMonth : null;
    const requestedMonth = new URLSearchParams(window.location.search).get('month');
    const requestedGroup = eventMonthPattern.test(requestedMonth) &&
        monthGroups.find(group => monthForGroup(group) === requestedMonth);
    if (requestedGroup) {
        setActiveTab(requestedGroup.id);
        if (window.location.hash === '#' + requestedGroup.id || window.location.hash === '#' + eventMonthTabs[Number(requestedMonth.slice(5)) - 1]) {
            requestAnimationFrame(() => document.querySelector('.month-nav')?.scrollIntoView({ block: 'start' }));
        }
    } else if (savedMonth && monthGroups.some(group => group.id === savedMonth && group.querySelector('.lineup-item:not(.past-event)'))) {
        setActiveTab(savedMonth);
    } else if (firstAvailableMonthId) {
        setActiveTab(firstAvailableMonthId);
        const nav = document.querySelector('.month-nav');
        if (nav) nav.scrollLeft = 0;
    } else if (filterBtns.length > 0) {
        setActiveTab(filterBtns[0].dataset.month);
    }
}

function initEventReturn() {
    const detail = document.querySelector('main.event-detail');
    if (!detail || detail.querySelector('.event-return')) return;

    // Return to a stable URL, not a history entry that may reload without its selected month.
    const params = new URLSearchParams(window.location.search);
    const linkedMonth = params.get('calendarMonth');
    const dateMonth = window.location.pathname.match(/^\/events\/(\d{4}-\d{2})-\d{2}(?=[_/-])/)?.[1];
    const month = eventMonthPattern.test(linkedMonth) ? linkedMonth :
        (eventMonthPattern.test(dateMonth) ? dateMonth : null);
    const source = params.get('fromCalendar');
    let homePath = null;
    if (source !== 'schedule') {
        const homePaths = new Set(['/', '/index.html', '/en/', '/en/index.html', '/zh-hant/', '/zh-hant/index.html']);
        try {
            const referrer = new URL(document.referrer);
            if (referrer.origin === window.location.origin && homePaths.has(referrer.pathname)) homePath = referrer.pathname;
        } catch (_) { /* Direct visit or suppressed referrer. */ }
        if (!homePath && source === 'home') homePath = '/';
    }
    const tab = month;
    const target = homePath ? homePath + (month ? '#calendar-' + month : '#home-calendar') :
        '/schedule.html' + (tab ? '?month=' + month + '#' + tab : '');

    const toolbar = document.createElement('div');
    toolbar.className = 'event-return';
    const link = document.createElement('a');
    link.className = 'event-return-link';
    link.href = target;
    link.setAttribute('aria-label', '公演詳細を閉じてスケジュールに戻る');

    const icon = document.createElement('span');
    icon.className = 'event-return-icon';
    icon.setAttribute('aria-hidden', 'true');
    icon.textContent = '×';
    link.append(icon, document.createTextNode('スケジュールに戻る'));

    toolbar.append(link);
    detail.prepend(toolbar);
}
