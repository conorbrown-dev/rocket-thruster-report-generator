// Positions each "?" tooltip bubble (pure CSS, .tip::after, position: fixed) so it
// stays inside the viewport and is never clipped by a scrolling/overflow container.
(function () {
  const MARGIN = 12;

  function place(el) {
    const rect = el.getBoundingClientRect();
    const width = Math.min(280, window.innerWidth - MARGIN * 2);
    const center = rect.left + rect.width / 2;
    const left = Math.max(MARGIN, Math.min(center - width / 2, window.innerWidth - width - MARGIN));
    el.style.setProperty('--tip-w', width + 'px');
    el.style.setProperty('--tip-left', left + 'px');
    // Show below the icon if asked to, or when there is no room above it.
    if (el.classList.contains('tip-below') || rect.top < 170) {
      el.style.setProperty('--tip-top', (rect.bottom + 8) + 'px');
      el.style.setProperty('--tip-bottom', 'auto');
    } else {
      el.style.setProperty('--tip-bottom', (window.innerHeight - rect.top + 8) + 'px');
      el.style.setProperty('--tip-top', 'auto');
    }
  }

  document.addEventListener('mouseover', function (e) {
    const t = e.target.closest && e.target.closest('.tip');
    if (t) place(t);
  });
  document.addEventListener('focusin', function (e) {
    const t = e.target.closest && e.target.closest('.tip');
    if (t) place(t);
  });
  // Tapping the icon inside a <label> must not toggle the field it labels.
  document.addEventListener('click', function (e) {
    const t = e.target.closest && e.target.closest('.tip');
    if (t) { e.preventDefault(); t.focus(); }
  });
})();
