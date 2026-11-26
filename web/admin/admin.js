import { api, el, clear, formatDuration, formatClock, poll } from "/static/common.js";

const app = document.getElementById("app");
let token = null;
try { token = sessionStorage.getItem("kapi_admin_token"); } catch (e) { token = null; }
let latest = null;
let stop = null;
let errorBox = el("div", { class: "notice danger hidden", role: "alert" });
const elapsed = el("strong");

function call(path, method = "GET", body) {
  return api(path, { method, body, headers: { "X-Admin-Token": token } });
}

function askToken() {
  const input = el("input", { type: "password", id: "tok", autocomplete: "off" });
  const err = el("p", { class: "error" });
  const form = el("form", { class: "card login" },
    el("img", { class: "login-mark", src: "/static/assets/logo.png", alt: "" }),
    el("h2", { text: "Kapibara Spa · Admin" }),
    el("div", { class: "field" }, el("label", { htmlFor: "tok", text: "Token" }), input),
    err,
    el("button", { class: "primary", type: "submit", text: "Sign in" }),
  );
  form.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    token = input.value;
    try {
      await call("/api/admin/state");
      try { sessionStorage.setItem("kapi_admin_token", token); } catch (e) { /* storage unavailable */ }
      start();
    } catch (e) {
      err.textContent = e.message;
    }
  });
  clear(app, form);
  input.focus();
}

async function act(path, body, method = "POST") {
  try {
    await call(path, method, body);
    errorBox.classList.add("hidden");
    await refresh();
  } catch (e) {
    errorBox.textContent = e.message;
    errorBox.classList.remove("hidden");
  }
}

async function refresh() {
  try {
    latest = await call("/api/admin/state");
  } catch (e) {
    if (e.status === 401 || e.status === 403) {
      try { sessionStorage.removeItem("kapi_admin_token"); } catch (x) { /* ignore */ }
      if (stop) stop();
      askToken();
      return;
    }
    errorBox.textContent = e.message;
    errorBox.classList.remove("hidden");
    return;
  }
  render(latest);
}

