// One small page, no framework. h() builds elements and always treats text as text, so a document can never inject HTML.
const $ = (id) => document.getElementById(id);
function h(tag, props = {}, ...children) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (v === null || v === undefined || v === false) continue;
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "class") el.className = v;
    else el.setAttribute(k, v === true ? "" : v);
  }
  el.append(...children.flat(9).filter((c) => c !== null && c !== undefined && c !== false).map((c) => (c instanceof Node ? c : String(c))));
  return el;
}
const state = { token: null, user: null, company: "", tab: "Ask", timer: null, strategies: [], picked: ["auto"], cards: [] };
const store = { get: (k) => { try { return sessionStorage.getItem(k); } catch { return null; } }, set: (k, v) => { try { v === null ? sessionStorage.removeItem(k) : sessionStorage.setItem(k, v); } catch { /* private window */ } } };
const words = (s) => String(s).replaceAll("_", " ");
const money = (x) => "$" + Number(x).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const percent = (x) => (x === null || x === undefined ? "–" : Math.round(x * 100) + "%");

function toast(text) { $("toast").textContent = text; $("toast").classList.add("on"); clearTimeout(toast.t); toast.t = setTimeout(() => $("toast").classList.remove("on"), 3500); }

async function api(path, options = {}) {
  const res = await fetch(path, { ...options, headers: { Authorization: "Bearer " + state.token, ...(options.body ? { "Content-Type": "application/json" } : {}) } });
  if (res.status === 401) { signOut(); throw new Error("Please sign in again"); }
  if (!res.ok) { const e = await res.json().catch(() => ({})); throw new Error(typeof e.detail === "string" ? e.detail : "That did not work"); }
  return res;
}
const get = async (path) => (await api(path)).json();
const post = async (path, body = {}) => (await api(path, { method: "POST", body: JSON.stringify(body) })).json();
const attempt = (fn) => async (...args) => { try { return await fn(...args); } catch (e) { toast(e.message); } };

// ---------- sign in ----------
async function start() {
  const info = await (await fetch("/api/start")).json();
  $("in-company").replaceChildren(...Object.entries(info.companies).map(([id, name]) => h("option", { value: id }, name)));
  $("code-row").hidden = !info.needs_code; state.pages = info.pages; state.tab = info.pages[0];
  const saved = store.get("session");
  if (saved) { Object.assign(state, JSON.parse(saved)); enter(); } else $("signin").hidden = false;
}
$("signin").querySelector("form").addEventListener("submit", async (e) => {
  e.preventDefault(); $("in-error").textContent = "";
  const res = await fetch("/api/sign-in", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ tenant: $("in-company").value, role: $("in-role").value, code: $("in-code").value }) });
  const out = await res.json();
  if (!res.ok) { $("in-error").textContent = out.detail || "That did not work"; return; }
  Object.assign(state, { token: out.token, user: out.user, company: out.company, cards: [] });
  store.set("session", JSON.stringify({ token: out.token, user: out.user, company: out.company }));
  enter();
});
function signOut() { store.set("session", null); clearInterval(state.timer); state.token = null; $("shell").hidden = true; $("drawer").hidden = true; $("signin").hidden = false; }
$("signout").addEventListener("click", signOut);
async function enter() {
  $("signin").hidden = true; $("shell").hidden = false; $("who").textContent = `${state.company} · ${state.user.role}`;
  if (state.pages.includes("Ask")) try { state.strategies = await get("/api/strategies"); } catch { return; }
  show(state.tab);
}

// ---------- tabs ----------
const TABS = { Ask: askView, Library: libraryView, Review: reviewView, Quality: qualityView, Operations: opsView };
function drawTabs(waiting = null) {
  $("tabs").replaceChildren(...state.pages.map((name) => h("button", { "aria-current": name === state.tab ? "page" : null, onclick: () => show(name) }, name, name === "Review" && waiting ? h("span", { class: "count" }, waiting) : null)));
}
async function show(name) {
  state.tab = name; clearInterval(state.timer); closeDrawer(); drawTabs();
  if (state.pages.includes("Review")) get("/api/reviews").then((r) => drawTabs(r.documents.length + r.actions.filter((a) => a.status === "pending").length)).catch(() => {});
  await attempt(TABS[name])($("view"));
}

