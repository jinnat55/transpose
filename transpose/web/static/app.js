const $ = (s) => document.querySelector(s);
const GL = { K: "♚", Q: "♛", R: "♜", B: "♝", N: "♞", P: "♟" };
let META = null, LAST = null, SEL = null;
const pct = (x, d = 1) => (100 * x).toFixed(d) + "%";
const esc = (s) => String(s).replace(/[&<>]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" }[c]));

function seq(sans) { return sans.map((s, i) => (i % 2 === 0 ? `${i / 2 + 1}. ` : "") + s).join(" "); }

function board(epd, hi) {
  const rows = epd.split(" ")[0].split("/");
  let html = "";
  rows.forEach((r, ri) => {
    let f = 0;
    for (const ch of r) {
      if (/\d/.test(ch)) { for (let k = 0; k < +ch; k++) { html += sq(ri, f++, ""); } }
      else { html += sq(ri, f++, ch); }
    }
  });
  $("#board").innerHTML = html;
}
function sq(r, f, ch) {
  const dark = (r + f) % 2 === 1;
  const piece = ch ? `<div class="pc ${ch === ch.toUpperCase() ? "w" : "b"}">${GL[ch.toUpperCase()]}</div>` : "";
  return `<div class="sq ${dark ? "d" : "l"}">${piece}</div>`;
}

async function init() {
  META = await (await fetch("/api/meta")).json();
  $("#chips").innerHTML = `<span class="chip"><b>${META.counts.positions.toLocaleString()}</b> positions</span><span class="chip"><b>${META.counts.edges.toLocaleString()}</b> move edges</span><span class="chip"><b>${META.counts.openings}</b> named openings</span><span class="chip">one <b>.rl</b> file · Relate</span>`;
  $("#preset").innerHTML = META.presets.map((p, i) => `<option value="${i}">${esc(p.title.replace(/ \((white|black)\)$/i, ""))} · ${p.color}</option>`).join("");
  $("#opp").innerHTML += META.players.map((p) => `<option>${esc(p.name)}</option>`).join("");
  const qg = META.presets.findIndex((p) => p.id.startsWith("queen")); if (qg >= 0) $("#preset").value = qg;
  $("#preset").onchange = loadPreset; loadPreset();
  $("#depth").oninput = () => ($("#depthv").textContent = $("#depth").value);
  let ft; $("#find").oninput = () => { clearTimeout(ft); ft = setTimeout(async () => {
    const q = $("#find").value.trim(); if (q.length < 3) { $("#found").innerHTML = ""; return; }
    const r = await (await fetch("/api/openings?q=" + encodeURIComponent(q))).json();
    $("#found").innerHTML = r.map((o, i) => `<div class="fo" data-i="${i}"><b>${esc(o.eco)}</b> ${esc(o.name)}<span>${o.games.toLocaleString()} games</span></div>`).join("");
    document.querySelectorAll(".fo").forEach((el) => (el.onclick = () => { $("#text").value = ($("#text").value.trim() + "\n" + r[+el.dataset.i].pgn).trim(); $("#found").innerHTML = ""; $("#find").value = ""; }));
  }, 250); };
  $("#run").onclick = run; $("#wbtn").onclick = whatif;
  run();
}
function loadPreset() {
  const p = META.presets[+$("#preset").value];
  $("#color").value = p.color; $("#text").value = p.text;
}
async function run() {
  $("#err").textContent = ""; $("#run").textContent = "Auditing…";
  const r = await fetch("/api/audit", { method: "POST", body: JSON.stringify({ text: $("#text").value, color: $("#color").value, depth: +$("#depth").value, opponent: $("#opp").value }) });
  const j = await r.json(); $("#run").textContent = "Find the holes";
  if (!j.ok) { $("#err").textContent = j.error; return; }
  LAST = j.result; render(LAST);
}
function render(r) {
  const g = r.graph, t = r.tree;
  const book = (x) => x.cover_by_ply.reduce((a, b) => a + b, 0);
  $("#cards").innerHTML = [
    ["Reach a hole (graph reading)", pct(g.exit), `${r.graph_hole_count} holes`, "#7cf5d0"],
    ["Reach a hole (move-order reading)", pct(t.exit), `${r.tree_hole_count} holes`, "#ffb86b"],
    ["False alarms removed", pct(r.false_alarm_mass, 2), `${r.rescued.length} positions reached by a different move order`, "#6c8cff"],
    ["Expected book length", book(g).toFixed(1) + "<em>plies</em>", `vs ${book(t).toFixed(1)} if you ignore transpositions`, "#ff6b8b"],
  ].map(([a, b, c, col]) => `<div class="kpi" style="--c:${col}"><small>${a}</small><b>${b}</b><span>${c}</span></div>`).join("") + "";
  chart(g.cover_by_ply, t.cover_by_ply);
  $("#holes").innerHTML = r.holes.map((h, i) => `<div class="hole" data-i="${i}"><div class="m">${pct(h.mass)}</div><div><div class="n">${esc(h.name || "Unnamed position")}</div><div class="s">ply ${h.ply} · ${h.n_games.toLocaleString()} games · ${h.n_orders} move order${h.n_orders > 1 ? "s" : ""}</div></div><div class="ord">${h.suggestions[0] ? "try " + esc(h.suggestions[0].san) : ""}</div></div>`).join("");
  $("#rescued").innerHTML = r.rescued.slice(0, 6).map((x, i) => `<div class="hole" data-i="r${i}"><div class="m" style="color:var(--a)">${pct(x.mass, 1)}</div><div><div class="n">${esc(x.name || "Unnamed position")}</div><div class="s">players: ${esc(seq(x.reached_by))}<br>your file: ${esc(seq(x.in_your_file_as))}</div></div><div class="ord">covered</div></div>`).join("") || '<div class="mut">No transposition-only coverage in this repertoire.</div>';
  document.querySelectorAll("#holes .hole").forEach((el) => (el.onclick = () => pick(+el.dataset.i)));
  document.querySelectorAll("#rescued .hole").forEach((el) => (el.onclick = () => pickRescued(+el.dataset.i.slice(1))));
  if (r.holes.length) pick(0);
}
function chart(g, t) {
  const W = 640, H = 170, P = 30, n = Math.max(g.length, t.length);
  const x = (i) => P + (i * (W - P - 8)) / (n - 1), y = (v) => H - 20 - v * (H - 34);
  const path = (a) => a.map((v, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join(" ");
  let grid = ""; for (const v of [0, .25, .5, .75, 1]) grid += `<line x1="${P}" x2="${W}" y1="${y(v)}" y2="${y(v)}" stroke="#1d2a44"/><text x="2" y="${y(v) + 4}" fill="#8b9ab8" font-size="10">${v * 100}%</text>`;
  let xs = ""; for (let i = 0; i < n; i += 2) xs += `<text x="${x(i)}" y="${H - 4}" fill="#8b9ab8" font-size="10" text-anchor="middle">${i}</text>`;
  $("#chart").innerHTML = `<svg viewBox="0 0 ${W} ${H}" width="100%">${grid}${xs}<path d="${path(t)}" fill="none" stroke="#ffb86b" stroke-width="2" stroke-dasharray="5 4"/><path d="${path(g)}" fill="none" stroke="#7cf5d0" stroke-width="2.6"/><text x="${W - 150}" y="14" fill="#7cf5d0" font-size="11">● graph (position)</text><text x="${W - 150}" y="28" fill="#ffb86b" font-size="11">- - move order</text></svg>`;
}
function pick(i) {
  document.querySelectorAll(".hole").forEach((e) => e.classList.toggle("sel", e.dataset.i === String(i)));
  const h = LAST.holes[i];
  show(h, `<b>${pct(h.mass)}</b> of your games reach this with <b>nothing prepared</b>. ` + (h.suggestions.length ? "Most-played replies: " + h.suggestions.map((s) => `<span class="sug">${esc(s.san)}<i>${s.n.toLocaleString()}</i></span>`).join("") : ""));
}
function pickRescued(i) {
  document.querySelectorAll(".hole").forEach((e) => e.classList.toggle("sel", e.dataset.i === "r" + i));
  const h = LAST.rescued[i];
  show(h, `Players reach this by <b>${esc(seq(h.reached_by))}</b>. Your file has <b>${esc(seq(h.in_your_file_as))}</b>. Same position, so it is <b class="good">covered</b> — <b>${pct(h.mass, 2)}</b> of your games.`);
}
async function show(h, meta) {
  SEL = h; board(h.epd);
  $("#ptitle").textContent = h.name || "Position";
  $("#pmeta").innerHTML = meta;
  const o = await (await fetch("/api/orders", { method: "POST", body: JSON.stringify({ color: $("#color").value, text: $("#text").value, epd: h.epd }) })).json();
  if (SEL !== h) return; // a newer click won the race
  const top = o.orders.filter((m) => m.yours !== false).slice(0, 5), W = 380, H = 96, ex = 330, ey = H / 2;
  let svg = `<svg class="merge" viewBox="0 0 ${W} ${H}">`;
  top.forEach((_, k) => { const sy = top.length === 1 ? ey : 12 + k * ((H - 24) / (top.length - 1)); svg += `<path d="M10,${sy} C150,${sy} 200,${ey} ${ex},${ey}" stroke="#6c8cff" stroke-width="2" fill="none" opacity=".85" style="animation-delay:${k * 0.12}s"/>`; svg += `<circle cx="10" cy="${sy}" r="3.5" fill="#6c8cff"/>`; });
  svg += `<circle class="end" cx="${ex}" cy="${ey}" r="9" fill="#7cf5d0"/></svg>`;
  $("#orders").innerHTML = (top.length > 1 ? svg : "") + (o.orders.length ? '<div class="mut" style="margin-bottom:4px">' + ($("#opp").value ? 'how all players reach it (shares are for everyone, not this opponent)' : 'share of your games arriving by each move order (assuming you play your repertoire)') + '</div>' + o.orders.slice(0, 6).map((m) => `<div class="order${m.yours === false ? " off" : ""}"><span>${esc(seq(m.moves))}</span><span>${m.yours === false ? "not your move" : ($("#opp").value ? "all players " : "") + pct(m.prob_you ?? m.prob, 1)}</span></div>`).join("") : '<div class="mut">Start position.</div>')
    + (o.similar.filter((s) => s.name).length ? `<div class="mut" style="margin-top:8px">Similar pawn structure (vector search): ${o.similar.filter((s) => s.name).map((s) => esc(s.name)).slice(0, 3).join(" · ")}</div>` : "");
  $("#cypher").textContent = o.cypher;
}
async function whatif() {
  $("#wres").innerHTML = '<span class="mut">running transaction…</span>';
  const r = await fetch("/api/whatif", { method: "POST", body: JSON.stringify({ text: $("#text").value, color: $("#color").value, line: $("#wline").value, depth: +$("#depth").value, opponent: $("#opp").value }) });
  const j = await r.json(); if (!j.ok) { $("#wres").innerHTML = `<span class="err">${esc(j.error)}</span>`; return; }
  const w = j.result;
  const k = Math.min(8, w.before.cover.length - 1);
  $("#wres").innerHTML = `Games still inside your preparation at ply ${k}: <b>${pct(w.before.cover[k])}</b> → <b class="good">${pct(w.after.cover[k])}</b><br>Expected book length <b>${w.before.book_plies.toFixed(1)}</b> → <b class="good">${w.after.book_plies.toFixed(1)}</b> plies (<span class="good">+${w.book_plies_gain.toFixed(1)}</span>) · <span class="mut">transaction rolled back, repertoire unchanged</span>`;
}
init();