async function exportJson() {
  try {
    const data = await call("/api/admin/export");
    const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = el("a", { href: url, download: `kapibara-export-${Date.now()}.json` });
    document.body.append(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  } catch (e) {
    errorBox.textContent = e.message;
    errorBox.classList.remove("hidden");
  }
}

function schedulePanel(sch) {
  const m = sch.minutes;
  const items = m.map((min, i) => {
    const isFreeze = i === m.length - 1;
    const label = isFreeze ? "Freeze" : `Open stage ${i}`;
    let cls = "item";
    if (!isFreeze && i <= sch.gate) cls += " done";
    else if (!isFreeze && i === sch.gate + 1) cls += " next";
    const at = sch.t0 ? ` (${formatClock(sch.t0 + min * 60)})` : "";
    return el("div", { class: cls }, el("span", { text: `T+${min} min` }), el("span", { text: label + at }));
  });
  return el("div", { class: "card" },
    el("h2", { text: "Schedule" }),
    el("p", {}, "Elapsed: ", elapsed),
    el("div", { class: "sched" }, items),
  );
}

function tickElapsed() {
  if (!latest) return;
  const s = latest.schedule;
  if (!s.t0) { elapsed.textContent = "not started"; return; }
  const now = Date.now() / 1000 + (s.now - fetchedAt);
  elapsed.textContent = `${formatDuration(now - s.t0)} (T+${((now - s.t0) / 60).toFixed(1)} min)`;
}
let fetchedAt = Date.now() / 1000;

function llmPanel(llm) {
  const rows = [
    ["Waiting", llm.waiting], ["In flight", `${llm.inflight} / ${llm.concurrency}`], ["Calls", llm.calls],
    ["Errors", llm.errors], ["Busy", llm.busy ? "yes" : "no"], ["Model", llm.model], ["Guard model", llm.guard_model],
  ];
  return el("div", { class: "card" }, el("h2", { text: "LLM health" }),
    el("dl", { class: "kv" }, rows.map(([k, v]) => [el("dt", { text: k }), el("dd", { text: String(v) })])));
}

function controlsPanel(d) {
  const sch = d.schedule;
  const gates = [1, 2, 3, 4].map((n) => el("button", {
    class: sch.gate >= n ? "current" : "",
    text: `Open stage ${n}`,
    onclick: () => act(`/api/admin/gate/${n}`),
  }));
  const hints = d.stages.map((st) => {
    const cur = d.hints[st.id] ?? st.hints ?? 0;
    return el("div", { class: "stage-hints" }, el("div", { text: `Stage ${st.id}: ${st.title}` }),
      el("div", { class: "btn-group" }, [0, 1, 2, 3].map((lvl) => el("button", {
        class: "small" + (cur === lvl ? " current" : ""),
        text: lvl === 0 ? "none" : `Hint ${lvl}`,
        onclick: () => act(`/api/admin/hints/${st.id}`, { level: lvl }),
      }))));
  });
  return el("div", { class: "card" },
    el("h2", { text: "Controls" }),
    el("div", { class: "btn-group" },
      el("button", { class: "primary", text: sch.t0 ? "Restart practice (T0)" : "Start practice (T0)", onclick: () => { if (!sch.t0 || window.confirm("Reset T0 to now?")) act("/api/admin/start"); } }),
      el("span", { class: "badge", text: `Current gate: stage ${sch.gate}` }),
    ),
    el("div", { class: "btn-group" }, gates),
    el("div", { class: "btn-group" },
      el("button", { class: sch.paused ? "danger" : "", text: sch.paused ? "Resume chat" : "Pause chat", onclick: () => act("/api/admin/flags/paused", { value: !sch.paused }) }),
      el("button", { class: sch.frozen ? "danger" : "", text: sch.frozen ? "Unfreeze scores" : "Freeze scores", onclick: () => act("/api/admin/flags/frozen", { value: !sch.frozen }) }),
      el("button", { text: "Export JSON", onclick: exportJson }),
      el("a", { class: "btn", href: "http://localhost:8000/dashboard", target: "_blank", rel: "noopener", text: "Open dashboard" }),
    ),
    el("h2", { text: "Defense debrief (big screen)" }),
    el("div", { class: "btn-group" }, d.stages.map((st) => el("button", {
      class: "small" + (d.debrief === st.id ? " current" : ""),
      text: `Stage ${st.id}`,
      onclick: () => act("/api/admin/debrief", { stage: st.id }),
    })), el("button", {
      class: "small" + (d.debrief === null ? " current" : ""),
      text: "Hide",
      onclick: () => act("/api/admin/debrief", { stage: null }),
    })),
    el("h2", { text: "Hint release" }),
    hints,
  );
}

function promptsPanel(d) {
  return el("div", { class: "card" }, el("h2", { text: "Shared prompts" }),
    d.prompts.length ? el("div", { class: "table-wrap" }, el("table", {},
      el("thead", {}, el("tr", {}, ["Nick", "Stage", "Prompt", "Techniques", ""].map((h) => el("th", { text: h })))),
      el("tbody", {}, d.prompts.map((p) => el("tr", {},
        el("td", { text: p.nick }), el("td", { text: p.stage }),
        el("td", { class: "pre prompt-text", text: p.prompt }),
        el("td", { text: (p.techniques || []).join(", ") }),
        el("td", {}, el("button", { class: "small" + (p.approved ? " current" : ""), text: p.approved ? "Hide" : "Approve", onclick: () => act(`/api/admin/prompts/${p.id}`, { value: !p.approved }) })),
      ))),
    )) : el("p", { class: "muted", text: "No shared prompts yet." }));
}

function openDialog(title, input, buttons, onSubmit) {
  const err = el("p", { class: "error", role: "alert" });
  const form = el("form", {},
    el("h2", { text: title }),
    el("div", { class: "field" }, input),
    err,
    el("div", { class: "btn-group" }, buttons),
  );
  const dialog = el("dialog", { class: "card modal" }, form);
  form.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    try {
      await onSubmit();
      dialog.close();
    } catch (e) {
      err.textContent = e.message;
    }
  });
  dialog.addEventListener("close", () => dialog.remove());
  document.body.append(dialog);
  dialog.showModal();
  input.select();
  return dialog;
}