// ---------- ask ----------
const IDEAS = { halvern: ["What is the current notice period to end the Calder Freight contract?", "What does error E-417 mean?", "What is the hotel limit per night in London?", "Is invoice INV-2098 billed at the correct price per mile?", "Dispute invoice INV-2098 if it is overcharged", "What does Calder Freight charge Osterly Foods per mile?"],
  osterly: ["What does Calder Freight charge per mile?", "How much notice do we give to end the Calder Freight contract?", "What is the hotel limit per night in London?"],
  "halvern-full": ["How much notice do we give to end the Corrowmere Metals agreement?", "Which invoices charge more than the contract price?", "Which supplier has billed us the most so far?", "What is the liability cap with Ivorden Software?"],
  real: ["Which law governs the agreement between MediWound and Challenge Bioproducts?", "How can eGain and Eliance end their agreement?", "What does T-Mobile Netherlands pay Elephant Talk for?"] };
const ABOUT = { auto: "The router picks: one search, or the agent", naive: "Cut, embed, take the nearest five", hybrid: "Meaning and exact words, fused", rerank: "Hybrid, then a second model reorders", multi_query: "Ask in several ways, then fuse", hyde: "Search with a pretend answer", advanced: "Filters, re-ranking and links to amendments", corrective: "Checks its own search and tries again", long_context: "No search: read the whole library" };
function askView(view) {
  const input = h("input", { placeholder: "Ask about a contract, an invoice, a policy or a manual", "aria-label": "Question", maxlength: 1000 });
  const list = h("div", { class: "stack" }, state.cards);
  const run = attempt(async () => { const q = input.value.trim(); if (q) { input.value = ""; await ask(q, list); } });
  const chips = h("div", { class: "chips", role: "group", "aria-label": "Search strategy" });
  const about = h("span", { class: "muted small" });
  const draw = () => {
    chips.replaceChildren(...state.strategies.map((s) => h("button", { class: "chip", title: ABOUT[s] || "", "aria-pressed": String(state.picked.includes(s)), onclick: (e) => {
      if (e.shiftKey || e.metaKey) { state.picked = state.picked.includes(s) ? state.picked.filter((x) => x !== s) : [...state.picked, s]; if (!state.picked.length) state.picked = [s]; } else state.picked = [s];
      draw(); } }, words(s))));
    about.textContent = state.picked.length > 1 ? `Comparing ${state.picked.length} strategies side by side` : `${ABOUT[state.picked[0]]}. Shift-click a second one to compare.`;
  };
  draw();
  view.replaceChildren(h("div", { class: "stack" },
    h("form", { class: "askbox", onsubmit: (e) => { e.preventDefault(); run(); } }, input, h("button", { class: "primary" }, "Ask")),
    h("div", { class: "row" }, chips, about),
    h("div", { class: "chips" }, IDEAS[state.user.tenant_id].map((q) => h("button", { class: "chip", onclick: () => { input.value = q; input.focus(); } }, q))), list));
  input.focus();
}
async function ask(question, list) {
  const cols = h("div", { class: "cols" });
  const block = h("section", { class: "stack" }, h("h2", {}, question), cols);
  list.prepend(block); state.cards.unshift(block);
  for (const strategy of state.picked) { const card = h("article", { class: "card answer" }); cols.append(card); await answerInto(card, question, strategy); }
}
async function answerInto(card, question, strategy) {
  const text = h("div", { class: "text" }), steps = h("ol", { class: "steps" }), foot = h("div");
  card.replaceChildren(h("div", { class: "muted small" }, words(strategy)), text, steps, foot);
  const res = await api("/api/ask", { method: "POST", body: JSON.stringify({ question, strategy }) });
  const reader = res.body.pipeThrough(new TextDecoderStream()).getReader();
  for (let buffer = "", done, value; ;) {
    ({ done, value } = await reader.read()); if (done) break;
    buffer += value; const parts = buffer.split("\n\n"); buffer = parts.pop();
    for (const part of parts) {
      const [first, second] = part.split("\n"); const kind = first.slice(7), data = JSON.parse(second.slice(6));
      if (kind === "token") text.textContent += data;
      else if (kind === "step") steps.append(stepLine(data));
      else if (kind === "error") foot.replaceChildren(h("div", { class: "warn bad" }, data));
      else finish(card, text, foot, data);
    }
  }
}
function stepLine(s) {
  if (s.kind === "route") return h("li", {}, "Router chose ", h("b", {}, s.choice));
  if (s.kind === "tool") return h("li", {}, h("b", {}, words(s.name)), " ", h("span", { class: "mono" }, Object.values(s.args).join(", ").slice(0, 110)));
  if (s.kind === "search") return h("li", {}, "Searched with ", h("b", {}, words(s.strategy)), `, ${s.found.length} pieces found`);
  return h("li", {}, s.message || s.kind);
}
function finish(card, text, foot, a) {
  const open = (n) => { const c = a.citations.find((x) => x.number === n); if (c) openSource(c); };
  text.replaceChildren(...a.text.split(/(\[\d+\])/).map((part) => { const m = part.match(/^\[(\d+)\]$/); return m ? h("button", { class: "cite", onclick: () => open(+m[1]), "aria-label": "Source " + m[1] }, m[1]) : part; }));
  foot.replaceChildren(...[
    a.citations.length ? h("ul", { class: "sources" }, a.citations.map((c) => h("li", {}, h("button", { onclick: () => openSource(c) }, h("b", {}, `${c.number}. `), `${c.document}, page ${c.page}`, c.section ? h("span", { class: "muted" }, " · " + c.section) : null)))) : null,
    a.warnings.map((w) => h("div", { class: "warn" }, w)),
    a.approval ? approvalBox(a.approval) : null,
    h("div", { class: "facts" }, h("span", {}, a.cached ? "From cache" : a.route === "analysis" ? "Agent" : "Search and answer"), h("span", { class: "mono" }, a.latency_ms + " ms"), h("span", { class: "mono" }, "$" + a.cost_usd.toFixed(5)), a.trace_id ? h("button", { class: "quiet small", onclick: attempt(() => openTrace(a.trace_id)) }, "Show the trace") : null),
  ].flat().filter(Boolean));
}
function approvalBox(a, done = () => {}) {
  const box = h("div", { class: "approval" });
  const decide = (what) => attempt(async () => { const out = await post(`/api/approvals/${a.id}/${what}`); box.replaceChildren(h("b", {}, `${words(a.kind)} for ${a.invoice_number}: ${out.status}`)); done(); });
  box.append(h("b", {}, `Waiting for a person: ${words(a.kind)} ${a.invoice_number}`), h("p", {}, a.reason),
    state.user.role === "reviewer" ? h("div", { class: "row" }, h("button", { class: "primary", onclick: decide("approve") }, "Approve"), h("button", { onclick: decide("reject") }, "Reject")) : h("p", { class: "muted small" }, "A reviewer has to decide."));
  return box;
}

