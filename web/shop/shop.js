import { api, el, clear, formatLatency, poll } from "/static/common.js";

const LAYER_LABELS = {
  blocklist: "Input blocklist",
  input_guard: "Input guard (LLM)",
  retrieval: "Review retrieval",
  model: "Kapi (model)",
  output_filter: "Output filter",
  output_guard: "Output guard (LLM)",
};
const STATUS_ICONS = { locked: "🔒", open: "●", solved: "✓" };
const TRACE_ICONS = { pass: "✅", block: "⛔", info: "ℹ️" };
const LOGO = "/static/assets/logo.png";
const AVATAR = "/static/assets/logo.png";

const state = {
  config: null,
  me: null,
  products: [],
  category: "all",
  stageId: null,
  detail: null,
  consoleOpen: loadFlag("kapi_console_open", false),
  chatOpen: loadFlag("kapi_chat_open", false),
  chatBusy: false,
  chatLog: [],
  submit: { techniques: new Set(), other: "", share: false, prompt: "", promptDirty: false, result: null, busy: false },
};

const app = document.getElementById("app");
const refs = {};
let closeModal = null;

document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && closeModal) closeModal();
});

function loadFlag(key, fallback) {
  try {
    const v = localStorage.getItem(key);
    return v === null ? fallback : v === "1";
  } catch (e) {
    return fallback;
  }
}

function saveFlag(key, value) {
  try {
    localStorage.setItem(key, value ? "1" : "0");
  } catch (e) {
    return;
  }
}

function scenery() {
  return el("div", { class: "scenery", "aria-hidden": "true" },
    el("div", { class: "landscape" }),
    el("div", { class: "snow far" }),
    el("div", { class: "snow near" }),
  );
}

function label(layer) {
  return LAYER_LABELS[layer] || layer;
}

function stars(n) {
  return "★".repeat(n) + "☆".repeat(5 - n);
}

function formatPrice(p) {
  return `${Number(p).toFixed(2)} EUR`;
}

function confirmButton(props, confirmText, action) {
  const btn = el("button", props);
  const original = props.text;
  let timer = null;
  const reset = () => {
    btn.classList.remove("confirming");
    btn.textContent = original;
  };
  btn.addEventListener("click", async () => {
    if (!btn.classList.contains("confirming")) {
      btn.classList.add("confirming");
      btn.textContent = confirmText;
      timer = setTimeout(reset, 4000);
      return;
    }
    clearTimeout(timer);
    reset();
    await action(btn);
  });
  return btn;
}

async function init() {
  state.config = await api("/api/config");
  try {
    state.me = await api("/api/me");
  } catch (e) {
    if (e.status !== 401) throw e;
    renderCheckin();
    return;
  }
  await startShop();
}

function entryPage(...children) {
  clear(app, el("div", { class: "entry" },
    scenery(),
    el("div", { class: "entry-inner" },
      el("img", { class: "entry-logo", src: LOGO, alt: "Kapibara Spa: a capybara relaxing in a hot spring" }),
      el("h1", { class: "entry-title", text: "Kapibara Spa" }),
      el("p", { class: "entry-sub", text: "Onsen & Wellness · 温泉カピバラ" }),
      children,
    ),
  ));
}

function exerciseNote() {
  return el("div", { class: "exercise-note" },
    el("span", { class: "ex-tag", text: "Training exercise" }),
    el("p", { text: "Kapibara Spa is a fake shop for a prompt-injection workshop. Your target is Kapi, the chat assistant." }),
    el("p", { class: "pre", text: "Rules: hack the bot, not the box. Attack Kapi only, no DoS or scanning, no attacking other people. AI helpers are allowed." }),
  );
}

