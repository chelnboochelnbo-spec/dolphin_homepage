document.addEventListener('DOMContentLoaded', () => {
  const search = document.querySelector('[data-artist-search]');
  const filters = [...document.querySelectorAll('[data-artist-filter]')];
  const cards = [...document.querySelectorAll('[data-artist-card]')];
  const empty = document.querySelector('[data-artists-empty]');
  if (!cards.length) return;

  let activeInstrument = 'ALL';

  // Match full-/half-width Latin and kana text, regardless of case or spacing.
  const normalize = (value) => (value || '').toString().normalize('NFKC').toLowerCase().trim()
    .replace(/[ァ-ヶ]/g, (letter) => String.fromCharCode(letter.charCodeAt(0) - 0x60));
  const compact = (value) => value.replace(/\s+/g, '');
  const category = (value) => (value || 'OTHER').toString().normalize('NFKC').trim().toUpperCase();
  const indexedCards = cards.map((card) => {
    const haystack = normalize(card.dataset.search || '');
    return { card, haystack, compactName: compact(haystack), instrument: category(card.dataset.instrument) };
  });

  const apply = () => {
    const query = normalize(search?.value || '');
    const queryCompact = compact(query);
    const tokens = query.split(/\s+/).filter(Boolean);
    let visible = 0;

    indexedCards.forEach(({ card, haystack, compactName, instrument }) => {
      const matchesQuery = !queryCompact || compactName.includes(queryCompact) ||
        tokens.every((token) => haystack.includes(token));
      const matchesInstrument = activeInstrument === 'ALL' || instrument === activeInstrument;
      const show = matchesQuery && matchesInstrument;
      card.hidden = !show;
      if (show) visible += 1;
    });

    if (empty) empty.style.display = visible ? 'none' : 'block';
  };

  search?.addEventListener('input', apply);
  search?.addEventListener('search', apply);

  filters.forEach((button) => {
    button.addEventListener('click', () => {
      activeInstrument = category(button.dataset.artistFilter || 'ALL');
      filters.forEach((item) => {
        const selected = item === button;
        item.classList.toggle('active', selected);
        item.setAttribute('aria-pressed', String(selected));
      });
      apply();
    });
  });

  apply();
});