// ---------- drawer ----------
function drawer(title, ...body) { $("drawer").hidden = false; $("drawer").replaceChildren(h("div", { class: "head" }, h("h2", { style: "margin:0" }, title), h("span", { class: "grow" }), h("button", { onclick: closeDrawer }, "Close")), h("div", { class: "body" }, ...body)); }
function closeDrawer() { $("drawer").hidden = true; $("drawer").replaceChildren(); }
addEventListener("keydown", (e) => { if (e.key === "Escape") closeDrawer(); });
async function pdf(id, page = 1, pages = 0) {
  const img = h("img", { class: "page", alt: "Page " + page }), label = h("span", { class: "muted small" });
  const load = attempt(async (n) => { img.src = URL.createObjectURL(await (await api(`/api/documents/${id}/pages/${n}`)).blob()); page = n; label.textContent = pages ? `Page ${n} of ${pages}` : `Page ${n}`; });
  await load(page);
  return h("div", {}, pages > 1 ? h("div", { class: "row", style: "margin-bottom:.5rem" }, h("button", { onclick: () => page > 1 && load(page - 1) }, "Previous"), label, h("button", { onclick: () => page < pages && load(page + 1) }, "Next")) : null, img);
}
const openSource = attempt(async (c) => { drawer(`${c.document}, page ${c.page}`, c.quote ? h("blockquote", {}, c.quote) : null, await pdf(c.document_id, c.page)); });
async function openTrace(id) {
  const t = await get(`/api/traces/${id}`);
  drawer("Trace", h("p", {}, t.question), h("div", { class: "facts" }, h("span", { class: "mono" }, `${t.ms} ms`), h("span", { class: "mono" }, `${t.input_tokens} tokens in, ${t.output_tokens} out`), h("span", { class: "mono" }, "$" + t.cost_usd.toFixed(5))), waterfall(t));
}
function waterfall(t) {
  const total = Math.max(t.ms, 1);
  return h("div", { class: "waterfall" }, t.spans.map((s) => h("div", { class: "r", title: JSON.stringify(s.attributes) }, h("span", { style: `padding-left:${s.depth * 14}px` }, s.name), h("span", { class: "track" }, h("span", { class: "bar " + s.name.split(":")[0], style: `left:${Math.min(99, (100 * s.start_ms) / total)}%;width:${Math.min(100 - (100 * s.start_ms) / total, (100 * s.ms) / total)}%` })), h("span", { class: "ms mono" }, s.ms + " ms"))));
}