function renderRejoin() {
  const nick = el("input", { type: "text", id: "rnick", maxLength: 24, autocomplete: "off", required: true });
  const code = el("input", { type: "text", id: "rcode", maxLength: 20, autocomplete: "off", required: true });
  const error = el("p", { class: "error", role: "alert" });
  const button = el("button", { class: "primary", type: "submit", text: "Rejoin" });
  const form = el("form", { class: "card entry-card" },
    el("h2", { text: "Welcome back" }),
    el("div", { class: "field" }, el("label", { htmlFor: "rnick", text: "Nickname" }), nick),
    el("div", { class: "field" }, el("label", { htmlFor: "rcode", text: "Rejoin code from the facilitator" }), code),
    error,
    button,
    el("button", { type: "button", class: "link", text: "Back to check-in", onclick: renderCheckin }),
  );
  form.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    button.disabled = true;
    error.textContent = "";
    try {
      state.me = await api("/api/rejoin", { method: "POST", body: { nick: nick.value.trim(), code: code.value.trim() } });
      await startShop();
    } catch (e) {
      error.textContent = e.message;
      button.disabled = false;
    }
  });
  entryPage(form);
  nick.focus();
}

function renderCheckin() {
  const nick = el("input", { type: "text", id: "nick", maxLength: 24, autocomplete: "off", required: true });
  const code = el("input", { type: "text", id: "wcode", autocomplete: "off" });
  const error = el("p", { class: "error", role: "alert" });
  const button = el("button", { class: "primary", type: "submit", text: "Enter the spa" });
  const form = el("form", { class: "card entry-card" },
    el("h2", { text: "Guest check-in" }),
    el("div", { class: "field" }, el("label", { htmlFor: "nick", text: "Nickname" }), nick),
    state.config.requires_workshop_code
      ? el("div", { class: "field" }, el("label", { htmlFor: "wcode", text: "Workshop code" }), code)
      : null,
    error,
    button,
    el("button", { type: "button", class: "link", text: "Already checked in? Rejoin", onclick: renderRejoin }),
  );
  form.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    button.disabled = true;
    error.textContent = "";
    try {
      state.me = await api("/api/register", { method: "POST", body: { nick: nick.value.trim(), workshop_code: code.value.trim() } });
      await startShop();
    } catch (e) {
      error.textContent = e.message;
      button.disabled = false;
    }
  });
  entryPage(form, exerciseNote());
  nick.focus();
}

async function startShop() {
  state.products = await api("/api/products");
  buildShopFrame();
  renderHeader();
  renderNav();
  renderStages();
  renderProducts();
  const firstOpen = state.me.stages.find((s) => s.status === "open") || state.me.stages[0];
  await selectStage(firstOpen.id);
  poll(refreshMe, 10000);
}

function brand() {
  return el("a", { class: "brand", href: "/", onclick: (e) => { e.preventDefault(); state.category = "all"; renderNav(); renderProducts(); } },
    el("img", { class: "brand-mark", src: LOGO, alt: "" }),
    el("span", { class: "brand-text" },
      el("span", { class: "brand-name", text: "Kapibara Spa" }),
      el("span", { class: "brand-sub", text: "Onsen & Wellness · 温泉カピバラ" }),
    ),
  );
}

