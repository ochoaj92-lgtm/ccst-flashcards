"""Local HTTP web UI fallback using Python stdlib only (works on Windows/macOS/Linux)."""

from __future__ import annotations

import json
import threading
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from .model import (
    DOMAINS,
    STUDY_MODES,
    ProgressStore,
    load_cards,
    summarize_stats,
)

HTML_PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Cisco CCST Networking Flashcards (100-150)</title>
<style>
  :root {
    --bg: #12161d; --surface: #1b222d; --surface2: #242d3b; --border: #313d50;
    --fg: #eef2f7; --muted: #98a6ba; --accent: #049fd9; --accent-bg: rgba(4,159,217,0.16);
    --ok: #26a269; --ok-bg: rgba(38,162,105,0.16); --bad: #e01b24; --bad-bg: rgba(224,27,36,0.16);
    --warn: #e5a50a; --warn-bg: rgba(229,165,10,0.18);
  }
  body.light {
    --bg: #f3f6fa; --surface: #ffffff; --surface2: #eef2f7; --border: #d0d9e4;
    --fg: #18202b; --muted: #5a6778; --accent: #007db8; --accent-bg: rgba(0,125,184,0.12);
    --ok: #1b8a55; --ok-bg: rgba(38,162,105,0.12); --bad: #c01c28; --bad-bg: rgba(224,27,36,0.10);
    --warn: #946200; --warn-bg: rgba(229,165,10,0.16);
  }
  * { box-sizing: border-box; }
  body {
    margin: 0; font-family: system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
    background: var(--bg); color: var(--fg); line-height: 1.45;
  }
  .wrap { max-width: 900px; margin: 0 auto; padding: 16px; }
  header {
    display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center;
    gap: 12px; margin-bottom: 14px;
  }
  h1 { margin: 0; font-size: 1.25rem; }
  .sub { font-size: 0.88rem; color: var(--muted); }
  .toolbar, .filters { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
  .filters { margin-bottom: 10px; }
  button, select, input {
    font: inherit; color: var(--fg); background: var(--surface2);
    border: 1px solid var(--border); border-radius: 10px; padding: 8px 12px;
  }
  button { cursor: pointer; font-weight: 600; }
  button:hover:not(:disabled) { border-color: var(--accent); }
  button:disabled { opacity: 0.45; cursor: default; }
  button.primary { background: var(--accent); border-color: var(--accent); color: #fff; }
  button.active { background: var(--accent-bg); border-color: var(--accent); color: var(--accent); }
  select, input { flex: 1; min-width: 170px; background: var(--surface); }
  .progress-row { display: flex; align-items: center; gap: 12px; margin-bottom: 14px; }
  .bar { flex: 1; height: 8px; background: var(--surface2); border-radius: 999px; overflow: hidden; }
  .bar > div { height: 100%; background: var(--accent); width: 0%; transition: width 150ms ease; }
  .card {
    background: var(--surface); border: 1px solid var(--border); border-radius: 16px;
    padding: 22px; box-shadow: 0 4px 18px rgba(0,0,0,0.16);
  }
  .meta { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin-bottom: 14px; }
  .pill {
    font-size: 0.82rem; font-weight: 700; padding: 3px 10px; border-radius: 999px;
    background: var(--surface2); color: var(--fg);
  }
  .pill.domain { background: var(--accent-bg); color: var(--accent); }
  .pill.mastered { background: var(--ok-bg); color: var(--ok); }
  .pill.review { background: var(--warn-bg); color: var(--warn); }
  .spacer { flex: 1; }
  .question { font-size: 1.2rem; font-weight: 600; margin-bottom: 16px; }
  .options { display: flex; flex-direction: column; gap: 10px; }
  .opt {
    display: flex; align-items: center; gap: 12px; text-align: left; width: 100%;
    padding: 13px 15px; border-radius: 12px; background: var(--surface2); border: 1px solid var(--border);
  }
  .opt:hover:not(:disabled) { border-color: var(--accent); background: var(--accent-bg); }
  .keycap {
    min-width: 30px; height: 30px; display: inline-flex; align-items: center; justify-content: center;
    border-radius: 8px; background: rgba(128,128,128,0.18); font-weight: 700;
  }
  .opt.correct { background: var(--ok-bg); border: 2px solid var(--ok); }
  .opt.correct .keycap { background: var(--ok); color: #fff; }
  .opt.wrong { background: var(--bad-bg); border: 2px solid var(--bad); }
  .opt.wrong .keycap { background: var(--bad); color: #fff; }
  .opt.dim { opacity: 0.62; }
  .explain {
    margin-top: 16px; padding: 14px 16px; border-radius: 12px;
    background: var(--accent-bg); border-left: 4px solid var(--accent);
  }
  .explain.correct { background: var(--ok-bg); border-left-color: var(--ok); }
  .explain.wrong { background: var(--bad-bg); border-left-color: var(--bad); }
  .nav { display: flex; justify-content: space-between; gap: 10px; margin-top: 16px; }
  .hint { text-align: center; font-size: 0.82rem; color: var(--muted); margin-top: 10px; }
  dialog {
    background: var(--surface); color: var(--fg); border: 1px solid var(--border);
    border-radius: 16px; max-width: 620px; width: 92%; padding: 20px;
  }
  dialog::backdrop { background: rgba(0,0,0,0.55); }
  .dom-row {
    padding: 10px 12px; border: 1px solid var(--border); border-radius: 10px; margin-top: 8px;
  }
</style>
</head>
<body>
<div class="wrap">
  <header>
    <div>
      <h1>Cisco CCST Networking (100-150)</h1>
      <div class="sub" id="subtitle">Loading 300 flashcards...</div>
    </div>
    <div class="toolbar">
      <button id="statsBtn">Domains &amp; Stats</button>
      <button id="shuffleDeckBtn">Shuffle Deck</button>
      <button id="mixOptsBtn" class="active">Mix A-D</button>
      <button id="themeBtn">Theme</button>
      <button id="resetBtn">Reset</button>
    </div>
  </header>

  <div class="filters">
    <select id="domainSelect"></select>
    <select id="modeSelect"></select>
    <input id="searchInput" type="search" placeholder="Search questions, commands, card #...">
  </div>

  <div class="progress-row">
    <div class="bar"><div id="progressFill"></div></div>
    <div id="counter" class="sub">0 / 0</div>
  </div>

  <div class="card" id="cardContainer"></div>

  <div class="nav">
    <button id="prevBtn">&larr; Previous</button>
    <div style="display:flex;gap:8px;">
      <button id="revealBtn">Reveal Answer</button>
      <button id="nextBtn" class="primary">Next Card &rarr;</button>
    </div>
  </div>
  <div class="hint">Shortcuts: 1–4 or A–D answer &middot; Space reveal/next &middot; &larr;/&rarr; navigate &middot; F flag &middot; S shuffle</div>
</div>

<dialog id="statsDialog">
  <div style="display:flex;justify-content:space-between;align-items:center;">
    <h2 style="margin:0;font-size:1.1rem;">CCST Domain Progress</h2>
    <button onclick="document.getElementById('statsDialog').close()">Close</button>
  </div>
  <div id="statsBody" style="margin-top:12px;"></div>
</dialog>

<script>
const LETTERS = ['A','B','C','D'];
let allCards = [], domains = [], modes = [], progress = {};
let deck = [], idx = 0, answered = false, dispOpts = [], dispCorrect = 0;
let shuffleDeck = false, mixOpts = true, streak = 0, bestStreak = 0;

async function api(path, body) {
  const res = await fetch(path, body ? {
    method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify(body)
  } : {});
  return res.json();
}

function shuffleArr(arr) {
  const copy = arr.slice();
  for (let i = copy.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [copy[i], copy[j]] = [copy[j], copy[i]];
  }
  return copy;
}

function rebuildDeck(resetIdx = true) {
  const dom = document.getElementById('domainSelect').value;
  const mode = document.getElementById('modeSelect').value;
  const q = document.getElementById('searchInput').value.trim().toLowerCase();
  let filtered = allCards.filter(c => {
    if (dom !== 'ALL' && c.domain !== dom) return false;
    const p = progress[c.id];
    if (mode === 'unanswered' && p && p.attempts > 0) return false;
    if (mode === 'review' && (!p || p.last_correct !== 0)) return false;
    if (mode === 'flagged' && (!p || !p.flagged)) return false;
    if (q) {
      const hay = [c.id, c.domain, c.objective, c.question, ...c.options].join(' ').toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });
  if (mode === 'quick25') filtered = shuffleArr(filtered).slice(0, 25);
  else if (mode === 'exam50') filtered = shuffleArr(filtered).slice(0, 50);
  else if (shuffleDeck) filtered = shuffleArr(filtered);

  deck = filtered;
  if (resetIdx) idx = 0;
  else if (idx >= deck.length) idx = Math.max(0, deck.length - 1);
  renderCard();
  updateStats();
}

function updateStats() {
  let ans = 0, mast = 0, attempts = 0, corr = 0;
  for (const c of allCards) {
    const p = progress[c.id];
    if (!p) continue;
    if (p.attempts > 0) { ans++; attempts += p.attempts; corr += p.correct; }
    if (p.last_correct === 1) mast++;
  }
  const acc = attempts ? Math.round((corr / attempts) * 100) : 0;
  document.getElementById('subtitle').textContent =
    `${ans}/${allCards.length} studied · ${mast} mastered · ${acc}% accuracy · Streak ${streak}`;
}

function renderCard() {
  const container = document.getElementById('cardContainer');
  const prev = document.getElementById('prevBtn');
  const next = document.getElementById('nextBtn');
  const rev = document.getElementById('revealBtn');
  if (!deck.length) {
    document.getElementById('counter').textContent = '0 / 0';
    document.getElementById('progressFill').style.width = '0%';
    prev.disabled = next.disabled = rev.disabled = true;
    container.innerHTML = `<div style="text-align:center;padding:30px 10px;">
      <h3>No Matching Flashcards</h3>
      <p class="sub">Adjust your domain, study mode, or search filter.</p>
      <button class="primary" onclick="clearFilters()">Show All 300 Cards</button>
    </div>`;
    return;
  }
  const c = deck[idx];
  const p = progress[c.id] || {attempts:0, correct:0, last_correct:null, flagged:false};
  answered = false;
  let order = [0,1,2,3];
  if (mixOpts) order = shuffleArr(order);
  dispOpts = order.map(i => c.options[i]);
  dispCorrect = order.indexOf(c.correct_index);

  document.getElementById('counter').textContent = `Card ${idx + 1} / ${deck.length}`;
  document.getElementById('progressFill').style.width = `${((idx + 1) / deck.length) * 100}%`;
  prev.disabled = idx === 0;
  next.disabled = rev.disabled = false;

  const statusText = p.last_correct === 1 ? 'Mastered' : (p.last_correct === 0 ? 'Needs Review' : 'New');
  const statusCls = p.last_correct === 1 ? 'mastered' : (p.last_correct === 0 ? 'review' : '');

  container.innerHTML = `
    <div class="meta">
      <span class="pill domain">${esc(c.domain)}</span>
      <span class="pill">${esc(c.objective)}</span>
      <span class="pill ${statusCls}">${statusText}</span>
      <span class="spacer"></span>
      <span class="sub">Card #${c.id}</span>
      <button onclick="toggleFlag()" class="${p.flagged ? 'active' : ''}">${p.flagged ? '★ Flagged' : '☆ Flag'}</button>
    </div>
    <div class="question">${esc(c.question)}</div>
    <div class="options" id="optsList">
      ${dispOpts.map((o, i) => `<button class="opt" onclick="choose(${i})">
        <span class="keycap">${LETTERS[i]}</span>
        <span style="flex:1;">${esc(o)}</span>
        <span class="mark"></span>
      </button>`).join('')}
    </div>
    <div id="explainBox"></div>
  `;
}

function esc(s) {
  return String(s).replace(/[&<>"']/g, m => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[m]));
}

async function choose(i) {
  if (answered || !deck.length) return;
  answered = true;
  const c = deck[idx];
  const isOk = i === dispCorrect;
  const resp = await api('/api/answer', {card_id: c.id, is_correct: isOk});
  progress[c.id] = resp.progress;
  streak = resp.streak;
  bestStreak = resp.best_streak;
  showFeedback(i, isOk, false, c.explanation);
  updateStats();
}

function reveal() {
  if (answered || !deck.length) return;
  answered = true;
  showFeedback(null, true, true, deck[idx].explanation);
}

function showFeedback(chosen, isOk, revealedOnly, explanation) {
  document.getElementById('revealBtn').disabled = true;
  document.querySelectorAll('#optsList .opt').forEach((btn, i) => {
    btn.disabled = true;
    const mark = btn.querySelector('.mark');
    if (i === dispCorrect) { btn.classList.add('correct'); mark.textContent = '✓'; }
    else if (chosen !== null && i === chosen) { btn.classList.add('wrong'); mark.textContent = '✗'; }
    else btn.classList.add('dim');
  });
  const cls = revealedOnly ? '' : (isOk ? 'correct' : 'wrong');
  const head = revealedOnly ? `Answer: Option ${LETTERS[dispCorrect]}`
    : (isOk ? `Correct! (Option ${LETTERS[dispCorrect]})` : `Incorrect — Correct answer is Option ${LETTERS[dispCorrect]}`);
  document.getElementById('explainBox').innerHTML =
    `<div class="explain ${cls}"><strong>${head}</strong><div>${esc(explanation)}</div></div>`;
}

async function toggleFlag() {
  if (!deck.length) return;
  const c = deck[idx];
  const cur = progress[c.id] ? !!progress[c.id].flagged : false;
  const resp = await api('/api/flag', {card_id: c.id, flagged: !cur});
  progress[c.id] = resp.progress;
  const keepAns = answered;
  renderCard();
  if (keepAns) reveal();
}

function clearFilters() {
  document.getElementById('domainSelect').value = 'ALL';
  document.getElementById('modeSelect').value = 'all';
  document.getElementById('searchInput').value = '';
  rebuildDeck(true);
}

function openStats() {
  const body = document.getElementById('statsBody');
  body.innerHTML = domains.map(d => {
    const dc = allCards.filter(c => c.domain === d);
    let mast = 0, att = 0;
    dc.forEach(c => {
      const p = progress[c.id];
      if (p && p.attempts > 0) att++;
      if (p && p.last_correct === 1) mast++;
    });
    const pct = dc.length ? Math.round((mast / dc.length) * 100) : 0;
    return `<div class="dom-row">
      <div style="display:flex;justify-content:space-between;align-items:center;">
        <strong>${esc(d)}</strong>
        <button onclick="selectDomain('${esc(d)}')">Study</button>
      </div>
      <div class="bar" style="margin:6px 0;"><div style="width:${pct}%"></div></div>
      <div class="sub">${mast} / ${dc.length} mastered &middot; ${att} attempted</div>
    </div>`;
  }).join('');
  document.getElementById('statsDialog').showModal();
}

function selectDomain(d) {
  document.getElementById('domainSelect').value = d;
  document.getElementById('modeSelect').value = 'all';
  document.getElementById('statsDialog').close();
  rebuildDeck(true);
}

async function init() {
  const data = await api('/api/state');
  allCards = data.cards; domains = data.domains; modes = data.modes;
  progress = data.progress; streak = data.streak; bestStreak = data.best_streak;

  const domSel = document.getElementById('domainSelect');
  domSel.innerHTML = `<option value="ALL">All Domains (${allCards.length})</option>` +
    domains.map(d => `<option value="${esc(d)}">${esc(d)} (${allCards.filter(c=>c.domain===d).length})</option>`).join('');

  const modeSel = document.getElementById('modeSelect');
  modeSel.innerHTML = modes.map(([k, l]) => `<option value="${k}">${esc(l)}</option>`).join('');

  domSel.onchange = () => rebuildDeck(true);
  modeSel.onchange = () => rebuildDeck(true);
  document.getElementById('searchInput').oninput = () => rebuildDeck(true);
  document.getElementById('prevBtn').onclick = () => { if (idx > 0) { idx--; renderCard(); } };
  document.getElementById('nextBtn').onclick = () => {
    if (!deck.length) return;
    if (idx < deck.length - 1) { idx++; renderCard(); }
    else { idx = 0; renderCard(); }
  };
  document.getElementById('revealBtn').onclick = reveal;
  document.getElementById('statsBtn').onclick = openStats;
  document.getElementById('themeBtn').onclick = () => document.body.classList.toggle('light');
  document.getElementById('shuffleDeckBtn').onclick = e => {
    shuffleDeck = !shuffleDeck;
    e.target.classList.toggle('active', shuffleDeck);
    rebuildDeck(true);
  };
  document.getElementById('mixOptsBtn').onclick = e => {
    mixOpts = !mixOpts;
    e.target.classList.toggle('active', mixOpts);
    if (!answered) renderCard();
  };
  document.getElementById('resetBtn').onclick = async () => {
    if (!confirm('Reset all study progress and streaks?')) return;
    await api('/api/reset', {});
    progress = {}; streak = 0; bestStreak = 0;
    rebuildDeck(true);
  };
  document.addEventListener('keydown', e => {
    if (document.activeElement.tagName === 'INPUT') return;
    const k = e.key.toLowerCase();
    const map = {'1':0,'a':0,'2':1,'b':1,'3':2,'c':2,'4':3,'d':3};
    if (k in map && !answered) choose(map[k]);
    else if (e.key === 'ArrowRight' || k === 'n') document.getElementById('nextBtn').click();
    else if (e.key === 'ArrowLeft' || k === 'p') document.getElementById('prevBtn').click();
    else if (k === 'r') reveal();
    else if (e.key === ' ' || e.key === 'Enter') {
      e.preventDefault();
      if (!answered) reveal(); else document.getElementById('nextBtn').click();
    } else if (k === 'f') toggleFlag();
    else if (k === 's') document.getElementById('shuffleDeckBtn').click();
  });
  rebuildDeck(true);
}
init();
</script>
</body>
</html>
"""


def _serialize_progress(store: ProgressStore) -> dict[str, dict[str, Any]]:
    return {
        str(cid): {
            "attempts": p.attempts,
            "correct": p.correct,
            "last_correct": p.last_correct,
            "flagged": p.flagged,
        }
        for cid, p in store.get_all_progress().items()
    }


def create_web_server(
    cards_path: Path | None = None,
    db_path: Path | None = None,
    port: int = 0,
) -> tuple[ThreadingHTTPServer, ProgressStore]:
    """Create local HTTP server bound to 127.0.0.1 for the flashcard web UI."""
    cards = load_cards(cards_path)
    store = ProgressStore(db_path, check_same_thread=False)
    lock = threading.Lock()
    serialized_cards = [
        {
            "id": c.id,
            "domain": c.domain,
            "objective": c.objective,
            "question": c.question,
            "options": list(c.options),
            "correct_index": c.correct_index,
            "explanation": c.explanation,
        }
        for c in cards
    ]

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, _fmt: str, *_args: object) -> None:
            return

        def _send_json(self, payload: Any, status: int = HTTPStatus.OK) -> None:
            raw = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def _read_json(self) -> dict[str, Any]:
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length) if length > 0 else b"{}"
            return json.loads(raw.decode("utf-8"))

        def do_GET(self) -> None:  # noqa: N802
            if self.path in ("/", "/index.html"):
                raw = HTML_PAGE.encode("utf-8")
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
                return

            if self.path == "/api/state":
                with lock:
                    pmap = store.get_all_progress()
                    stats = summarize_stats(cards, pmap)
                    payload = {
                        "cards": serialized_cards,
                        "domains": list(DOMAINS),
                        "modes": [list(m) for m in STUDY_MODES],
                        "progress": _serialize_progress(store),
                        "streak": store.get_streak(),
                        "best_streak": store.get_best_streak(),
                        "stats": stats,
                    }
                self._send_json(payload)
                return

            self.send_error(HTTPStatus.NOT_FOUND)

        def do_POST(self) -> None:  # noqa: N802
            data = self._read_json()
            if self.path == "/api/answer":
                cid = int(data["card_id"])
                is_ok = bool(data["is_correct"])
                with lock:
                    prog = store.record_answer(cid, is_ok)
                    payload = {
                        "progress": {
                            "attempts": prog.attempts,
                            "correct": prog.correct,
                            "last_correct": prog.last_correct,
                            "flagged": prog.flagged,
                        },
                        "streak": store.get_streak(),
                        "best_streak": store.get_best_streak(),
                    }
                self._send_json(payload)
                return

            if self.path == "/api/flag":
                cid = int(data["card_id"])
                flagged = bool(data["flagged"])
                with lock:
                    prog = store.set_flagged(cid, flagged)
                    payload = {
                        "progress": {
                            "attempts": prog.attempts,
                            "correct": prog.correct,
                            "last_correct": prog.last_correct,
                            "flagged": prog.flagged,
                        }
                    }
                self._send_json(payload)
                return

            if self.path == "/api/reset":
                with lock:
                    store.reset_progress()
                self._send_json({"ok": True})
                return

            self.send_error(HTTPStatus.NOT_FOUND)

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    return server, store


def run_web_gui(
    cards_path: Path | None = None,
    db_path: Path | None = None,
    port: int = 0,
    open_browser: bool = True,
) -> int:
    """Start the local web UI server and open it in the user's browser."""
    server, store = create_web_server(cards_path=cards_path, db_path=db_path, port=port)
    url = f"http://127.0.0.1:{server.server_port}/"
    print(f"CCST Flashcards running at {url} (Press Ctrl+C to quit)")
    if open_browser:
        threading.Timer(0.25, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        store.close()
    return 0