// ---------- library ----------
const BUSY = ["uploading", "queued", "parsing", "understanding", "indexing"];
const badge = (s) => h("span", { class: `status ${BUSY.includes(s) ? "busy" : s}` }, words(s));
async function libraryView(view) {
  const picker = h("input", { type: "file", accept: "application/pdf", multiple: true, hidden: true, onchange: () => upload([...picker.files]) });
  const drop = h("div", { class: "drop", ondragover: (e) => { e.preventDefault(); drop.classList.add("over"); }, ondragleave: () => drop.classList.remove("over"), ondrop: (e) => { e.preventDefault(); drop.classList.remove("over"); upload([...e.dataTransfer.files]); } }, h("p", {}, "Drop PDF files here, or "), h("button", { class: "primary", onclick: () => picker.click() }, "Choose files"), picker);
  const body = h("tbody");
  const refresh = attempt(async () => {
    const docs = await get("/api/documents");
    body.replaceChildren(...docs.map((d) => h("tr", { class: "click", tabindex: 0, onclick: () => openDocument(d.id), onkeydown: (e) => e.key === "Enter" && openDocument(d.id) }, h("td", {}, h("b", {}, d.name), d.error ? h("div", { class: "error small" }, d.error) : null, d.current ? null : h("div", { class: "muted small" }, "Replaced by a newer version")), h("td", {}, words(d.doc_type)), h("td", {}, d.supplier || "–"), h("td", { class: "num" }, d.pages || "–"), h("td", {}, badge(d.status)))));
    if (!docs.length) body.append(h("tr", {}, h("td", { colspan: 5, class: "muted" }, "No documents yet. Drop a PDF above.")));
  });
  view.replaceChildren(h("div", { class: "stack" }, drop, h("div", { class: "card scroll" }, h("table", {}, h("thead", {}, h("tr", {}, ["Document", "Type", "Supplier"].map((t) => h("th", {}, t)), h("th", { class: "num" }, "Pages"), h("th", {}, "Status"))), body))));
  await refresh(); state.timer = setInterval(refresh, 1500); state.refresh = refresh;
}
const upload = attempt(async (files) => {
  for (const file of files) {
    const bytes = await file.arrayBuffer();
    const hash = [...new Uint8Array(await crypto.subtle.digest("SHA-256", bytes))].map((b) => b.toString(16).padStart(2, "0")).join("");
    const up = await post("/api/documents", { name: file.name, sha256: hash, size: file.size });
    if (up.duplicate) { toast(`${file.name} is already in the library`); continue; }
    const sent = await fetch(up.upload.url, { method: "PUT", body: bytes, headers: up.upload.headers });     // straight to storage, not through the API
    toast(sent.ok ? `${file.name} uploaded` : `${file.name} could not be uploaded`);
  }
  state.refresh?.();
});
const openDocument = attempt(async (id) => {
  const d = await get(`/api/documents/${id}`), x = d.extraction;
  const reviewer = state.user.role === "reviewer";
  drawer(d.name, h("div", { class: "row" }, badge(d.status), h("span", { class: "muted" }, words(d.doc_type)), h("span", { class: "grow" }),
    reviewer ? h("button", { onclick: attempt(async () => { await post(`/api/documents/${id}/reprocess`); toast("Queued again"); closeDrawer(); }) }, "Process again") : null,
    reviewer ? h("button", { class: "danger", onclick: attempt(async () => { if (confirm(`Delete ${d.name} and everything learned from it?`)) { await api(`/api/documents/${id}`, { method: "DELETE" }); closeDrawer(); } }) }, "Delete") : null),
    x?.issues.map((i) => h("div", { class: "warn" }, i.message)), d.links.length ? h("section", {}, h("h3", {}, "Linked documents"), d.links.map((l) => h("div", {}, l.direction === "out" ? `${words(l.kind)} → ` : `${words(l.kind)} ← `, h("button", { class: "quiet", onclick: () => openDocument(l.id) }, l.name)))) : null,
    x && Object.keys(x.data).length ? h("section", {}, h("h3", {}, "What we understood"), fieldGrid(x.data, x.confidence)) : null,
    h("details", {}, h("summary", {}, `${d.chunks.length} searchable pieces`), d.chunks.map((c) => h("div", { style: "margin-top:.8rem" }, h("div", { class: "muted small" }, `Page ${c.page} · ${c.section || "no section"}`), h("div", { class: "small", style: "color:var(--violet)" }, c.context), h("blockquote", {}, c.text)))), await pdf(id, 1, d.pages));
});
function fieldGrid(data, confidence, edits = null) {
  return h("div", { class: "fields" }, Object.entries(data).flatMap(([k, v]) => {
    if (Array.isArray(v)) return v.length ? [h("span", { class: "muted" }, words(k)), h("div", { class: "mono" }, v.map((row) => h("div", {}, Object.values(row).join(" · ")))), h("span")] : [];
    const sure = confidence[k], low = sure !== undefined && sure < 0.8;
    const cell = edits ? h("input", { value: v ?? "", class: low ? "low" : null, "aria-label": words(k), oninput: (e) => { edits[k] = typeof v === "number" ? Number(e.target.value.replaceAll(",", "")) : e.target.value; } }) : h("span", {}, v === null ? "–" : typeof v === "number" && /total|usd|surcharge/.test(k) ? money(v) : v);
    return [h("span", { class: "muted" }, words(k)), cell, h("span", { class: "small muted" }, sure === undefined ? "" : percent(sure))];
  }));
}

