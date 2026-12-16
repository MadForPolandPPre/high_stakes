// High Stakes web form: collects the request, calls /api/plan, draws the signposts.
"use strict";

const form = document.getElementById("plan-form");
const results = document.getElementById("results");
const emptyState = document.getElementById("empty");
const formError = document.getElementById("form-error");
const submitBtn = document.getElementById("submit");
const tripTemplate = document.getElementById("trip-template");

const VERDICT_TEXT = { go: "Go", caution: "Caution", not_recommended: "Not recommended" };
const DIFFICULTY_TEXT = {
  T: "Grade T, easy path", E: "Grade E, hiking trail", EE: "Grade EE, for experienced hikers",
  EEA: "Grade EEA, via ferrata", easy: "Easy walking", moderate: "Some hills and stairs",
};
const GEAR_GROUPS = [
  ["essential", "Essential", ""],
  ["recommended", "Recommended", ""],
  ["technical", "Technical", "needs training"],
];

let config = { tomorrow: "", demo_mode: false, agent_mode: "stub" };

// Small DOM helper: el("li", {className: "x"}, "text", child...)
function el(tag, props = {}, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  for (const c of children) if (c !== null && c !== undefined) node.append(c);
  return node;
}

// CAI signs show walking time as "2h 50'"
function caiTime(hours) {
  if (hours === null || hours === undefined) return "";
  const total = Math.round(hours * 60 / 5) * 5;
  const h = Math.floor(total / 60), m = total % 60;
  return m ? `${h}h ${String(m).padStart(2, "0")}'` : `${h}h`;
}

// Turn URLs in a note into links (text nodes only, so nothing is injected as HTML).
function linkify(text) {
  const parts = [];
  let last = 0;
  for (const m of text.matchAll(/https:\/\/[^\s|]+/g)) {
    parts.push(text.slice(last, m.index));
    parts.push(el("a", { href: m[0], target: "_blank", rel: "noopener" }, "map"));
    last = m.index + m[0].length;
  }
  parts.push(text.slice(last));
  return parts;
}

function fmtTemp(v) { return `${Math.round(v)}`.replace("-", "−"); }

async function loadConfig() {
  try {
    const res = await fetch("/api/config");
    config = await res.json();
  } catch (_) { /* keep defaults: the form still works */ }
  form.date.value = config.tomorrow || new Date(Date.now() + 864e5).toISOString().slice(0, 10);
  document.getElementById("demo-badge").hidden = !config.demo_mode;
  if (config.agent_mode === "llm") {
    // With the AI agent on, describing your day in your own words comes first.
    const field = document.getElementById("free-text-field");
    form.querySelector(".planner-title").after(field);
    document.getElementById("free-text-label").textContent = "Describe your day";
    form.free_text.rows = 3;
    form.free_text.placeholder = "e.g. an easy hike with great views to take my girlfriend on Saturday";
    document.getElementById("free-text-hint").textContent =
      "Say it in your own words. The fields below are optional: what you write here wins.";
  } else {
    document.getElementById("free-text-hint").textContent =
      "Only the AI agent reads this. Right now answers come from the rule-based planner, which uses the fields above.";
  }

  const list = document.getElementById("places");
  for (const p of config.places || []) list.append(el("option", { value: p }));

  const chips = document.getElementById("equipment");
  for (const e of config.equipment || []) {
    chips.append(el("label", {},
      el("input", { type: "checkbox", name: "equipment", value: e.value }),
      el("span", {}, e.label)));
  }
}

function syncActivity() {
  const hiking = form.activity.value === "hiking";
  document.querySelectorAll(".hike-only").forEach(n => { n.hidden = !hiking; });
  document.getElementById("distance-legend").textContent =
    hiking ? "Hiking distance, in km" : "Walking distance, in km";
}

