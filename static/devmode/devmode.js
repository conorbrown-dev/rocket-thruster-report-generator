/* Developer mode: a resizable side pane with two tabs.
 *
 *   Diagram  - one shape per piece of this page, per Python function, per
 *              script and per database table. Arrows point from code to the
 *              code it uses, so reading left to right follows a click from the
 *              page down to the database.
 *   Code     - a classic IDE view of the repo: folders, files, highlighting.
 *
 * Everything comes from three JSON endpoints in devmode/__init__.py. Syntax
 * highlighting is highlight.js, loaded from a CDN only when the pane opens.
 */
(function () {
  'use strict';

  const CFG = window.DEVMODE || {};
  const API = CFG.api || '/dev/api';
  const POPUP = !!CFG.popup;                 // true inside the popped-out window
  const WIN_NAME = 'rtr-devmode';
  let PAGE = CFG.page || '';                 // the page being explained (changes in the popup)
  const HLJS = 'https://cdnjs.cloudflare.com/ajax/libs/highlight.js/11.9.0/';

  const LAYERS = [
    { id: 'page',    name: 'The page',      blurb: 'HTML and Jinja the browser shows' },
    { id: 'browser', name: 'Browser code',  blurb: 'JavaScript running on your computer' },
    { id: 'route',   name: 'Routes',        blurb: 'Flask functions, one per web address' },
    { id: 'logic',   name: 'Logic',         blurb: 'Helpers that do the real work' },
    { id: 'data',    name: 'Data access',   blurb: 'Functions that talk to the database' },
    { id: 'storage', name: 'Database and outside', blurb: 'Tables, files and services' },
  ];
  const LAYER_INDEX = Object.fromEntries(LAYERS.map((l, i) => [l.id, i]));
  const TAG = { page: 'Page', browser: 'Browser', route: 'Route', logic: 'Logic', data: 'Data', storage: 'Storage' };
  const KIND_TAG = { table: 'Table', external: 'Outside', module: 'Settings', jsfile: 'JS file', macro: 'Macro', script: 'Script', class: 'Class' };

  const CARD_W = 440, COL_GAP = 150, ROW_GAP = 26, TOP = 96, PREVIEW_LINES = 14;

  // ---------------------------------------------------------------- storage
  const store = {
    get(k, d) { try { const v = localStorage.getItem('devmode.' + k); return v === null ? d : JSON.parse(v); } catch (e) { return d; } },
    set(k, v) { try { localStorage.setItem('devmode.' + k, JSON.stringify(v)); } catch (e) {} },
  };

  const S = {
    open: store.get('open', false),
    width: store.get('width', Math.round(window.innerWidth * 0.55)),
    tab: store.get('tab', 'diagram'),
    scope: store.get('scope', 'page'),
    graph: null, byId: {}, out: {}, inc: {},
    visible: new Set(), pos: {}, expanded: new Set(),
    selected: null, trail: [], trailAt: -1,
    view: { x: 40, y: 20, s: 0.7 },
    tree: null, file: null, picking: false, popped: false,
  };

  // Each browser tab gets an id that survives page loads, so a popped-out
  // window and the tab it follows can find each other.
  const TAB = (() => {
    try {
      let t = sessionStorage.getItem('devmode.tab');
      if (!t) { t = Math.random().toString(36).slice(2); sessionStorage.setItem('devmode.tab', t); }
      return t;
    } catch (e) { return 'tab'; }
  })();
  const chan = 'BroadcastChannel' in window ? new BroadcastChannel('devmode') : null;
  function post(type, extra) { if (chan) chan.postMessage(Object.assign({ type, tab: POPUP ? hostTab() : TAB }, extra || {})); }

  // The window whose page we explain: this one, or in the popup the app
  // window that opened it.
  function hostWin() {
    if (!POPUP) return window;
    try { const o = window.opener; return o && !o.closed && o.document ? o : null; } catch (e) { return null; }
  }
  function hostDoc() { const w = hostWin(); return w ? w.document : null; }
  function hostTab() { try { return hostWin().sessionStorage.getItem('devmode.tab'); } catch (e) { return null; } }

  // ------------------------------------------------------------- utilities
  function el(tag, attrs, kids) {
    const n = document.createElement(tag);
    if (attrs) for (const k in attrs) {
      if (k === 'class') n.className = attrs[k];
      else if (k === 'html') n.innerHTML = attrs[k];
      else if (k === 'text') n.textContent = attrs[k];
      else if (k.startsWith('on')) n.addEventListener(k.slice(2), attrs[k]);
      else if (attrs[k] !== null && attrs[k] !== undefined) n.setAttribute(k, attrs[k]);
    }
    (kids || []).forEach(c => c && n.appendChild(typeof c === 'string' ? document.createTextNode(c) : c));
    return n;
  }
  const esc = s => String(s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const getJSON = url => fetch(url, { credentials: 'same-origin' }).then(r => r.json().then(j => { if (!r.ok) throw new Error(j.error || r.status); return j; }));

  function loadScript(src) {
    return new Promise((res, rej) => { const s = el('script', { src }); s.onload = res; s.onerror = rej; document.head.appendChild(s); });
  }
  let hljsReady = null;
  function loadHighlighter() {
    if (!hljsReady) {
      hljsReady = loadScript(HLJS + 'highlight.min.js')
        .then(() => loadScript(HLJS + 'languages/django.min.js'))
        .catch(() => null);
    }
    return hljsReady;
  }
  function highlight(code, lang) {
    const h = window.hljs;
    if (h && lang && lang !== 'plaintext' && h.getLanguage(lang)) {
      try { return h.highlight(code, { language: lang, ignoreIllegals: true }).value; } catch (e) {}
    }
    return esc(code);
  }
  // Split highlighted HTML into lines, closing and reopening <span>s so each
  // line stands on its own (a comment or string can run over several lines).
  function splitLines(html) {
    const out = []; const open = []; let cur = '';
    const re = /(<span[^>]*>)|(<\/span>)|([^<]+)/g; let m;
    while ((m = re.exec(html))) {
      if (m[1]) { open.push(m[1]); cur += m[1]; }
      else if (m[2]) { open.pop(); cur += m[2]; }
      else {
        const parts = m[3].split('\n');
        parts.forEach((p, i) => {
          if (i > 0) { cur += '</span>'.repeat(open.length); out.push(cur); cur = open.join(''); }
          cur += p;
        });
      }
    }
    out.push(cur);
    return out;
  }
  function codeBlock(code, lang, firstLine, opts) {
    opts = opts || {};
    const lines = splitLines(highlight(code, lang));
    const shown = opts.limit ? lines.slice(0, opts.limit) : lines;
    const wrap = el('div', { class: 'dm-code' });
    let html = '';
    shown.forEach((ln, i) => {
      const n = (firstLine || 1) + i;
      const cls = (opts.hl && n >= opts.hl[0] && n <= opts.hl[1]) ? ' dm-hl' : '';
      const here = opts.markers && opts.markers[n];
      let mark = '';
      if (here) {
        // A row above the line, like an IDE's CodeLens: one button per diagram shape that starts here.
        mark = `<button class="dm-mark" data-node="${esc(here[0].id)}" title="Show ${esc(here[0].title)} in the diagram">◆</button>`;
        html += `<div class="dm-lens"><span></span><span class="dm-lens-items">` + here.map(m =>
          `<button class="dm-lens-btn" data-node="${esc(m.id)}" title="Jump to this shape in the diagram">◆ ${esc(m.title)}<span class="dm-lens-go">Show in diagram →</span></button>`).join('') + `</span></div>`;
      }
      html += `<div class="dm-ln${cls}" data-line="${n}"><span class="dm-gut">${mark}${n}</span><span class="dm-src">${ln || ' '}</span></div>`;
    });
    wrap.innerHTML = html;
    return { node: wrap, total: lines.length };
  }

  // ------------------------------------------------------------------ pane
  let pane, viewport, canvas, svg, trailBar, codeTree, codeView, pickBtn, scopeSel, hostNote;

  function buildPane() {
    pane = el('aside', { id: 'dm-pane', 'aria-label': 'Developer mode' });
    const resizer = el('div', { class: 'dm-resizer', title: 'Drag to resize' });
    const head = el('div', { class: 'dm-head' }, [
      el('div', { class: 'dm-title' }, [el('span', { class: 'dm-title-icon', text: '</>' }), 'Developer mode']),
      el('div', { class: 'dm-tabs', role: 'tablist' }, [
        el('button', { class: 'dm-tab', 'data-tab': 'diagram', onclick: () => setTab('diagram'), text: 'Diagram' }),
        el('button', { class: 'dm-tab', 'data-tab': 'code', onclick: () => setTab('code'), text: 'Files & code' }),
      ]),
      hostNote = el('span', { class: 'dm-host' }),
      POPUP
        ? el('button', { class: 'dm-headbtn', title: 'Put developer mode back beside the page', onclick: dockBack, text: '⇤ Put back' })
        : el('button', { class: 'dm-headbtn', title: 'Open developer mode in its own window', onclick: popOut, text: '⧉ Pop out' }),
      el('button', { class: 'dm-close', title: POPUP ? 'Close this window' : 'Close developer mode', onclick: () => POPUP ? window.close() : setOpen(false), html: '&times;' }),
    ]);

    // Diagram tab
    scopeSel = el('select', { class: 'dm-select', title: 'Which shapes to show', onchange: e => { S.scope = e.target.value; store.set('scope', S.scope); renderDiagram(true); } }, [
      el('option', { value: 'page', text: 'This page' }), el('option', { value: 'all', text: 'Whole app' }),
    ]);
    scopeSel.value = S.scope;
    pickBtn = el('button', { class: 'dm-btn dm-pick', onclick: () => setPicking(!S.picking), title: POPUP ? 'Then click anything in the app window' : 'Then click anything on the page' }, ['⌖ Point at the page']);
    const tools = el('div', { class: 'dm-tools' }, [
      scopeSel, pickBtn,
      el('span', { class: 'dm-spacer' }),
      el('button', { class: 'dm-btn dm-icon', title: 'Zoom out', onclick: () => zoomBy(1 / 1.2), text: '−' }),
      el('button', { class: 'dm-btn dm-icon', title: 'Zoom in', onclick: () => zoomBy(1.2), text: '+' }),
      el('button', { class: 'dm-btn', title: 'Fit everything in view', onclick: fit, text: 'Fit' }),
    ]);
    const intro = el('div', { class: 'dm-intro' }, [
      el('strong', { text: 'How to read this: ' }),
      'each box is real code from this app. Arrows point from code to the code it uses, so left to right follows a click from the page down to the database. ',
      'Click a box to light up its links, then use the → and ← buttons in it to step along. Drag to move around, Ctrl + scroll to zoom.',
      el('button', { class: 'dm-intro-x', title: 'Hide', onclick: e => { e.target.parentNode.remove(); store.set('introHidden', true); }, html: '&times;' }),
    ]);
    trailBar = el('div', { class: 'dm-trail' });
    svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    svg.setAttribute('class', 'dm-edges');
    svg.innerHTML = '<defs>' + ['calls', 'data', 'web', 'render', 'uses', 'hot'].map(k =>
      `<marker id="dm-arrow-${k}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" class="dm-arrowhead dm-ah-${k}"/></marker>`).join('') + '</defs>';
    canvas = el('div', { class: 'dm-canvas' });
    canvas.appendChild(svg);
    viewport = el('div', { class: 'dm-viewport' }, [canvas]);
    const diagram = el('section', { class: 'dm-panel', 'data-panel': 'diagram' }, [tools, store.get('introHidden', false) ? null : intro, trailBar, viewport]);

    // Code tab
    codeTree = el('nav', { class: 'dm-tree', 'aria-label': 'Files' });
    codeView = el('div', { class: 'dm-editor' }, [el('div', { class: 'dm-empty', text: 'Pick a file on the left.' })]);
    const code = el('section', { class: 'dm-panel dm-ide', 'data-panel': 'code' }, [codeTree, el('div', { class: 'dm-tree-resizer' }), codeView]);

    pane.append(resizer, head, el('div', { class: 'dm-body' }, [diagram, code]));
    document.body.appendChild(pane);

    wireResize(resizer);
    wireTreeResize(code.querySelector('.dm-tree-resizer'));
    wirePanZoom();
    codeView.addEventListener('click', onMarkerClick);
  }

  function applyWidth() {
    if (POPUP) return;
    const max = Math.max(360, window.innerWidth - 240);
    S.width = Math.min(Math.max(S.width, 360), max);
    document.documentElement.style.setProperty('--dm-w', S.width + 'px');
  }

  function wireResize(handle) {
    handle.addEventListener('pointerdown', e => {
      e.preventDefault();
      handle.setPointerCapture(e.pointerId);
      document.documentElement.classList.add('dm-resizing');
      const move = ev => { S.width = window.innerWidth - ev.clientX; applyWidth(); updatePageHighlight(); };
      const up = () => {
        handle.removeEventListener('pointermove', move); handle.removeEventListener('pointerup', up);
        document.documentElement.classList.remove('dm-resizing');
        store.set('width', S.width);
      };
      handle.addEventListener('pointermove', move); handle.addEventListener('pointerup', up);
    });
  }
  function wireTreeResize(handle) {
    const ide = handle.parentNode;
    const saved = store.get('treeWidth', 230);
    ide.style.setProperty('--dm-tree-w', saved + 'px');
    handle.addEventListener('pointerdown', e => {
      e.preventDefault(); handle.setPointerCapture(e.pointerId);
      const left = ide.getBoundingClientRect().left;
      const move = ev => { const w = Math.min(Math.max(ev.clientX - left, 140), 480); ide.style.setProperty('--dm-tree-w', w + 'px'); store.set('treeWidth', w); };
      const up = () => { handle.removeEventListener('pointermove', move); handle.removeEventListener('pointerup', up); };
      handle.addEventListener('pointermove', move); handle.addEventListener('pointerup', up);
    });
  }

  function setOpen(open) {
    S.open = open;
    if (!POPUP) store.set('open', open);
    if (open && !pane) buildPane();
    document.documentElement.classList.toggle('dm-open', open);
    syncToggle();
    if (!open) { setPicking(false); clearPageHighlight(); return; }
    applyWidth();
    loadHighlighter();
    setTab(S.tab);
  }

  function setTab(tab) {
    S.tab = tab; store.set('tab', tab);
    pane.querySelectorAll('.dm-tab').forEach(b => b.classList.toggle('active', b.dataset.tab === tab));
    pane.querySelectorAll('.dm-panel').forEach(p => p.classList.toggle('active', p.dataset.panel === tab));
    if (tab === 'diagram') ensureGraph().then(() => { if (!canvas.querySelector('.dm-card')) renderDiagram(true); });
    if (tab === 'code') ensureTree();
  }

  // ----------------------------------------------------------- the graph
  function ensureGraph() {
    if (S.graph) return Promise.resolve();
    canvas.appendChild(el('div', { class: 'dm-loading', text: 'Reading the code…' }));
    return Promise.all([getJSON(API + '/graph'), loadHighlighter()]).then(([g]) => {
      S.graph = g;
      g.nodes.forEach(n => { S.byId[n.id] = n; S.out[n.id] = []; S.inc[n.id] = []; });
      g.edges.forEach(e => { S.out[e.from].push(e); S.inc[e.to].push(e); });
      const l = canvas.querySelector('.dm-loading'); if (l) l.remove();
    }).catch(err => {
      const l = canvas.querySelector('.dm-loading');
      if (l) l.textContent = 'Could not load the diagram: ' + err.message;
      throw err;
    });
  }

  function rendersOtherPage(id) {
    return (S.out[id] || []).some(e => e.kind === 'renders' && S.byId[e.to].page && S.byId[e.to].page !== PAGE);
  }

  // Which shapes "This page" shows: this page's pieces, then everything they
  // use. A link to another page stops at that page's route.
  function computeVisible() {
    const g = S.graph;
    const vis = new Set();
    if (S.scope === 'all' || !g.pages[PAGE]) { g.nodes.forEach(n => vis.add(n.id)); return vis; }
    const page = g.pages[PAGE];
    const queue = page.pieces.filter(id => S.byId[id]);
    if (page.route) queue.push(page.route);
    queue.forEach(id => vis.add(id));
    while (queue.length) {
      const id = queue.shift();
      const n = S.byId[id];
      if (n.page && n.page !== PAGE) continue;            // another page's piece: show, don't follow
      S.out[id].forEach(e => {
        if (vis.has(e.to)) return;
        vis.add(e.to);
        const target = S.byId[e.to];
        // Following a link or redirect to a route that shows another page
        // would pull in that whole page; stop at the route instead.
        if ((e.kind === 'links to' || e.kind === 'redirects to') && target.layer === 'route' && rendersOtherPage(e.to)) return;
        queue.push(e.to);
      });
    }
    return vis;
  }

  function layerOf(n) { return LAYER_INDEX[n.layer] !== undefined ? LAYER_INDEX[n.layer] : 3; }

  function cardFor(n) {
    const tag = KIND_TAG[n.kind] || TAG[n.layer] || n.layer;
    const title = el('span', { class: 'dm-card-title', text: n.title });
    const headKids = [el('span', { class: 'dm-tag', text: tag }), title];
    if (n.route) headKids.push(el('span', { class: 'dm-route', text: (n.methods || ['GET']).join(' ') + ' ' + n.route }));
    if (n.page && n.page !== PAGE && n.layer === 'page') headKids.push(el('span', { class: 'dm-route', text: 'other page' }));
    const card = el('div', { class: `dm-card dm-l-${n.layer} dm-k-${n.kind}`, 'data-id': n.id }, [
      el('div', { class: 'dm-card-head' }, headKids),
    ]);
    if (n.file) {
      const where = n.start ? `${n.file} · lines ${n.start}–${n.end}` : n.file;
      const open = ev => { ev.stopPropagation(); openFile(n.file, n.start ? [n.start, n.end] : null, n.id); };
      card.appendChild(el('div', { class: 'dm-filerow' }, [
        el('button', { class: 'dm-viewcode', title: 'Open this code in the Files & code tab', onclick: open }, ['{ } View code']),
        el('button', { class: 'dm-file', title: 'Open in the code view', text: where, onclick: open }),
      ]));
    }
    if (n.explain) card.appendChild(el('p', { class: 'dm-explain', text: n.explain }));
    if (n.kind === 'table' && n.columns) {
      card.appendChild(el('div', { class: 'dm-cols' }, n.columns.map(c => el('span', { class: 'dm-col', text: c }))));
    }
    const isExpanded = S.expanded.has(n.id);
    const cb = codeBlock(n.code || '', n.lang, n.kind === 'table' || n.kind === 'external' || n.kind === 'module' ? null : n.start, { limit: isExpanded ? 0 : PREVIEW_LINES });
    if (n.kind === 'table' || n.kind === 'external' || n.kind === 'module') cb.node.classList.add('dm-nogut');
    card.appendChild(cb.node);
    if (cb.total > PREVIEW_LINES) {
      card.appendChild(el('button', { class: 'dm-more', text: isExpanded ? 'Show less ▴' : `Show all ${cb.total} lines ▾`,
        onclick: ev => { ev.stopPropagation(); toggleExpand(n.id); } }));
    }
    card.appendChild(el('div', { class: 'dm-links' }));
    card.addEventListener('click', ev => {
      if (ev.target.closest('.dm-chip, .dm-file, .dm-viewcode, .dm-more')) return;
      if (S.dragged) return;
      select(n.id, { push: true, center: S.view.s < 0.5 });
    });
    return card;
  }

  function toggleExpand(id) {
    if (S.expanded.has(id)) S.expanded.delete(id); else S.expanded.add(id);
    const old = canvas.querySelector(`.dm-card[data-id="${CSS.escape(id)}"]`);
    const fresh = cardFor(S.byId[id]);
    old.replaceWith(fresh);
    layout();
    markSelection();
  }

  function renderDiagram(refit) {
    if (!S.graph) return;
    S.visible = computeVisible();
    canvas.querySelectorAll('.dm-card, .dm-colhead').forEach(c => c.remove());
    // Column headers
    LAYERS.forEach((l, i) => {
      canvas.appendChild(el('div', { class: `dm-colhead dm-l-${l.id}`, style: `left:${i * (CARD_W + COL_GAP)}px;width:${CARD_W}px` }, [
        el('div', { class: 'dm-colhead-name', text: `${i + 1}. ${l.name}` }), el('div', { class: 'dm-colhead-blurb', text: l.blurb }),
      ]));
    });
    const cols = LAYERS.map(() => []);
    S.graph.nodes.forEach(n => { if (S.visible.has(n.id)) cols[layerOf(n)].push(n); });
    // Start in file order, page pieces in reading order, then nudge each
    // column toward its neighbours so arrows cross less.
    cols.forEach(c => c.sort((a, b) => ((a.page === PAGE ? 0 : 1) - (b.page === PAGE ? 0 : 1)) || (a.file || 'zz').localeCompare(b.file || 'zz') || ((a.start || 0) - (b.start || 0))));
    for (let pass = 0; pass < 4; pass++) {
      const rank = {};
      cols.forEach(c => c.forEach((n, i) => { rank[n.id] = i / Math.max(1, c.length - 1); }));
      cols.forEach((c, ci) => {
        if (ci === 0) return;                         // keep the page in reading order
        const score = {};
        c.forEach(n => {
          const ns = S.inc[n.id].concat(S.out[n.id]).map(e => e.from === n.id ? e.to : e.from).filter(id => S.visible.has(id) && rank[id] !== undefined && layerOf(S.byId[id]) !== ci);
          score[n.id] = ns.length ? ns.reduce((s, id) => s + rank[id], 0) / ns.length : rank[n.id];
        });
        c.sort((a, b) => score[a.id] - score[b.id]);
      });
    }
    S.cols = cols;
    cols.forEach(c => c.forEach(n => canvas.appendChild(cardFor(n))));
    layout();
    if (S.selected && !S.visible.has(S.selected)) S.selected = null;
    markSelection();
    renderTrail();
    if (refit) startView();
  }

  function layout() {
    S.cols.forEach((c, ci) => {
      let y = TOP;
      c.forEach(n => {
        const card = canvas.querySelector(`.dm-card[data-id="${CSS.escape(n.id)}"]`);
        if (!card) return;
        const x = ci * (CARD_W + COL_GAP);
        card.style.left = x + 'px'; card.style.top = y + 'px'; card.style.width = CARD_W + 'px';
        const h = card.offsetHeight;
        S.pos[n.id] = { x, y, w: CARD_W, h, col: ci };
        y += h + ROW_GAP;
      });
    });
    const maxY = Math.max(400, ...Object.values(S.pos).map(p => p.y + p.h)) + 200;
    const maxX = LAYERS.length * (CARD_W + COL_GAP) + 200;
    svg.setAttribute('width', maxX); svg.setAttribute('height', maxY);
    canvas.style.width = maxX + 'px'; canvas.style.height = maxY + 'px';
    drawEdges();
  }

  function edgeClass(kind) {
    if (/reads|writes/.test(kind)) return 'data';
    if (/renders|gets its data/.test(kind)) return 'render';
    if (/links|submits|requests|redirects|loads/.test(kind)) return 'web';
    if (/uses/.test(kind)) return 'uses';
    return 'calls';
  }

  function drawEdges() {
    svg.querySelectorAll('g.dm-edge').forEach(g => g.remove());
    const anchorY = p => p.y + Math.min(26, p.h / 2);
    S.graph.edges.forEach(e => {
      const a = S.pos[e.from], b = S.pos[e.to];
      if (!a || !b || !S.visible.has(e.from) || !S.visible.has(e.to)) return;
      let d;
      const ay = anchorY(a), by = anchorY(b);
      if (b.col > a.col) {
        const x1 = a.x + a.w, x2 = b.x - 2, dx = (x2 - x1) * 0.5;
        d = `M${x1},${ay} C${x1 + dx},${ay} ${x2 - dx},${by} ${x2},${by}`;
      } else if (b.col < a.col) {
        const x1 = a.x, x2 = b.x + b.w + 2, dx = (x1 - x2) * 0.5;
        d = `M${x1},${ay} C${x1 - dx},${ay} ${x2 + dx},${by} ${x2},${by}`;
      } else {
        const x = a.x + a.w, bulge = 50 + Math.min(70, Math.abs(by - ay) / 8);
        d = `M${x},${ay} C${x + bulge},${ay} ${x + bulge},${by} ${x + 2},${by}`;
      }
      const cls = edgeClass(e.kind);
      const g = document.createElementNS('http://www.w3.org/2000/svg', 'g');
      g.setAttribute('class', `dm-edge dm-e-${cls}`);
      g.dataset.from = e.from; g.dataset.to = e.to;
      g.innerHTML = `<path d="${d}" marker-end="url(#dm-arrow-${cls})"/><text class="dm-edge-label"></text>`;
      g.querySelector('text').textContent = e.kind;
      svg.appendChild(g);
    });
    placeEdgeLabels();
  }
  function placeEdgeLabels() {
    svg.querySelectorAll('g.dm-edge.dm-hot').forEach(g => {
      const p = g.querySelector('path'), t = g.querySelector('text');
      const len = p.getTotalLength(), pt = p.getPointAtLength(len * 0.5);
      t.setAttribute('x', pt.x); t.setAttribute('y', pt.y - 6);
    });
  }

  // ------------------------------------------------------ select and step
  function select(id, opts) {
    opts = opts || {};
    if (!S.visible.has(id)) { S.scope = 'all'; scopeSel.value = 'all'; store.set('scope', 'all'); renderDiagram(false); }
    S.selected = id;
    if (opts.push) {
      if (S.trail[S.trailAt] !== id) { S.trail = S.trail.slice(0, S.trailAt + 1); S.trail.push(id); S.trailAt = S.trail.length - 1; }
    }
    markSelection();
    renderTrail();
    if (opts.center) centerOn(id);
    const n = S.byId[id];
    if (n.page === PAGE && n.selector) highlightOnPage(n); else clearPageHighlight();
  }

  function markSelection() {
    const id = S.selected;
    const near = new Set();
    if (id) S.out[id].concat(S.inc[id]).forEach(e => { near.add(e.from); near.add(e.to); });
    canvas.querySelectorAll('.dm-card').forEach(c => {
      c.classList.toggle('dm-sel', c.dataset.id === id);
      c.classList.toggle('dm-near', !!id && c.dataset.id !== id && near.has(c.dataset.id));
      c.classList.toggle('dm-dim', !!id && !near.has(c.dataset.id));
      const links = c.querySelector('.dm-links');
      links.innerHTML = '';
      if (c.dataset.id === id) links.appendChild(linkChips(id));
    });
    svg.querySelectorAll('g.dm-edge').forEach(g => {
      const hot = !!id && (g.dataset.from === id || g.dataset.to === id);
      g.classList.toggle('dm-hot', hot);
      g.classList.toggle('dm-dim', !!id && !hot);
      if (hot) svg.appendChild(g);                   // draw on top
    });
    placeEdgeLabels();
  }

  function linkChips(id) {
    const box = el('div');
    const mk = (edges, dir) => {
      if (!edges.length) return;
      const row = el('div', { class: 'dm-chiprow' }, [el('span', { class: 'dm-chiplabel', text: dir === 'out' ? 'Uses →' : '← Used by' })]);
      // Same-named shapes from other pages (every page has a "Page frame and header")
      // would repeat; keep one chip per name, preferring this page's shape.
      const seen = new Set();
      const ends = edges.map(e => ({ e, other: S.byId[dir === 'out' ? e.to : e.from] }))
        .sort((a, b) => (b.other.page === PAGE) - (a.other.page === PAGE));
      ends.forEach(({ e, other }) => {
        const key = e.kind + '|' + other.title;
        if (seen.has(key)) return;
        seen.add(key);
        // Outgoing reads "calls get_report()"; incoming reads "Total Reports card gets its data from this".
        const parts = dir === 'out'
          ? [el('span', { class: 'dm-chip-kind', text: e.kind }), other.title]
          : [other.title, el('span', { class: 'dm-chip-kind dm-chip-kind-after', text: e.kind + ' this' })];
        row.appendChild(el('button', { class: `dm-chip dm-l-${other.layer}`,
          title: dir === 'out' ? `This ${e.kind} ${other.title}` : `${other.title} ${e.kind} this`,
          onclick: ev => { ev.stopPropagation(); select(other.id, { push: true, center: true }); } }, parts));
      });
      box.appendChild(row);
    };
    mk(S.out[id], 'out');
    mk(S.inc[id], 'in');
    return box;
  }

  function renderTrail() {
    trailBar.innerHTML = '';
    if (!S.trail.length) { trailBar.appendChild(el('span', { class: 'dm-trail-hint', text: 'Your path will show here as you step through the code.' })); return; }
    trailBar.appendChild(el('button', { class: 'dm-btn dm-icon', title: 'Back a step', disabled: S.trailAt <= 0 ? '' : null,
      onclick: () => { if (S.trailAt > 0) { S.trailAt--; select(S.trail[S.trailAt], { center: true }); } }, text: '‹' }));
    trailBar.appendChild(el('button', { class: 'dm-btn dm-icon', title: 'Forward a step', disabled: S.trailAt >= S.trail.length - 1 ? '' : null,
      onclick: () => { if (S.trailAt < S.trail.length - 1) { S.trailAt++; select(S.trail[S.trailAt], { center: true }); } }, text: '›' }));
    const crumbs = el('div', { class: 'dm-crumbs' });
    S.trail.forEach((id, i) => {
      if (i) crumbs.appendChild(el('span', { class: 'dm-crumb-sep', text: '→' }));
      const n = S.byId[id];
      crumbs.appendChild(el('button', { class: `dm-crumb dm-l-${n.layer}${i === S.trailAt ? ' active' : ''}`, text: n.title,
        onclick: () => { S.trailAt = i; select(id, { center: true }); } }));
    });
    trailBar.appendChild(crumbs);
    trailBar.appendChild(el('button', { class: 'dm-btn', text: 'Clear', onclick: () => { S.trail = []; S.trailAt = -1; S.selected = null; markSelection(); renderTrail(); clearPageHighlight(); } }));
    const active = crumbs.querySelector('.active');
    if (active) active.scrollIntoView({ block: 'nearest', inline: 'nearest' });
  }

  // ----------------------------------------------------------- pan & zoom
  function applyView(animate) {
    canvas.classList.toggle('dm-anim', !!animate);
    canvas.style.transform = `translate(${S.view.x}px, ${S.view.y}px) scale(${S.view.s})`;
  }
  function zoomBy(f, cx, cy) {
    const r = viewport.getBoundingClientRect();
    cx = cx === undefined ? r.width / 2 : cx; cy = cy === undefined ? r.height / 2 : cy;
    const s = Math.min(1.6, Math.max(0.15, S.view.s * f));
    S.view.x = cx - (cx - S.view.x) * (s / S.view.s);
    S.view.y = cy - (cy - S.view.y) * (s / S.view.s);
    S.view.s = s; applyView(false);
  }
  function fit() {
    const ps = Object.entries(S.pos).filter(([id]) => S.visible.has(id)).map(([, p]) => p);
    if (!ps.length) return;
    const r = viewport.getBoundingClientRect();
    const minX = 0, maxX = Math.max(...ps.map(p => p.x + p.w)) + 20;
    const maxY = Math.min(Math.max(...ps.map(p => p.y + p.h)), 2600);
    S.view.s = Math.min(1, Math.max(0.15, Math.min((r.width - 40) / (maxX - minX), (r.height - 30) / (maxY + 20))));
    S.view.x = 20; S.view.y = 10;
    applyView(true);
  }
  // Open at a size where the code is readable (about three columns across);
  // the Fit button still zooms out to show everything.
  function startView() {
    const r = viewport.getBoundingClientRect();
    S.view.s = Math.min(0.85, Math.max(0.45, (r.width - 40) / (3 * (CARD_W + COL_GAP))));
    S.view.x = 20; S.view.y = 10;
    applyView(true);
  }
  function centerOn(id) {
    const p = S.pos[id]; if (!p) return;
    const r = viewport.getBoundingClientRect();
    if (S.view.s < 0.55) S.view.s = 0.75;
    S.view.x = r.width / 2 - (p.x + p.w / 2) * S.view.s;
    S.view.y = r.height * 0.12 - p.y * S.view.s;
    applyView(true);
  }
  function wirePanZoom() {
    let drag = null;
    viewport.addEventListener('pointerdown', e => {
      if (e.button !== 0 || e.target.closest('button, a, select')) return;
      drag = { x: e.clientX, y: e.clientY, vx: S.view.x, vy: S.view.y, moved: false };
      S.dragged = false;
    });
    window.addEventListener('pointermove', e => {
      if (!drag) return;
      const dx = e.clientX - drag.x, dy = e.clientY - drag.y;
      if (!drag.moved && Math.abs(dx) + Math.abs(dy) < 4) return;
      drag.moved = true; S.dragged = true;
      viewport.classList.add('dm-grabbing');
      S.view.x = drag.vx + dx; S.view.y = drag.vy + dy; applyView(false);
    });
    window.addEventListener('pointerup', () => {
      if (!drag) return;
      viewport.classList.remove('dm-grabbing');
      drag = null; setTimeout(() => { S.dragged = false; }, 0);
    });
    viewport.addEventListener('wheel', e => {
      e.preventDefault();
      const r = viewport.getBoundingClientRect();
      if (e.ctrlKey || e.metaKey) zoomBy(Math.exp(-e.deltaY * 0.0022), e.clientX - r.left, e.clientY - r.top);
      else { S.view.x -= e.deltaX; S.view.y -= e.deltaY; applyView(false); }
    }, { passive: false });
  }

  // ------------------------------------------------- the page <-> diagram
  function piecesOnPage() {
    return (S.graph && S.graph.pages[PAGE] ? S.graph.pages[PAGE].pieces : []).map(id => S.byId[id]).filter(n => n && n.selector);
  }
  function safeQuery(sel) { const d = hostDoc(); if (!d) return []; try { return [...d.querySelectorAll(sel)]; } catch (e) { return []; } }
  function visibleEls(els) { return els.filter(x => !(pane && pane.contains(x)) && x.getClientRects().length); }

  // The boxes drawn over the page live in the page's own document, so in the
  // popup they appear in the app window.
  function hlLayer() {
    const d = hostDoc(); if (!d || !d.body) return null;
    let l = d.querySelector('.dm-page-hl-layer');
    if (!l) { l = d.createElement('div'); l.className = 'dm-page-hl-layer'; d.body.appendChild(l); }
    return l;
  }
  function highlightOnPage(n) {
    clearPageHighlight();
    const els = visibleEls(safeQuery(n.selector));
    if (!els.length) return;
    S.hlEls = els; S.hlTitle = n.title;
    els[0].scrollIntoView({ behavior: 'smooth', block: 'center' });
    updatePageHighlight();
  }
  function updatePageHighlight() {
    const layer = hlLayer(); if (!layer) return;
    const d = layer.ownerDocument;
    layer.innerHTML = '';
    (S.hlEls || []).forEach((x, i) => {
      if (!x.isConnected) return;
      const r = x.getBoundingClientRect();
      const box = d.createElement('div');
      box.className = 'dm-page-hl';
      box.style.cssText = `left:${r.left - 4}px;top:${r.top - 4}px;width:${r.width + 8}px;height:${r.height + 8}px`;
      if (i === 0) { const tag = d.createElement('span'); tag.className = 'dm-page-hl-tag'; tag.textContent = S.hlTitle; box.appendChild(tag); }
      layer.appendChild(box);
    });
  }
  function clearPageHighlight() { S.hlEls = null; const d = hostDoc(); const l = d && d.querySelector('.dm-page-hl-layer'); if (l) l.innerHTML = ''; }

  function pieceAt(target) {
    let best = null, bestArea = Infinity;
    piecesOnPage().forEach(n => {
      safeQuery(n.selector).forEach(x => {
        if (x.contains(target)) {
          const r = x.getBoundingClientRect(), a = r.width * r.height;
          if (a < bestArea) { best = { n, x }; bestArea = a; }
        }
      });
    });
    return best;
  }
  function setPicking(on) {
    S.picking = on;
    if (pickBtn) pickBtn.classList.toggle('active', on);
    const d = hostDoc();
    if (d) d.documentElement.classList.toggle('dm-picking', on);
    if (!on && !S.hlEls) clearPageHighlight();
    if (on) ensureGraph();
  }

  // Listeners on the page being explained. In the popup they are added again
  // each time the app window loads a new page.
  function onHostScroll() { if (S.hlEls) updatePageHighlight(); }
  function onPickMove(e) {
    if (!S.picking || !S.graph || (pane && pane.contains(e.target))) return;
    const hit = pieceAt(e.target);
    S.hlEls = hit ? [hit.x] : null; S.hlTitle = hit ? hit.n.title : '';
    updatePageHighlight();
  }
  function onPickClick(e) {
    if (!S.picking || (pane && pane.contains(e.target))) return;
    e.preventDefault(); e.stopPropagation();
    const hit = pieceAt(e.target);
    setPicking(false);
    if (hit) {
      if (POPUP) { try { window.focus(); } catch (err) {} }
      setTab('diagram');
      ensureGraph().then(() => { if (!canvas.querySelector('.dm-card')) renderDiagram(false); select(hit.n.id, { push: true, center: true }); });
    }
  }
  function onKey(e) {
    if (e.key === 'Escape' && S.picking) { setPicking(false); return; }
    if (POPUP) return;
    const typing = /input|textarea|select/i.test(e.target.tagName) || e.target.isContentEditable;
    if (!typing && e.key === '`' && !e.ctrlKey && !e.metaKey && !e.altKey) toggleDevMode();
  }
  let wiredDoc = null;
  function wireHost() {
    const w = hostWin(); if (!w || w.document === wiredDoc) return false;
    wiredDoc = w.document;
    w.addEventListener('scroll', onHostScroll, { passive: true });
    w.addEventListener('resize', onHostScroll);
    wiredDoc.addEventListener('mousemove', onPickMove, true);
    wiredDoc.addEventListener('click', onPickClick, true);
    wiredDoc.addEventListener('keydown', onKey);
    return true;
  }
  if (!POPUP) {
    wireHost();
    window.addEventListener('resize', () => { if (pane && S.open) applyWidth(); });
  } else {
    document.addEventListener('keydown', onKey);
  }

  // ------------------------------------------------------ separate window
  function toast(msg) {
    const t = el('div', { class: 'dm-toast', role: 'status', text: msg });
    document.body.appendChild(t);
    setTimeout(() => t.remove(), 6000);
  }
  function popOut() {
    const w = Math.min(1280, screen.availWidth - 40), h = Math.min(900, screen.availHeight - 40);
    const win = window.open(CFG.window || '/dev/window', WIN_NAME, `popup=yes,width=${w},height=${h}`);
    if (!win) { toast('Your browser blocked the new window. Allow pop-ups for this site, then try again.'); return; }
    setOpen(false);
    setPopped(true);
    try { win.focus(); } catch (e) {}
  }
  function setPopped(on) { S.popped = on; syncToggle(); }
  function syncToggle() {
    const t = document.querySelector('.dm-toggle'); if (!t) return;
    t.setAttribute('aria-pressed', S.open || S.popped ? 'true' : 'false');
    t.classList.toggle('dm-popped', S.popped);
    t.title = S.popped ? 'Developer mode is open in its own window. Click to close it.' : 'Developer mode: see the code behind this page (shortcut: `)';
  }
  function toggleDevMode() {
    if (S.popped) { post('close'); setPopped(false); return; }
    setOpen(!S.open);
  }
  function dockBack() { post('dock'); window.close(); }

  // In the popup: notice when the app window moves to another page, and
  // follow it.
  function followHost() {
    const w = hostWin();
    if (!w) { setHostNote(null); return; }
    let d; try { d = w.document; } catch (e) { setHostNote(null); return; }
    if (d.readyState === 'loading' || !wireHost()) return;
    setPicking(false);
    S.hlEls = null;
    const page = (w.DEVMODE && w.DEVMODE.page) || '';
    setHostNote(d.title.split(' - ')[0] || 'the app');
    if (page !== PAGE) {
      PAGE = page;
      if (S.graph && canvas.querySelector('.dm-card')) renderDiagram(S.scope === 'page');
    }
    post('here');
  }
  function setHostNote(title) {
    if (!hostNote) return;
    hostNote.textContent = title ? 'Following: ' + title : 'App window closed';
    hostNote.classList.toggle('dm-host-off', !title);
    document.title = 'Dev mode' + (title ? ' · ' + title : '');
  }

  if (chan) chan.onmessage = ({ data }) => {
    if (!data || !data.type) return;
    if (POPUP) {
      if (data.tab !== hostTab()) return;
      if (data.type === 'hello') { followHost(); post('here'); }
      if (data.type === 'close') window.close();
    } else {
      if (data.tab !== TAB) return;
      if (data.type === 'here') { if (S.open) setOpen(false); setPopped(true); }
      if (data.type === 'gone') { setPopped(false); clearPageHighlight(); }
      if (data.type === 'dock') { setPopped(false); clearPageHighlight(); setOpen(true); }
    }
  };

  // ------------------------------------------------------------ IDE view
  function ensureTree() {
    if (S.tree) return Promise.resolve();
    codeTree.innerHTML = '<div class="dm-empty">Loading files…</div>';
    return Promise.all([getJSON(API + '/tree'), loadHighlighter()]).then(([t]) => {
      S.tree = t;
      codeTree.innerHTML = '';
      codeTree.appendChild(el('div', { class: 'dm-tree-root', text: t.name.toUpperCase() }));
      codeTree.appendChild(treeList(t.children, 0));
      if (S.pendingOpen) { const p = S.pendingOpen; S.pendingOpen = null; openFile(p[0], p[1], p[2]); }
      else if (!S.file) openFile(store.get('file', 'app.py'));
    }).catch(err => { codeTree.innerHTML = ''; codeTree.appendChild(el('div', { class: 'dm-empty', text: 'Could not load files: ' + err.message })); });
  }
  const OPEN_DIRS = store.get('openDirs', ['templates', 'utils', 'static']);
  function fileIcon(name) {
    const ext = name.split('.').pop().toLowerCase();
    return { py: 'py', html: '<>', css: '#', js: 'js', md: 'md', svg: '◇', png: '▣', pdf: 'pdf', xlsx: 'xls', txt: '≡' }[ext] || '·';
  }
  function treeList(items, depth, prefix) {
    const ul = el('ul', { class: 'dm-tree-list' });
    items.forEach(it => {
      const path = (prefix ? prefix + '/' : '') + it.name;
      if (it.type === 'dir') {
        const open = OPEN_DIRS.includes(path);
        const li = el('li', { class: 'dm-dir' + (open ? ' open' : '') });
        const row = el('button', { class: 'dm-tree-row', style: `padding-left:${8 + depth * 14}px`, onclick: () => {
          li.classList.toggle('open');
          const i = OPEN_DIRS.indexOf(path);
          if (li.classList.contains('open') && i < 0) OPEN_DIRS.push(path); else if (i >= 0) OPEN_DIRS.splice(i, 1);
          store.set('openDirs', OPEN_DIRS);
        } }, [el('span', { class: 'dm-caret', text: '›' }), el('span', { class: 'dm-folder', text: '▪' }), it.name]);
        li.append(row, treeList(it.children, depth + 1, path));
        ul.appendChild(li);
      } else {
        ul.appendChild(el('li', {}, [el('button', { class: 'dm-tree-row dm-file-row', 'data-path': it.path, style: `padding-left:${22 + depth * 14}px`,
          title: it.path, onclick: () => openFile(it.path) },
          [el('span', { class: `dm-ficon dm-f-${(it.name.split('.').pop() || '').toLowerCase()}`, text: fileIcon(it.name) }), it.name])]));
      }
    });
    return ul;
  }

  function openFile(path, range, fromId) {
    if (S.tab !== 'code') setTab('code');
    if (!S.tree) { S.pendingOpen = [path, range, fromId]; return; }
    S.file = path; store.set('file', path);
    codeTree.querySelectorAll('.dm-file-row').forEach(r => r.classList.toggle('active', r.dataset.path === path));
    // open the folders above the file
    const row = codeTree.querySelector(`.dm-file-row[data-path="${CSS.escape(path)}"]`);
    if (row) { let p = row.parentNode; while (p && p !== codeTree) { if (p.classList && p.classList.contains('dm-dir')) p.classList.add('open'); p = p.parentNode; } row.scrollIntoView({ block: 'nearest' }); }
    codeView.innerHTML = '<div class="dm-empty">Opening…</div>';
    getJSON(API + '/file?path=' + encodeURIComponent(path)).then(f => {
      codeView.innerHTML = '';
      const crumbs = path.split('/');
      const bar = el('div', { class: 'dm-editor-bar' }, [
        el('div', { class: 'dm-editor-tab' }, [el('span', { class: `dm-ficon dm-f-${(crumbs[crumbs.length - 1].split('.').pop() || '').toLowerCase()}`, text: fileIcon(crumbs[crumbs.length - 1]) }), crumbs[crumbs.length - 1]]),
        el('div', { class: 'dm-editor-path', text: crumbs.join(' › ') }),
        el('div', { class: 'dm-editor-meta', text: `${f.lang || 'binary'} · ${(f.size / 1024).toFixed(1)} KB` }),
      ]);
      codeView.appendChild(bar);
      const from = fromId && S.byId[fromId];
      if (from) {
        // Came here from a diagram box: say which one, and offer the way back.
        codeView.appendChild(el('div', { class: 'dm-from' }, [
          el('span', { class: 'dm-from-text' }, ['Showing the code for ', el('strong', { text: from.title }),
            from.start ? ` (lines ${from.start}–${from.end}, highlighted)` : '']),
          el('button', { class: 'dm-from-back', 'data-node': from.id, title: 'Go back to this shape in the diagram' }, ['← Back to it in the diagram']),
        ]));
      }
      const body = el('div', { class: 'dm-editor-body' });
      codeView.appendChild(body);
      if (f.binary) {
        body.appendChild(f.image
          ? el('div', { class: 'dm-binary' }, [el('img', { src: f.image, alt: path }), el('p', { text: 'An image file. It is served as-is from the static folder.' })])
          : el('div', { class: 'dm-binary' }, [el('p', { text: 'This is a binary file (not text), so there is no code to show.' })]));
        return;
      }
      const markers = {};
      if (S.graph) S.graph.nodes.forEach(n => { if (n.file === path && n.start && n.kind !== 'table') (markers[n.start] = markers[n.start] || []).push(n); });
      const cb = codeBlock(f.text, f.lang, 1, { hl: range, markers });
      cb.node.classList.add('dm-code-full');
      body.appendChild(cb.node);
      if (range) {
        const line = body.querySelector(`.dm-ln[data-line="${range[0]}"]`);
        if (line) body.scrollTop = Math.max(0, line.offsetTop - 60);
      }
      if (!S.graph) ensureGraph().then(() => { if (S.file === path) openFile(path, range, fromId); }).catch(() => {});
    }).catch(err => { codeView.innerHTML = ''; codeView.appendChild(el('div', { class: 'dm-empty', text: err.message })); });
  }
  function onMarkerClick(e) {
    const b = e.target.closest('.dm-mark, .dm-lens-btn, .dm-from-back'); if (!b) return;
    const id = b.dataset.node;
    setTab('diagram');
    ensureGraph().then(() => { if (!canvas.querySelector('.dm-card')) renderDiagram(false); select(id, { push: true, center: true }); });
  }

  // --------------------------------------------------------------- start
  function addToggle() {
    const header = document.querySelector('header');
    const btn = el('button', { class: 'dm-toggle', type: 'button', 'aria-pressed': 'false', title: 'Developer mode: see the code behind this page (shortcut: `)',
      onclick: toggleDevMode }, [el('span', { class: 'dm-toggle-icon', text: '</>' }), el('span', { class: 'dm-toggle-label', text: 'Dev mode' })]);
    if (header) {
      const user = header.querySelector('.header-user');
      if (user) user.before(btn); else header.appendChild(btn);
    } else {
      btn.classList.add('dm-toggle-float'); document.body.appendChild(btn);
    }
  }

  function start() {
    if (POPUP) {
      document.documentElement.classList.add('dm-popup');
      setOpen(true);
      followHost();
      setInterval(followHost, 500);
      window.addEventListener('pagehide', () => { setPicking(false); clearPageHighlight(); post('gone'); });
      return;
    }
    addToggle();
    post('hello');
    const q = new URLSearchParams(location.search).get('dev');
    if (q === '1') S.open = true;
    if (q === '0') S.open = false;
    if (S.open) setOpen(true);
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start); else start();
})();