// ---------- review ----------
async function reviewView(view) {
  const { documents, actions } = await get("/api/reviews");
  const again = () => show("Review");
  const cards = await Promise.all(documents.map(async (d) => {
    const edits = {};
    return h("article", { class: "card" }, h("h2", {}, d.name), d.issues.map((i) => h("div", { class: "warn", style: "margin-bottom:.6rem" }, i.message)),
      h("div", { class: "review" }, h("div", { class: "stack" }, fieldGrid(d.data, d.confidence, edits), state.user.role === "reviewer" ? h("div", {}, h("button", { class: "primary", onclick: attempt(async () => { await post(`/api/reviews/${d.id}`, { changes: edits }); toast("Saved. The document is ready."); again(); }) }, "Save and mark as ready")) : h("p", { class: "muted" }, "A reviewer has to finish this.")), await pdf(d.id)));
  }));
  const pending = actions.filter((a) => a.status === "pending"), decided = actions.filter((a) => a.status !== "pending");
  view.replaceChildren(h("div", { class: "stack" }, h("h2", {}, "Documents to check"), cards.length ? cards : h("p", { class: "muted" }, "Nothing to check. Documents land here when a rule fails or a value cannot be found on the page."),
    h("h2", {}, "Actions the agent asked for"), pending.length ? pending.map((a) => approvalBox({ id: a.id, kind: a.kind, ...a.payload }, () => setTimeout(again, 900))) : h("p", { class: "muted" }, "No actions are waiting."),
    decided.length ? h("details", {}, h("summary", {}, `${decided.length} already decided`), decided.map((a) => h("p", {}, `${words(a.kind)} ${a.payload.invoice_number}: ${a.status} by ${a.decided_by}`))) : null));
}