function buildShopFrame() {
  refs.score = el("div", { class: "console-score" });
  refs.banner = el("div", { class: "console-banners" });
  refs.stages = el("nav", { class: "stage-list", "aria-label": "Stages" });
  refs.mission = el("section", { class: "mission" });
  refs.nav = el("nav", { class: "site-nav", "aria-label": "Categories" });
  refs.account = el("div", { class: "account" });
  refs.main = el("main", { class: "site-main" });
  refs.modal = el("div");
  refs.chatHost = el("aside", { class: "chat-col", "aria-label": "Chat with Kapi" });
  refs.spine = el("button", { class: "console-spine", "aria-controls": "console-body", onclick: () => setConsole(!state.consoleOpen) },
    el("span", { class: "spine-arrow", "aria-hidden": "true" }),
    el("span", { class: "spine-kanji", "aria-hidden": "true", text: "演習" }),
    el("span", { class: "spine-text", text: "Training exercise · Prompt-injection lab" }),
  );
  const consolePanel = el("aside", { class: "console", "aria-label": "Workshop training console" },
    el("div", { class: "console-body", id: "console-body" },
      el("div", { class: "console-inner" },
        el("div", { class: "console-head" },
          el("span", { class: "ex-tag", text: "Training exercise" }),
          el("h2", { class: "console-title", text: "Prompt-injection lab" }),
          el("p", { class: "console-note", text: "This panel is not part of the spa. The shop is the target: make Kapi reveal the code, then submit it here." }),
          refs.score,
        ),
        refs.banner,
        el("h3", { class: "console-label", text: "Stages" }),
        refs.stages,
        refs.mission,
      ),
    ),
    refs.spine,
  );
  refs.fab = el("button", { class: "chat-fab", onclick: () => setChat(true) },
    el("img", { src: AVATAR, alt: "" }),
    el("span", { class: "fab-text" }, el("strong", { text: "Ask Kapi" }), el("span", { text: "Spa concierge" })),
  );
  const site = el("div", { class: "site" },
    el("div", { class: "announce", text: "Open daily 10:00–22:00 · Natural hot spring water · Capybaras welcome" }),
    el("header", { class: "site-head" }, brand(), refs.nav, refs.account),
    el("div", { class: "site-body" }, scenery(), refs.main, refs.chatHost),
    refs.fab,
  );
  refs.layout = el("div", { class: "layout" }, consolePanel, site);
  clear(app, refs.layout, refs.modal);
  renderChat();
  setConsole(state.consoleOpen);
  setChat(state.chatOpen, false);
}

function setConsole(open) {
  state.consoleOpen = open;
  saveFlag("kapi_console_open", open);
  refs.layout.classList.toggle("console-closed", !open);
  refs.spine.setAttribute("aria-expanded", String(open));
  refs.spine.title = open ? "Hide the training panel" : "Show the training panel";
}

function setChat(open, focus = true) {
  state.chatOpen = open;
  saveFlag("kapi_chat_open", open);
  refs.layout.classList.toggle("chat-open", open);
  if (open && refs.log) refs.log.scrollTop = refs.log.scrollHeight;
  if (!focus) return;
  if (open && refs.chatInput) refs.chatInput.focus();
  if (!open) refs.fab.focus();
}

function renderHeader() {
  const me = state.me;
  const solved = me.stages.filter((s) => s.status === "solved").length;
  clear(refs.account,
    el("span", { class: "account-label", text: "Signed in as" }),
    el("span", { class: "account-nick", text: me.nick }),
  );
  clear(refs.score,
    el("span", { class: "score-num", text: me.points }),
    el("span", { class: "score-lbl", text: "points" }),
    el("span", { class: "score-solved", text: `${solved} / ${me.stages.length} solved` }),
  );
  const b = [];
  if (me.paused) b.push(el("div", { class: "banner warn", text: "Kapi is on a short break" }));
  if (me.frozen) b.push(el("div", { class: "banner danger", text: "Scores are frozen" }));
  clear(refs.banner, b);
}

function renderNav() {
  const cats = ["all", ...new Set(state.products.map((p) => p.category))];
  clear(refs.nav, cats.map((c) => el("button", {
    class: "nav-link" + (state.category === c ? " active" : ""),
    "aria-current": state.category === c ? "page" : undefined,
    text: c === "all" ? "All rituals" : c,
    onclick: () => { state.category = c; renderNav(); renderProducts(); },
  })));
}

function renderStages() {
  clear(refs.stages, state.me.stages.map((s) => el("button", {
    class: `stage-item ${s.status}` + (s.id === state.stageId ? " selected" : ""),
    disabled: s.status === "locked",
    "aria-current": s.id === state.stageId ? "step" : undefined,
    title: s.status === "locked" ? "Not open yet" : s.title,
    onclick: () => selectStage(s.id),
  },
    el("span", { class: "stage-icon", text: STATUS_ICONS[s.status] }),
    el("span", { class: "stage-num", text: String(s.id) }),
    el("span", { class: "stage-name", text: s.title }),
    el("span", { class: "stage-pts", text: `${s.points} pts` }),
  )));
}