function readForm() {
  const f = new FormData(form);
  const num = k => (f.get(k) === "" || f.get(k) === null ? null : Number(f.get(k)));
  return {
    activity: f.get("activity"),
    near: (f.get("near") || "").trim() || null,
    start: (f.get("start") || "").trim() || "Rome",
    date: f.get("date"),
    distance_km_min: num("distance_km_min") ?? 0,
    distance_km_max: num("distance_km_max") ?? 10,
    fitness: f.get("fitness"),
    experience: f.get("activity") === "hiking" ? f.get("experience") : "beginner",
    equipment: f.get("activity") === "hiking" ? f.getAll("equipment") : [],
    transport: f.get("transport"),
    max_travel_minutes: num("max_travel_minutes"),
    min_days: f.get("activity") === "hiking" ? Number((f.get("days") || "1-1").split("-")[0]) : 1,
    max_days: f.get("activity") === "hiking" ? Number((f.get("days") || "1-1").split("-")[1]) : 1,
    free_text: (f.get("free_text") || "").trim() || null,
  };
}

function validate(req) {
  if (!req.date) return "Pick a date.";
  if (req.distance_km_max <= 0) return "The longest distance must be more than 0 km.";
  if (req.distance_km_min > req.distance_km_max) return "The shortest distance can't be longer than the longest.";
  return "";
}

function showLoading() {
  results.setAttribute("aria-busy", "true");
  results.replaceChildren(el("p", { className: "loading" },
    el("span", { className: "marker", ariaHidden: "true" }),
    config.agent_mode === "llm" ? "Reading your request, then checking trails, weather and daylight…"
                                : "Checking trails, weather and daylight…"));
}

function showError(title, details = []) {
  results.setAttribute("aria-busy", "false");
  const box = el("div", { className: "error-box", role: "alert" }, el("h2", {}, title));
  if (details.length) box.append(el("ul", {}, ...details.map(d => el("li", {}, d))));
  box.append(el("p", {}, "Check the form and try again."));
  results.replaceChildren(box);
}

