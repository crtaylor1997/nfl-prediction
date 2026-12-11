"use strict";

const $ = (id) => document.getElementById(id);
let apiBase = "";

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") node.className = v;
    else if (k === "style") node.style.cssText = v;
    else node.setAttribute(k, v);
  }
  for (const child of children) node.append(child);
  return node;
}

const pct = (p) => `${Math.round(p * 100)}%`;

// Positive margin/spread = home team favored (nflverse convention).
function line(margin, home, away) {
  if (margin === null || margin === undefined) return "—";
  if (Math.abs(margin) < 0.05) return "Pick'em";
  return `${margin > 0 ? home : away} −${Math.abs(margin).toFixed(1)}`;
}

function minutesAgo(iso) {
  const mins = Math.round((Date.now() - new Date(iso).getTime()) / 60000);
  if (mins < 1) return "just now";
  if (mins < 60) return `${mins} min ago`;
  const hours = Math.round(mins / 60);
  if (hours < 48) return `${hours} h ago`;
  return new Date(iso).toLocaleDateString();
}

function formatDate(day) {
  return new Date(`${day}T12:00:00`).toLocaleDateString(undefined, { weekday: "short", month: "short", day: "numeric" });
}

function renderValidation(validation) {
  const section = $("validation");
  if (!validation) { section.hidden = true; return; }
  const checks = validation.checks || [];
  const passed = checks.filter((c) => c.passed).length;
  section.hidden = false;
  section.className = `validation ${validation.passed ? "ok" : "bad"}`;
  $("validation-summary").textContent = validation.passed
    ? `✓ All ${checks.length} validation checks passed before publishing`
    : `✗ ${checks.length - passed} of ${checks.length} validation checks failed — not published`;
  $("validation-checks").replaceChildren(
    ...checks.map((c) => el("li", { class: c.passed ? "pass" : "fail" }, `${c.passed ? "✓" : "✗"} ${c.name.replaceAll("_", " ")}: ${c.detail}`))
  );
}

function renderGames(games) {
  const body = $("games-body");
  if (!games || games.length === 0) {
    body.replaceChildren(el("tr", {}, el("td", { colspan: "5", class: "empty" }, "No games in this run.")));
    return;
  }
  body.replaceChildren(
    ...games.map((g) => {
      const awayW = g.away_win_prob * 100;
      return el(
        "tr",
        {},
        el("td", { class: "matchup" }, `${g.away_team} @ ${g.home_team}`, el("span", { class: "date" }, formatDate(g.gameday))),
        el(
          "td",
          {},
          el(
            "div",
            { class: "prob", "aria-label": `${g.away_team} ${pct(g.away_win_prob)}, ${g.home_team} ${pct(g.home_win_prob)}` },
            el("div", { class: "prob-labels" },
              el("span", { class: "away" }, `${g.away_team} ${pct(g.away_win_prob)}`),
              el("span", { class: "home" }, `${g.home_team} ${pct(g.home_win_prob)}`)),
            el("div", { class: "bar" },
              el("span", { class: "away", style: `width:${awayW}%` }),
              el("span", { class: "home", style: `width:${100 - awayW}%` }))
          )
        ),
        el("td", { class: "num" }, `${g.proj_away_score.toFixed(1)} – ${g.proj_home_score.toFixed(1)}`),
        el("td", { class: "num" }, line(g.proj_margin, g.home_team, g.away_team)),
        el("td", { class: "num" }, line(g.market_spread, g.home_team, g.away_team))
      );
    })
  );
}

function stat(label, value, hint) {
  return el("div", { class: "stat" }, el("div", { class: "label" }, label), el("div", { class: "value" }, value), el("div", { class: "hint" }, hint));
}

function renderModel(model) {
  if (!model) return;
  const bt = model.backtest || {};
  $("model-stats").replaceChildren(
    stat("Model error (margin)", `${bt.model_rmse?.toFixed(2)} pts`, `RMSE on ${bt.n_games} games predicted before they were played`),
    stat("Betting market error", `${bt.market_rmse?.toFixed(2)} pts`, "Same games, using the market line"),
    stat("Home-field advantage", `${model.home_field >= 0 ? "+" : ""}${model.home_field.toFixed(2)} pts`, `Fit on ${model.games_fitted} games`),
    stat("Score spread (σ)", `${model.sigma.toFixed(2)} pts`, `Calibrated up from ${model.sigma_in_sample.toFixed(2)} in-sample`)
  );
}

function render(data) {
  $("subtitle").textContent =
    `${data.season} season · Week ${data.week} · ${data.n_sims.toLocaleString()} simulations per game · updated ${minutesAgo(data.generated_at)}`;
  renderValidation(data.validation);
  renderGames(data.games);
  renderModel(data.model);
}

async function loadLatest() {
  try {
    const res = await fetch(`data/latest.json?t=${Date.now()}`, { cache: "no-store" });
    if (!res.ok) throw new Error(res.status);
    render(await res.json());
  } catch {
    $("subtitle").textContent = "No predictions published yet.";
  }
}

async function runSimulation() {
  const btn = $("run-btn");
  const status = $("run-status");
  btn.disabled = true;
  const started = Date.now();
  const tick = setInterval(() => {
    const s = Math.round((Date.now() - started) / 1000);
    status.textContent = `Simulating… ${s}s${s > 8 ? " (the first run wakes the server up and can take ~30s)" : ""}`;
  }, 500);

  try {
    const res = await fetch(`${apiBase}/api/simulate`, { method: "POST" });
    const data = await res.json().catch(() => ({}));
    if (res.status === 422) {
      renderValidation(data.validation);
      status.textContent = "This run failed validation, so it wasn't published. Showing the previous predictions.";
    } else if (!res.ok) {
      status.textContent = data.error || `Request failed (${res.status}).`;
    } else {
      render(data);
      status.textContent = data.cached
        ? `A run finished ${minutesAgo(data.generated_at)}; showing that instead of re-simulating.`
        : `Done in ${Math.round((Date.now() - started) / 1000)}s.`;
    }
  } catch {
    status.textContent = "Couldn't reach the simulation service.";
  } finally {
    clearInterval(tick);
    btn.disabled = false;
  }
}

async function init() {
  try {
    const res = await fetch(`config.json?t=${Date.now()}`, { cache: "no-store" });
    if (res.ok) apiBase = ((await res.json()).apiBase || "").replace(/\/$/, "");
  } catch { /* same-origin fallback */ }
  $("run-btn").addEventListener("click", runSimulation);
  await loadLatest();
}

init();