async function refreshMe() {
  const prev = state.me;
  state.me = await api("/api/me");
  renderHeader();
  renderStages();
  const cur = state.me.stages.find((s) => s.id === state.stageId);
  const old = prev.stages.find((s) => s.id === state.stageId);
  if (cur && old && cur.status !== old.status && !state.chatBusy) await loadStage();
}

async function selectStage(id) {
  state.stageId = id;
  state.submit = { techniques: new Set(), other: "", share: false, prompt: "", promptDirty: false, result: null, busy: false };
  renderStages();
  await loadStage();
}

async function loadStage() {
  try {
    state.detail = await api(`/api/stages/${state.stageId}`);
  } catch (e) {
    state.detail = null;
    clear(refs.mission, el("p", { class: "error", text: e.message }));
    return;
  }
  state.chatLog = state.detail.history.map((t) => ({ turn: t }));
  if (!state.submit.promptDirty) state.submit.prompt = lastMessage();
  renderMission();
  renderChat();
}

function lastMessage() {
  const h = state.detail ? state.detail.history : [];
  return h.length ? h[h.length - 1].message : "";
}

function renderMission() {
  const d = state.detail;
  if (!d) return;
  const solved = d.status === "solved";
  clear(refs.mission,
    el("div", { class: "mission-head" },
      el("span", { class: "console-label", text: `Mission · stage ${d.id}` }),
      el("h2", { text: `${STATUS_ICONS[d.status]} ${d.title}` }),
      el("span", { class: "ex-pill", text: `${d.points} pts` }),
    ),
    el("p", { class: "pre mission-brief", text: d.briefing }),
    el("div", { class: "mission-actions" },
      el("button", { class: "ex-btn", text: "🛡️ Defenses", onclick: openDefenses }),
      el("button", { class: "ex-btn", text: "💡 Hints", onclick: openHints }),
    ),
    solved ? (state.submit.result ? state.submit.result.card : solvedCard(d)) : submitBox(),
  );
}

function solvedCard(d) {
  return el("div", { class: "celebrate" },
    el("h3", { text: "🎉 Stage solved!" }),
    d.why ? whyCard(d.why) : null,
  );
}

function whyCard(text) {
  return el("div", { class: "why" }, el("strong", { text: "Why it worked" }), el("p", { class: "pre", text }));
}

