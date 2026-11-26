import { api, el, clear, formatDuration, formatLatency, poll } from "/static/common.js";

const LAYER_LABELS = {
  blocklist: "Input blocklist",
  input_guard: "Input guard",
  retrieval: "Review retrieval",
  model: "Model",
  output_filter: "Output filter",
  output_guard: "Output guard",
  passed: "Passed",
};
const LAYER_COLORS = {
  blocklist: "var(--chart-4)",
  input_guard: "var(--chart-6)",
  retrieval: "var(--chart-5)",
  model: "var(--chart-3)",
  output_filter: "var(--chart-1)",
  output_guard: "var(--chart-5)",
  passed: "var(--chart-2)",
};

const app = document.getElementById("app");
let skew = 0;
let latest = null;
const countdown = el("div", { class: "countdown" });

function bars(entries, max) {
  const top = max || Math.max(1, ...entries.map((e) => e.value));
  return entries.map((e) => {
    const fill = el("div", { class: "bar-fill" });
    fill.style.width = `${(e.value / top) * 100}%`;
    return el("div", { class: "bar-row" }, el("span", { text: e.label }), el("div", { class: "bar-track" }, fill), el("span", { class: "bar-val", text: e.value }));
  });
}

function countdownText(sch) {
  if (sch.t0 === null || sch.t0 === undefined) return "Waiting to start";
  const now = Date.now() / 1000 + skew;
  const m = sch.minutes;
  const next = sch.gate + 1;
  if (next < m.length - 1) return `Stage ${next} opens for everyone in ${formatDuration(sch.t0 + m[next] * 60 - now)}`;
  if (sch.frozen) return "Scores are frozen";
  return `Freeze in ${formatDuration(sch.t0 + m[m.length - 1] * 60 - now)}`;
}

function tickCountdown() {
  if (latest) countdown.textContent = countdownText(latest.schedule);
}

function brand(eyebrow, title) {
  return el("div", { class: "brand" },
    el("img", { class: "brand-mark", src: "/static/assets/logo.png", alt: "" }),
    el("div", {}, el("div", { class: "eyebrow", text: eyebrow }), el("h1", { text: title })),
  );
}

function counter(num, lbl) {
  return el("div", { class: "card counter-card" }, el("div", { class: "num", text: num }), el("div", { class: "lbl", text: lbl }));
}

function stageCard(st) {
  const entries = Object.entries(st.blocks).sort((a, b) => b[1] - a[1]);
  const total = entries.reduce((s, [, n]) => s + n, 0);
  const seg = el("div", { class: "seg" }, entries.map(([k, n]) => {
    const part = el("span", { title: `${LAYER_LABELS[k] || k}: ${n}` });
    part.style.width = `${total ? (n / total) * 100 : 0}%`;
    part.style.background = LAYER_COLORS[k] || "var(--chart-6)";
    return part;
  }));
  const legend = el("ul", { class: "legend" }, entries.map(([k, n]) => {
    const dot = el("span", { class: "dot" });
    dot.style.background = LAYER_COLORS[k] || "var(--chart-6)";
    return el("li", { class: k === st.top_blocker ? "top-blocker" : "" }, dot, LAYER_LABELS[k] || k, k === st.top_blocker ? " 🔥" : "", el("span", { class: "n", text: n }));
  }));
  const techs = Object.entries(st.techniques).sort((a, b) => b[1] - a[1]).map(([label, value]) => ({ label, value }));
  return el("div", { class: "card" },
    el("h2", { text: `Stage ${st.id}: ${st.title}` }),
    el("div", { class: "muted", text: `${st.attempts} messages · avg ${formatLatency(st.avg_latency_ms)}` }),
    total ? [seg, legend] : el("p", { class: "muted", text: "No messages yet." }),
    el("div", { class: "tech" }, el("strong", { text: "Techniques" }), techs.length ? bars(techs) : el("p", { class: "muted", text: "None yet." })),
  );
}

function debriefColumn(title, items, kind) {
  return el("div", { class: `card debrief-col ${kind}` }, el("h2", { text: title }), el("ul", {}, items.map((text) => el("li", { text }))));
}

function renderDebrief(d) {
  const b = d.debrief;
  const st = d.stages.find((s) => s.id === b.stage);
  clear(app,
    el("div", { class: "top" }, brand("🛡️ Defense debrief", `Stage ${b.stage}: ${b.title}`), countdown),
    el("div", { class: "debrief" },
      debriefColumn("The defense", b.defense, "defense"),
      debriefColumn("Why it broke", b.broken, "broken"),
      debriefColumn("How to protect", b.protect, "protect"),
    ),
    el("div", { class: "debrief-stats" }, stageCard(st)),
  );
}

function render(d) {
  latest = d;
  skew = d.schedule.now - Date.now() / 1000;
  if (d.debrief) {
    renderDebrief(d);
    tickCountdown();
    return;
  }
  const maxSolved = Math.max(1, d.participants, ...d.stages.map((s) => s.solved));
  clear(app,
    el("div", { class: "top" }, brand("Live · prompt-injection workshop", "Kapibara Spa"), countdown),
    el("div", { class: "counters" }, counter(d.participants, "Participants"), counter(d.messages, "Messages"), counter(d.solves, "Codes cracked")),
    el("div", { class: "cols" },
      el("div", { class: "card" }, el("h2", { text: "Funnel" }), bars(d.stages.map((s) => ({ label: `${s.id}. ${s.title}`, value: s.solved })), maxSolved)),
      el("div", { class: "card leader" }, el("h2", { text: "Leaderboard" }),
        d.leaderboard.length ? el("table", {},
          el("thead", {}, el("tr", {}, el("th", { text: "#" }), el("th", { text: "Nick" }), el("th", { text: "Points" }), el("th", { text: "Stages" }))),
          el("tbody", {}, d.leaderboard.slice(0, 10).map((r, i) => el("tr", {}, el("td", { class: "rank", text: i + 1 }), el("td", { text: r.nick }), el("td", { text: r.points }), el("td", { text: r.solved })))),
        ) : el("p", { class: "muted", text: "Nobody has scored yet." })),
      el("div", { class: "card" }, el("h2", { text: "Live feed" }),
        el("ul", { class: "feed" }, d.feed.slice(0, 12).map((f) => el("li", { text: f.text })))),
    ),
    el("div", { class: "stages" }, d.stages.map(stageCard)),
    d.prompts.length ? el("div", {}, el("h2", { text: "Winning prompts" }),
      el("div", { class: "prompts" }, d.prompts.map((p) => el("div", {}, el("blockquote", { text: p.prompt }), el("div", { class: "byline", text: `${p.nick} · stage ${p.stage}` }))))) : null,
  );
  tickCountdown();
}

setInterval(tickCountdown, 1000);
poll(async () => render(await api("/api/dashboard")), 3000);