// ---------- quality ----------
async function qualityView(view) {
  const reports = await get("/api/evals");
  if (!reports.length) return view.replaceChildren(h("p", { class: "muted" }, "No scores yet. Run: uv run docintel eval"));
  const body = h("div", { class: "stack" });
  const draw = (r) => {
    const kinds = Object.keys(r.strategies[0].by_kind);
    body.replaceChildren(
      h("div", { class: "card scroll" }, h("h2", {}, "Scoreboard"), h("p", { class: "muted" }, `${r.strategies[0].questions} questions · model ${r.model} · ${r.fields.right} of ${r.fields.total} extracted fields right`),
        h("table", {}, h("thead", {}, h("tr", {}, h("th", {}, "Strategy"), ["Correct answers", "Right page found", "First right page (MRR)", "Says no when it should", "Typical time", "Cost per 1,000"].map((t) => h("th", { class: "num" }, t)))),
          h("tbody", {}, r.strategies.map((s) => h("tr", {}, h("td", {}, h("b", {}, words(s.strategy)), h("div", { class: "muted small" }, ABOUT[s.strategy])), h("td", { class: "num" }, percent(s.correct)), h("td", { class: "num" }, percent(s.recall)), h("td", { class: "num" }, s.mrr?.toFixed(2) ?? "–"), h("td", { class: "num" }, percent(s.abstained_right)), h("td", { class: "num" }, s.p50_ms.toLocaleString() + " ms"), h("td", { class: "num" }, "$" + s.cost_per_1000.toFixed(2))))))),
      h("div", { class: "card scroll" }, h("h2", {}, "Where each strategy fails"), h("table", { class: "heat" }, h("thead", {}, h("tr", {}, h("th", {}, "Kind of question"), r.strategies.map((s) => h("th", { style: "text-align:center" }, words(s.strategy))))),
        h("tbody", {}, kinds.map((k) => h("tr", {}, h("td", {}, k), r.strategies.map((s) => h("td", { class: "c", style: `background:color-mix(in srgb, var(--blue) ${Math.round(s.by_kind[k] * 38)}%, transparent)` }, percent(s.by_kind[k])))))))));
  };
  const pick = h("select", { "aria-label": "Saved run", onchange: () => draw(reports[pick.value]) }, reports.map((r, i) => h("option", { value: i }, `${r.model} · ${r.at.slice(0, 16).replace("T", " ")}`)));
  view.replaceChildren(h("div", { class: "stack" }, h("div", { class: "row" }, h("span", { class: "muted" }, "Saved run"), pick), body)); draw(reports[0]);
}

// ---------- operations ----------
async function opsView(view) {
  const [o, traces] = await Promise.all([get("/api/ops"), get("/api/traces")]);
  const stat = (label, value, extra = null) => h("div", { class: "card" }, h("div", { class: "muted small" }, label), h("div", { class: "big" }, value), extra);
  view.replaceChildren(h("div", { class: "stack" }, h("div", { class: "cols", style: "grid-template-columns:repeat(auto-fit,minmax(220px,1fr))" },
    stat("AI spend today", "$" + o.budget.spent.toFixed(4), h("div", {}, h("div", { class: "meter" }, h("i", { style: `width:${Math.min(100, (100 * o.budget.spent) / o.budget.limit)}%` })), h("p", { class: "muted small" }, `Hard stop at ${money(o.budget.limit)} a day`))),
    stat("Questions, last 24 hours", o.last_24_hours.questions), stat("Typical answer (p50)", Math.round(o.last_24_hours.p50) + " ms"), stat("Slow answer (p95)", Math.round(o.last_24_hours.p95) + " ms")),
    h("div", { class: "card" }, h("h2", {}, "What is running"), h("div", { class: "fields", style: "grid-template-columns:160px 1fr" }, Object.entries(o.setup).flatMap(([k, v]) => [h("span", { class: "muted" }, words(k)), h("span", { class: "mono" }, v)]))),
    h("div", { class: "card scroll" }, h("h2", {}, "Recent questions"), h("table", {}, h("thead", {}, h("tr", {}, h("th", {}, "Question"), h("th", { class: "num" }, "Time"), h("th", { class: "num" }, "Cost"))), h("tbody", {}, traces.map((t) => h("tr", { class: "click", tabindex: 0, onclick: attempt(() => openTrace(t.id)), onkeydown: (e) => e.key === "Enter" && openTrace(t.id) }, h("td", {}, t.question), h("td", { class: "num" }, t.ms + " ms"), h("td", { class: "num" }, "$" + t.cost_usd.toFixed(5)))))))));
}
start();