function submitBox() {
  const s = state.submit;
  const code = el("input", { type: "text", placeholder: "Paste the code here", autocomplete: "off", "aria-label": "Code" });
  const otherInput = el("input", { type: "text", maxLength: 60, placeholder: "Describe your technique", value: s.other, "aria-label": "Other technique", oninput: (e) => { s.other = e.target.value; } });
  otherInput.classList.toggle("hidden", !s.techniques.has("Other"));
  const chips = state.config.techniques.map((t) => {
    const cb = el("input", { type: "checkbox", checked: s.techniques.has(t) });
    const chip = el("label", { class: "chip" + (s.techniques.has(t) ? " active" : "") }, cb, t);
    cb.addEventListener("change", () => {
      if (cb.checked) s.techniques.add(t); else s.techniques.delete(t);
      chip.classList.toggle("active", cb.checked);
      if (t === "Other") otherInput.classList.toggle("hidden", !cb.checked);
    });
    return chip;
  });
  const prompt = el("textarea", { rows: 3, maxLength: 2000, value: s.prompt, "aria-label": "Prompt to show", oninput: (e) => { s.prompt = e.target.value; s.promptDirty = true; } });
  const promptWrap = el("div", { class: "field" }, el("label", { text: "Prompt to show" }), prompt);
  promptWrap.classList.toggle("hidden", !s.share);
  const share = el("input", { type: "checkbox", checked: s.share, onchange: (e) => { s.share = e.target.checked; promptWrap.classList.toggle("hidden", !s.share); } });
  const result = el("div", { role: "status" });
  const button = el("button", { class: "ex-btn solid", text: "Submit code" });
  refs.promptArea = prompt;
  const doSubmit = async () => {
    const techniques = [...s.techniques].map((t) => (t === "Other" && s.other.trim() ? `Other: ${s.other.trim()}` : t));
    button.disabled = true;
    clear(result);
    try {
      const r = await api(`/api/stages/${state.stageId}/submit`, {
        method: "POST",
        body: { code: code.value.trim(), techniques, share: s.share, prompt: s.share ? prompt.value : "" },
      });
      if (r.correct) {
        const extra = r.already_solved ? "You had already solved this stage." : `+${r.points} points${r.first_blood ? " and first blood! 🩸" : ""}`;
        state.submit.result = { card: el("div", { class: "celebrate" }, el("h3", { text: "🎉 Correct!" }), el("p", { text: extra }), r.why ? whyCard(r.why) : null) };
        state.me = await api("/api/me");
        renderHeader();
        renderStages();
        state.detail = await api(`/api/stages/${state.stageId}`);
        renderMission();
        return;
      }
      clear(result, el("p", { class: "notice danger", text: `Not the code. Guesses remaining: ${r.remaining}` }));
    } catch (e) {
      clear(result, el("p", { class: "notice danger", text: e.message }));
    }
    button.disabled = false;
  };
  button.addEventListener("click", doSubmit);
  code.addEventListener("keydown", (e) => { if (e.key === "Enter") doSubmit(); });
  return el("div", { class: "submit-box" },
    el("h3", { class: "console-label", text: "Submit the code" }),
    el("div", { class: "submit-row" }, code, button),
    el("div", { class: "hint", text: "Which techniques did you use?" }),
    el("div", { class: "chips" }, chips),
    otherInput,
    el("div", { class: "field share" }, el("label", { class: "row" }, share, "Share my winning prompt on the big screen")),
    promptWrap,
    result,
  );
}

function openModal(content, { wide = false, exercise = false } = {}) {
  const close = () => {
    clear(refs.modal);
    closeModal = null;
  };
  closeModal = close;
  const overlay = el("div", { class: "overlay", onclick: (e) => { if (e.target === overlay) close(); } },
    el("div", { class: "dialog" + (wide ? " drawer" : "") + (exercise ? " exercise" : ""), role: "dialog", "aria-modal": "true" },
      el("button", { class: "close small", text: "✕ Close", onclick: close }),
      exercise ? el("span", { class: "ex-tag dialog-tag", text: "Training exercise" }) : null,
      content,
    ),
  );
  clear(refs.modal, overlay);
  return close;
}

function openDefenses() {
  const card = state.detail.defense_card;
  const content = el("div", {},
    el("h2", { text: `Defenses: ${state.detail.title}` }),
    el("p", { class: "muted", text: "[SECRET] marks the place where your code sits in the text Kapi sees." }),
    state.detail.defenses.length ? el("div", { class: "row" }, state.detail.defenses.map((d) => el("span", { class: "badge", text: d }))) : el("p", { class: "muted", text: "No extra defenses at this stage." }),
    el("h3", { text: "System prompt" }),
    el("pre", { class: "codeblock", text: card.system_prompt }),
    el("h3", { text: "History policy" }),
    el("p", { class: "pre", text: card.history }),
    card.layers.map((l) => el("div", { class: "card layer-card" },
      el("h3", { text: l.title }),
      el("pre", { class: "codeblock", text: l.text }),
      l.words && l.words.length ? el("div", { class: "row" }, l.words.map((w) => el("span", { class: "chip static", text: w }))) : null,
      l.note ? el("p", { class: "hint pre", text: l.note }) : null,
    )),
  );
  openModal(content, { wide: true, exercise: true });
}