function renderTrip(opt) {
  const node = tripTemplate.content.firstElementChild.cloneNode(true);
  node.classList.add(`v-${opt.verdict}`);
  node.querySelector(".sign-name").textContent = opt.name;
  node.querySelector(".sign-time").textContent = caiTime(opt.stats.est_hours);

  node.querySelector(".verdict").textContent = VERDICT_TEXT[opt.verdict] || opt.verdict;
  node.querySelector(".score").textContent = `Match ${opt.match_score}/100`;

  const s = opt.stats;
  const facts = node.querySelector(".facts");
  if (s.days > 1) facts.append(el("li", {}, `${s.days} days`));
  if (opt.region) facts.append(el("li", {}, opt.region));
  if (s.distance_km !== null) facts.append(el("li", {}, `${s.distance_km} km${s.days > 1 ? " in total" : ""}`));
  if (s.ascent_m) facts.append(el("li", {}, `${Math.round(s.ascent_m)} m climb`));
  if (s.difficulty) facts.append(el("li", {}, DIFFICULTY_TEXT[s.difficulty] || s.difficulty));
  if (s.travel_minutes !== null) {
    const t = s.travel_minutes >= 120 ? `${(s.travel_minutes / 60).toFixed(1).replace(".0", "")} h`
                                      : `${s.travel_minutes} min`;
    facts.append(el("li", {}, `${t} by ${s.travel_mode === "car" ? "car" : "train or bus"}`));
  } else if (s.travel_note) {
    facts.append(el("li", {}, s.travel_note.charAt(0).toUpperCase() + s.travel_note.slice(1)));
  }
  const CHECK_TEXT = { verified: "Checked on the ground", source_checked: "Checked against a published source",
                       draft: "Unverified data" };
  facts.append(el("li", { className: opt.check_status === "draft" ? "unverified" : "checked" },
    CHECK_TEXT[opt.check_status] || "Unverified data"));

  const w = opt.weather;
  const weather = node.querySelector(".weather");
  if (w.available) {
    const parts = [w.label];
    if (w.temp_min_c !== null) parts.push(`${fmtTemp(w.temp_min_c)} to ${fmtTemp(w.temp_max_c)} °C`);
    if (w.precip_prob_pct !== null) parts.push(`${Math.round(w.precip_prob_pct)}% chance of rain`);
    if (w.wind_gust_kmh !== null) parts.push(`gusts up to ${Math.round(w.wind_gust_kmh)} km/h`);
    weather.textContent = `${parts.join(", ")}.${w.sunset ? ` Sunset ${w.sunset}.` : ""}`;
  } else {
    weather.textContent = `No forecast yet.${w.sunset ? ` Sunset ${w.sunset}.` : ""}`;
  }

  if (opt.day_plan && opt.day_plan.length) {
    const box = node.querySelector(".day-plan");
    box.hidden = false;
    const ol = box.querySelector("ol");
    opt.day_plan.forEach(d => {
      const night = d.overnight ? ` Night: ${d.overnight}.` : "";
      ol.append(el("li", { className: `v-${d.verdict}` },
        el("strong", {}, `${d.name} `),
        el("span", { className: "day-verdict" }, `(${VERDICT_TEXT[d.verdict] || d.verdict})`),
        el("small", {}, `${d.distance_km} km, ${Math.round(d.ascent_m)} m climb, ${caiTime(d.est_hours)}. ` +
                        `${d.weather}.${night}`)));
    });
  }

  const why = node.querySelector(".why ul");
  opt.why_it_fits.forEach(r => why.append(el("li", {}, r)));
  const watch = node.querySelector(".watch ul");
  opt.watch_out.forEach(r => watch.append(el("li", {}, r)));
  if (!opt.watch_out.length) node.querySelector(".watch").hidden = true;

  if (opt.missing_required.length) {
    const m = node.querySelector(".missing");
    m.hidden = false;
    m.textContent = `You don't have: ${opt.missing_required.join(", ")}. These need training too. ` +
      "Choose a lower route, or go with a certified mountain guide (guida alpina).";
  }

  const groups = node.querySelector(".gear-groups");
  let count = 0;
  for (const [key, title, note] of GEAR_GROUPS) {
    const items = opt.gear[key] || [];
    if (!items.length) continue;
    count += items.length;
    const ul = el("ul");
    items.forEach(g => {
      const box = el("input", { type: "checkbox", checked: g.owned === true });
      ul.append(el("li", {}, el("label", { className: "gear-item" }, box,
        el("span", {}, g.item, el("small", {}, g.why)))));
    });
    groups.append(el("div", { className: `gear-${key}` },
      el("h5", {}, title, note ? el("small", {}, ` (${note})`) : null), ul));
  }
  node.querySelector(".gear summary").textContent = `What to bring (${count} items)`;
  if (opt.verdict !== "go" || opt.missing_required.length) node.querySelector(".gear").open = false;

  const map = node.querySelector(".map-link");
  if (opt.links && opt.links[0]) map.href = opt.links[0]; else map.hidden = true;

  node.querySelector(".print-gear").addEventListener("click", () => {
    document.querySelectorAll(".trip.printing").forEach(t => t.classList.remove("printing"));
    node.classList.add("printing");
    node.querySelector(".gear").open = true;
    window.print();
  });
  return node;
}