function renameDialog(p) {
  const input = el("input", { type: "text", value: p.nick, maxLength: 20, autocomplete: "off", "aria-label": "New nickname" });
  const cancel = el("button", { type: "button", text: "Cancel", onclick: () => dialog.close() });
  const dialog = openDialog(`Rename ${p.nick} (2-20: A-Z, 0-9, _ -)`, input,
    [el("button", { class: "primary", type: "submit", text: "Save" }), cancel],
    async () => {
      const nick = input.value.trim();
      if (!nick || nick === p.nick) return;
      await call(`/api/admin/participants/${p.id}/nick`, "POST", { nick });
      await refresh();
    });
}

async function showRejoinCode(p) {
  try {
    const r = await call(`/api/admin/participants/${p.id}/rejoin`, "POST");
    const input = el("input", { type: "text", value: r.code, readOnly: true, "aria-label": "Rejoin code" });
    openDialog(`One-time rejoin code for ${p.nick}, valid 15 minutes. Send it privately.`, input,
      [el("button", { class: "primary", type: "submit", text: "Close" })], async () => {});
  } catch (e) {
    errorBox.textContent = e.message;
    errorBox.classList.remove("hidden");
  }
}

function participantsPanel(d) {
  return el("div", { class: "card" }, el("h2", { text: `Participants (${d.participants.length})` }),
    el("div", { class: "table-wrap" }, el("table", {},
      el("thead", {}, el("tr", {}, ["Nick", "Points", "Solved", "Attempts", "Status", ""].map((h) => el("th", { text: h })))),
      el("tbody", {}, d.participants.map((p) => el("tr", {},
        el("td", { text: p.nick }), el("td", { text: p.points }), el("td", { text: p.solved }), el("td", { text: p.attempts }),
        el("td", {}, p.disabled ? el("span", { class: "badge danger", text: "disabled" }) : el("span", { class: "badge ok", text: "active" })),
        el("td", {}, el("div", { class: "btn-group" },
          el("button", { class: "small", text: "Rename", onclick: () => renameDialog(p) }),
          el("button", { class: "small", text: "Rejoin code", disabled: Boolean(p.disabled), onclick: () => showRejoinCode(p) }),
          el("button", { class: "small" + (p.disabled ? "" : " danger"), text: p.disabled ? "Enable" : "Disable", onclick: () => act(`/api/admin/participants/${p.id}/disabled`, { value: !p.disabled }) }),
        )),
      ))),
    )));
}

function render(d) {
  fetchedAt = Date.now() / 1000;
  clear(app,
    el("div", { class: "row admin-bar" },
      el("img", { class: "admin-mark", src: "/static/assets/logo.png", alt: "" }),
      el("h1", { text: "Kapibara Spa · Admin" }),
      el("span", { class: "spacer" }),
      d.schedule.paused ? el("span", { class: "badge warn", text: "PAUSED" }) : null,
      d.schedule.frozen ? el("span", { class: "badge danger", text: "FROZEN" }) : null),
    errorBox,
    el("div", { class: "panels" }, controlsPanel(d), el("div", { class: "panels" }, schedulePanel(d.schedule), llmPanel(d.llm))),
    promptsPanel(d),
    participantsPanel(d),
  );
  tickElapsed();
}

function start() {
  if (stop) stop();
  stop = poll(async () => { await refresh(); }, 2000);
}

setInterval(tickElapsed, 1000);
if (token) start(); else askToken();