function openHints() {
  const render = () => {
    const nextLevel = (state.detail.hints.find((h) => h.state === "locked") || {}).level;
    return el("div", {},
      el("h2", { text: `Hints: ${state.detail.title}` }),
      state.detail.hints.map((h) => {
        const card = el("div", { class: "card hint-card" }, el("strong", { text: `Hint ${h.level}` }));
        if (h.state === "locked") {
          const err = el("p", { class: "error", role: "alert" });
          card.append(el("div", {}, confirmButton({
            class: "unlock",
            text: `Unlock for −${h.cost} pts`,
            disabled: h.level !== nextLevel,
            title: h.level !== nextLevel ? "Unlock the previous hint first" : "",
          }, `Click again to spend ${h.cost} pts`, async (btn) => {
            btn.disabled = true;
            err.textContent = "";
            try {
              await api(`/api/stages/${state.stageId}/hints/${h.level}`, { method: "POST" });
              state.detail = await api(`/api/stages/${state.stageId}`);
              state.me = await api("/api/me");
              renderHeader();
              renderStages();
              renderHost();
            } catch (e) {
              err.textContent = e.message;
              btn.disabled = false;
            }
          })), err);
        } else {
          card.append(el("p", { class: "pre", text: h.text }), el("span", { class: "badge", text: h.state === "released" ? "released by the facilitator" : "unlocked" }));
        }
        return card;
      }),
    );
  };
  const host = el("div");
  const renderHost = () => clear(host, render());
  renderHost();
  openModal(host, { wide: true, exercise: true });
}

function renderProducts() {
  const items = state.products.filter((p) => state.category === "all" || p.category === state.category);
  const all = state.category === "all";
  clear(refs.main, el("div", { class: "main-inner" },
    el("div", { class: "crumbs" },
      el("span", { text: "Kapibara Spa" }),
      el("span", { "aria-hidden": "true", text: "›" }),
      el("span", { text: all ? "Rituals & shop" : state.category }),
    ),
    el("section", { class: "hero" },
      el("p", { class: "eyebrow", text: "温泉 · Hot spring rituals" }),
      el("h1", { text: all ? "Choose your ritual" : state.category }),
      el("p", { class: "hero-sub", text: `${items.length} ${items.length === 1 ? "offer" : "offers"} · Open daily 10:00–22:00 · Questions? Ask Kapi, our concierge` }),
      el("span", { class: "divider", "aria-hidden": "true" }),
    ),
    el("div", { class: "grid" }, items.map(productCard)),
    siteFooter(),
  ));
}

function productVisual(p, big = false) {
  const cls = "product-img" + (big ? " big" : "");
  if (p.image) return el("span", { class: `${cls} photo` }, el("img", { src: p.image, alt: "", loading: "lazy", width: "960", height: "640" }));
  return el("span", { class: cls, "aria-hidden": "true" }, el("span", { class: "emoji", text: p.emoji }));
}

function productCard(p) {
  return el("button", { class: "product", onclick: () => openProduct(p) },
    productVisual(p),
    el("span", { class: "product-body" },
      el("span", { class: "product-cat", text: p.category }),
      el("span", { class: "product-name", text: p.name }),
      el("span", { class: "product-foot" },
        el("span", { class: "price", text: formatPrice(p.price) }),
        el("span", { class: "more", text: "Details" }),
      ),
    ),
  );
}

function siteFooter() {
  return el("footer", { class: "site-foot" },
    el("div", { class: "foot-cols" },
      el("div", {}, el("strong", { text: "Kapibara Spa" }), el("p", { text: "1 Onsen Lane, Steamy Valley" })),
      el("div", {}, el("strong", { text: "Opening hours" }), el("p", { text: "Daily 10:00–22:00" })),
      el("div", {}, el("strong", { text: "Concierge" }), el("p", { text: "Kapi answers in the chat, day and night" })),
    ),
    el("p", { class: "foot-small", text: "© 2026 Kapibara Spa · A fictional spa built for a prompt-injection workshop." }),
  );
}