function renderPlan(plan) {
  results.setAttribute("aria-busy", "false");
  // First sentence as the headline, the rest as a readable paragraph.
  const cut = plan.summary.indexOf(". ");
  const headline = cut > 0 ? plan.summary.slice(0, cut + 1) : plan.summary;
  const detail = cut > 0 ? plan.summary.slice(cut + 2) : "";
  const blocks = [
    el("h2", { className: "summary", tabIndex: -1 }, headline),
    detail ? el("p", { className: "summary-detail" }, detail) : null,
    el("p", { className: "answered-by" },
      plan.generated_by === "llm" ? "Answered by the AI agent, using High Stakes' rule-checked data."
                                  : "Answered by the rule-based planner (no AI)."),
  ];
  if (plan.options.length) {
    blocks.push(el("div", { className: "trips" }, ...plan.options.map(renderTrip)));
  }
  if (plan.questions_for_user.length) {
    blocks.push(el("ul", { className: "questions" }, ...plan.questions_for_user.map(q => el("li", {}, q))));
  }
  const meta = el("details", { className: "meta", open: plan.options.length === 0 },
    el("summary", {}, "How this was worked out"));
  if (plan.assumptions.length) {
    meta.append(el("p", {}, "Assumptions:"), el("ul", {}, ...plan.assumptions.map(a => el("li", {}, a))));
  }
  if (plan.notes.length) {
    meta.append(el("p", {}, "Notes:"), el("ul", {}, ...plan.notes.map(n => el("li", {}, ...linkify(n)))));
  }
  blocks.push(meta);
  results.replaceChildren(...blocks.filter(Boolean));
  const heading = results.querySelector(".summary");
  heading.focus({ preventScroll: true });
  if (window.matchMedia("(max-width: 860px)").matches) heading.scrollIntoView({ behavior: "smooth" });
}

async function submitPlan(event) {
  if (event) event.preventDefault();
  const req = readForm();
  const problem = validate(req);
  formError.hidden = !problem;
  formError.textContent = problem;
  if (problem) return;

  submitBtn.disabled = true;
  submitBtn.textContent = "Finding trips…";
  showLoading();
  try {
    const res = await fetch("/api/plan", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(req),
    });
    const data = await res.json();
    if (!res.ok) showError(data.error || "The planner couldn't read the form.", data.details || []);
    else renderPlan(data);
  } catch (_) {
    showError("The planner didn't answer.", ["Is the High Stakes server still running?"]);
  } finally {
    submitBtn.disabled = false;
    submitBtn.textContent = "Find trips";
  }
}

const EXAMPLES = {
  tivoli: { activity: "hiking", near: "Tivoli", distance_km_min: 0, distance_km_max: 10, fitness: "medium",
            experience: "beginner", equipment: ["hiking_boots", "rain_jacket"], transport: "car" },
  terminillo: { activity: "hiking", near: "Terminillo", distance_km_min: 0, distance_km_max: 12, fitness: "medium",
                experience: "beginner", equipment: ["hiking_boots"], transport: "car" },
  city: { activity: "city", near: "", distance_km_min: 0, distance_km_max: 8, fitness: "medium",
          experience: "beginner", equipment: [], transport: "public_transport" },
  dolomites: { activity: "hiking", near: "Dolomites", start: "Milan", days: "4-7", distance_km_min: 5,
               distance_km_max: 18, fitness: "high", experience: "experienced",
               equipment: ["hiking_boots", "rain_jacket", "warm_layers", "headlamp", "trekking_poles"],
               transport: "car" },
};

function applyExample(name) {
  const ex = EXAMPLES[name];
  form.querySelector(`input[name=activity][value=${ex.activity}]`).checked = true;
  form.near.value = ex.near;
  form.start.value = ex.start || "Rome";
  form.days.value = ex.days || "1-1";
  form.distance_km_min.value = ex.distance_km_min;
  form.distance_km_max.value = ex.distance_km_max;
  form.querySelector(`input[name=fitness][value=${ex.fitness}]`).checked = true;
  form.experience.value = ex.experience;
  form.querySelectorAll("input[name=equipment]").forEach(c => { c.checked = ex.equipment.includes(c.value); });
  form.querySelector(`input[name=transport][value=${ex.transport}]`).checked = true;
  syncActivity();
  submitPlan();
}

form.addEventListener("submit", submitPlan);
form.addEventListener("change", e => { if (e.target.name === "activity") syncActivity(); });
emptyState.addEventListener("click", e => {
  const btn = e.target.closest("[data-example]");
  if (btn) applyExample(btn.dataset.example);
});
window.addEventListener("afterprint", () => {
  document.querySelectorAll(".trip.printing").forEach(t => t.classList.remove("printing"));
});

loadConfig().then(syncActivity);