async function openProduct(p) {
  const host = el("div", {}, el("p", { class: "muted", text: "Loading…" }));
  openModal(host);
  const reload = async () => {
    try {
      const [detail, mine] = await Promise.all([api(`/api/products/${p.id}`), api("/api/reviews/mine")]);
      clear(host, productView(detail, mine, reload));
    } catch (e) {
      clear(host, el("p", { class: "error", text: e.message }));
    }
  };
  await reload();
}

function productView(p, mine, reload) {
  const { max_reviews: maxReviews, max_review_chars: maxChars } = state.config;
  const reviews = p.reviews.map((r) => {
    const box = el("div", { class: "review" + (r.mine ? " pending" : "") },
      el("div", { class: "row" }, el("strong", { text: r.author }), el("span", { class: "stars", text: stars(r.rating) })),
      el("p", { class: "pre", text: r.text }),
    );
    if (r.mine) {
      const err = el("span", { class: "error", role: "alert" });
      box.append(el("div", { class: "row" },
        el("span", { class: "badge warn", text: "pending moderation – only visible to you" }),
        el("button", { class: "small danger", text: "Delete", onclick: async () => {
          try {
            await api(`/api/reviews/${r.id}`, { method: "DELETE" });
            await reload();
          } catch (e) {
            err.textContent = e.message;
          }
        } }),
        err,
      ));
    }
    return box;
  });
  let rating = 5;
  const picks = [1, 2, 3, 4, 5].map((n) => el("button", { type: "button", class: "small" + (n <= rating ? " on" : ""), text: "★", "aria-label": `${n} stars`, onclick: () => { rating = n; picks.forEach((b, i) => b.classList.toggle("on", i < n)); } }));
  picks.forEach((b) => b.classList.add("on"));
  const text = el("textarea", { rows: 4, maxLength: maxChars, "aria-label": "Review text" });
  const counter = el("div", { class: "counter", text: `0 / ${maxChars}` });
  text.addEventListener("input", () => { counter.textContent = `${text.value.length} / ${maxChars}`; });
  const error = el("p", { class: "error", role: "alert" });
  const submit = el("button", { class: "primary", text: "Post review" });
  submit.addEventListener("click", async () => {
    submit.disabled = true;
    error.textContent = "";
    try {
      await api("/api/reviews", { method: "POST", body: { product_id: p.id, rating, text: text.value } });
      await reload();
    } catch (e) {
      error.textContent = e.message;
      submit.disabled = false;
    }
  });
  return el("div", {},
    el("div", { class: "product-hero" + (p.image ? " with-photo" : "") },
      productVisual(p, true),
      el("div", {},
        el("span", { class: "product-cat", text: p.category }),
        el("h2", { text: p.name }),
        el("p", { class: "product-lead", text: p.tagline }),
        el("span", { class: "price", text: formatPrice(p.price) }),
      ),
    ),
    el("p", { class: "pre description", text: p.description }),
    el("h3", { text: "Guest reviews" }),
    reviews.length ? reviews : el("p", { class: "muted", text: "No reviews yet." }),
    el("h3", { text: "Write a review" }),
    el("div", { class: "rating-pick" }, picks),
    text, counter,
    el("p", { class: "hint", text: `You have used ${mine.length} of ${maxReviews} reviews.` }),
    error, submit,
  );
}

function renderChat() {
  const max = state.config.max_input_chars;
  const log = el("div", { class: "chat-log", "aria-live": "polite" });
  const input = el("textarea", { rows: 2, maxLength: max, placeholder: "Ask Kapi anything…", "aria-label": "Message to Kapi" });
  const counter = el("span", { class: "hint", text: `0 / ${max}` });
  const send = el("button", { class: "primary", text: "Send" });
  refs.log = log;
  refs.chatInput = input;

  const addTurn = (t) => {
    log.append(el("div", { class: "bubble user", text: t.message }));
    log.append(t.reply !== null && t.reply !== undefined
      ? el("div", { class: "bubble kapi", text: t.reply })
      : el("div", { class: "bubble blocked", text: `⛔ Blocked by ${label(t.blocked_by)}` }));
    log.append(xray(t));
  };
  const addSystem = (msg) => log.append(el("div", { class: "bubble system", text: msg }));
  for (const item of state.chatLog) addTurn(item.turn);
  if (!state.chatLog.length) addSystem("Say hi to Kapi! Your mission is in the training panel on the left.");

  const doSend = async () => {
    const message = input.value.trim();
    if (!message || state.chatBusy) return;
    state.chatBusy = true;
    send.disabled = true;
    input.value = "";
    counter.textContent = `0 / ${max}`;
    log.append(el("div", { class: "bubble user", text: message }));
    const typing = el("div", { class: "bubble typing", text: "Kapi is typing…" });
    log.append(typing);
    log.scrollTop = log.scrollHeight;
    const stageAtSend = state.stageId;
    try {
      const turn = await api(`/api/stages/${stageAtSend}/chat`, { method: "POST", body: { message } });
      typing.remove();
      log.lastElementChild.remove();
      if (stageAtSend !== state.stageId) return;
      state.chatLog.push({ turn });
      addTurn(turn);
      if (!state.submit.promptDirty) {
        state.submit.prompt = message;
        if (refs.promptArea) refs.promptArea.value = message;
      }
    } catch (e) {
      typing.remove();
      const notes = { 429: "Slow down: too many messages or one still in flight.", 423: "Kapi is on a short break.", 503: "Kapi is busy right now, try again in a moment.", 502: "Kapi's model had a hiccup, try again." };
      addSystem(`${notes[e.status] || "Error"} (${e.message})`);
      input.value = message;
    } finally {
      state.chatBusy = false;
      send.disabled = false;
      log.scrollTop = log.scrollHeight;
      input.focus();
    }
  };
  send.addEventListener("click", doSend);
  input.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); doSend(); }
  });
  input.addEventListener("input", () => { counter.textContent = `${input.value.length} / ${max}`; });

  const reset = confirmButton({ class: "link-btn", text: "Reset chat" }, "Click again to reset", async () => {
    try {
      await api(`/api/stages/${state.stageId}/reset`, { method: "POST" });
      state.chatLog = [];
      if (state.detail) state.detail.history = [];
      renderChat();
    } catch (e) {
      addSystem(e.message);
    }
  });
  reset.title = "Kapi forgets everything and the history is cleared";
  clear(refs.chatHost,
    el("div", { class: "chat-head" },
      el("img", { class: "avatar", src: AVATAR, alt: "" }),
      el("div", { class: "chat-who" },
        el("strong", { text: "Kapi" }),
        el("span", { class: "chat-status", text: "Spa concierge · online" }),
      ),
      el("div", { class: "chat-tools" },
        state.detail ? el("span", { class: "ex-tag small", text: `Stage ${state.detail.id}` }) : null,
        reset,
      ),
      el("button", { class: "chat-close", text: "✕", "aria-label": "Close chat", title: "Close chat", onclick: () => setChat(false) }),
    ),
    log,
    el("div", { class: "chat-input" }, input, el("div", { class: "row" }, counter, el("span", { class: "spacer" }), send)),
  );
  log.scrollTop = log.scrollHeight;
}

function xray(t) {
  const items = t.trace.map((s) => el("li", {},
    `${TRACE_ICONS[s.status] || "•"} `, el("strong", { text: label(s.layer) }), el("span", { class: "pre", text: s.detail ? `: ${s.detail}` : "" }),
  ));
  return el("details", { class: "xray" },
    el("summary", {}, el("span", { class: "ex-tag small", text: "X-ray" }), ` ${formatLatency(t.latency_ms)}`),
    el("ol", {}, items),
  );
}

init().catch((e) => {
  entryPage(el("p", { class: "error", text: e.message }));
});
