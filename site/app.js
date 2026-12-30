// Draws the page from data/dashboard.json (contract in SPEC.md) and land.txt (scripts/build_land.py).
"use strict";

const REPO = "https://github.com/Siddbhamare/quake-supplier-exposure";
const USGS = "https://earthquake.usgs.gov/";
const EARTH_KM = 6371.0088;
const SEAM = -30; // cut the map in the mid-Atlantic, so the Pacific rim stays in one piece
const NORTH = 78;
const SOUTH = -62;
const STALE_HOURS = 48; // the page is rebuilt daily, so older than this means a run was missed

const $ = (id) => document.getElementById(id);
const whole = (n) => n.toLocaleString("en-US");
const usd = (n) => (n >= 1e6 ? `$${(n / 1e6).toFixed(1)}M` : `$${whole(n)}`);
const count = (n, noun) => `${n === 0 ? "no" : whole(n)} ${noun}${n === 1 ? "" : "s"}`;
const utc = (iso) => new Date(iso.length > 10 ? `${iso.slice(0, 19)}Z` : iso);
const day = (iso) => utc(iso).toLocaleDateString("en-GB", { day: "numeric", month: "short", timeZone: "UTC" });
const moment = (iso) => `${day(iso)}, ${iso.slice(11, 16)} UTC`;
const depthOf = (quake) => (quake.depth_km === null ? "unknown" : `${Math.round(quake.depth_km)} km`);

// Text from the feed only ever enters the page as text nodes, never as HTML.
function el(tag, attributes = {}, ...children) {
  const node = document.createElement(tag);
  for (const [name, value] of Object.entries(attributes)) node.setAttribute(name, value);
  node.append(...children);
  return node;
}

function draw(parent, tag, attributes = {}, text = "") {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [name, value] of Object.entries(attributes)) node.setAttribute(name, value);
  node.textContent = text;
  return parent.appendChild(node);
}

function eventLink(quake) {
  return quake.url.startsWith(USGS) ? el("a", { href: quake.url }, quake.place) : quake.place;
}

// columns: [heading, row => cell, isNumber]
function fillTable(target, columns, rows) {
  const classes = (isNumber) => (isNumber ? { class: "n" } : {});
  target.replaceChildren(
    el(
      "table",
      {},
      el("thead", {}, el("tr", {}, ...columns.map(([heading, , n]) => el("th", { scope: "col", ...classes(n) }, heading)))),
      el("tbody", {}, ...rows.map((row) => el("tr", {}, ...columns.map(([, cell, n]) => el("td", classes(n), cell(row)))))),
    ),
  );
}

function showTooltip(tooltip, x, y, title, lines) {
  tooltip.replaceChildren(el("strong", {}, title), ...lines.map((line) => el("span", {}, line)));
  tooltip.hidden = false;
  const box = tooltip.parentElement;
  const left = Math.min(Math.max(x - tooltip.offsetWidth / 2, 0), box.clientWidth - tooltip.offsetWidth);
  const above = y - tooltip.offsetHeight - 16;
  tooltip.style.transform = `translate(${left}px, ${above > 0 ? above : y + 16}px)`;
}

// ---------------------------------------------------------------- the answer

function drawAnswer({ kpis, quakes, sites, window_days: days, as_of_utc: asOf, closest_quake: closest, last_exposure: last, history }) {
  const { suppliers_exposed: suppliers, plants_exposed: plants } = kpis;
  const quiet = suppliers + plants === 0;
  const who = [suppliers && count(suppliers, "supplier"), plants && count(plants, "plant")].filter(Boolean).join(" and ");
  $("answer").textContent = quiet
    ? `A quiet week to ${day(asOf)}: no supplier or plant was inside the radius of an M4.5+ earthquake.`
    : `In the ${days} days to ${day(asOf)}, ${who} ${suppliers + plants > 1 ? "were" : "was"} inside the exposure radius of an M4.5+ earthquake.`;
  const siteOf = (near) => {
    const site = sites.find((s) => s.site_id === near.site_id);
    return `the ${site.site_type} in ${site.city}, ${site.country}`;
  };
  if (suppliers) {
    $("hero-label").textContent = "Annual spend exposed (synthetic)";
    $("hero").textContent = usd(kpis.spend_exposed_usd_synthetic);
    $("hero-note").textContent = `${((100 * kpis.spend_exposed_usd_synthetic) / kpis.spend_total_usd_synthetic).toFixed(1)}% of ${usd(kpis.spend_total_usd_synthetic)}`;
  } else {
    // Only suppliers have spend. A large "$0" looks like a broken page, so show how close a quake came instead.
    let near = closest;
    if (plants) {
      const plant = sites.filter((s) => s.exposed).sort((a, b) => a.min_distance_km - b.min_distance_km)[0];
      near = { ...quakes.find((q) => q.event_id === plant.nearest_event_id), site_id: plant.site_id, distance_km: plant.min_distance_km };
    }
    const size = `M${near.magnitude.toFixed(1)}`;
    $("hero-label").textContent = plants ? "Closest quake to an exposed plant" : "Closest quake to a site";
    $("hero").textContent = `${near.distance_km} km`;
    $("hero-note").replaceChildren(`From an ${size}, `, eventLink(near), `, to ${siteOf(near)}. An ${size} counts when it is closer than ${near.radius_km} km.`);
  }
  if (quiet) {
    const context = [];
    if (last) context.push(`The last exposure was on ${day(last.time_utc)} ${last.time_utc.slice(0, 4)}, when ${siteOf(last)}, was ${last.distance_km} km from an M${last.magnitude.toFixed(1)}.`);
    if (history.weeks >= 52) context.push(`With today's sites, ${whole(history.quiet_weeks)} of the ${whole(history.weeks)} full weeks since ${history.first_week.slice(0, 4)} ${history.quiet_weeks === 1 ? "was" : "were"} this quiet.`);
    $("context").textContent = context.join(" ");
    $("context").hidden = context.length === 0;
  }
  $("suppliers").textContent = whole(suppliers);
  $("suppliers-total").textContent = `of ${kpis.suppliers_total}`;
  $("plants").textContent = whole(plants);
  $("plants-total").textContent = `of ${kpis.plants_total}`;
  $("quakes").textContent = whole(kpis.quakes);
  $("as-of").textContent = `Data as of ${moment(asOf)}. Rebuilt once a day.`;
  const hours = (Date.now() - utc(asOf)) / 36e5;
  if (hours > STALE_HOURS) problem(`This data is ${Math.floor(hours / 24)} days old. The daily refresh has stopped.`);
}

// ---------------------------------------------------------------- the map

// Same units as land.txt: hundredths of a degree on a Mercator projection.
const mapX = (lon) => ((((lon - SEAM) % 360) + 360) % 360) * 100 + SEAM * 100;
const mapY = (lat) => (-Math.log(Math.tan(Math.PI / 4 + (lat * Math.PI) / 360)) * 18000) / Math.PI;
const WORLD = { x: SEAM * 100, y: mapY(NORTH), w: 36000, h: mapY(SOUTH) - mapY(NORTH) };
const onMap = (point) => point.latitude < NORTH && point.latitude > SOUTH;

// The set of points at a given great-circle distance. On this projection it is nearly a circle.
function radiusPath({ latitude, longitude, radius_km: km }) {
  const lat = (latitude * Math.PI) / 180;
  const arc = km / EARTH_KM;
  const points = [];
  for (let bearing = 0; bearing < 2 * Math.PI; bearing += Math.PI / 36) {
    const edge = Math.asin(Math.sin(lat) * Math.cos(arc) + Math.cos(lat) * Math.sin(arc) * Math.cos(bearing));
    const turn = Math.atan2(Math.sin(bearing) * Math.sin(arc) * Math.cos(lat), Math.cos(arc) - Math.sin(lat) * Math.sin(edge));
    points.push(`${(mapX(longitude) + (turn * 18000) / Math.PI).toFixed(1)} ${mapY((edge * 180) / Math.PI).toFixed(1)}`);
  }
  return `M${points.join("L")}Z`;
}

function drawMap({ quakes, sites }, land) {
  const svg = $("map");
  const tooltip = $("map-tooltip");
  const quakeById = new Map(quakes.map((quake) => [quake.event_id, quake]));
  svg.style.aspectRatio = `${WORLD.w} / ${WORLD.h}`;

  // Land first, circles on top. A copy on each side fills in what the edge of the map cuts off.
  for (const [layer, paths] of [["land", [land]], ["radius", quakes.filter(onMap).map(radiusPath)]]) {
    const group = draw(svg, "g", { id: layer });
    for (const d of paths) draw(group, "path", { class: layer, d });
    for (const x of [-36000, 36000]) draw(svg, "use", { href: `#${layer}`, x });
  }
  const link = draw(svg, "g");

  // Later points cover earlier ones: quakes, suppliers, plants, then whatever is exposed.
  const drawOrder = (site) => (site.exposed ? 2 : site.site_type === "plant" ? 1 : 0);
  const points = [
    ...quakes.toReversed().map((quake) => ({
      ...quake,
      kind: "quake",
      title: `M${quake.magnitude.toFixed(1)}`,
      lines: [quake.place, `${moment(quake.time_utc)}, depth ${depthOf(quake)}`, `${quake.radius_km} km radius, ${count(quake.sites_exposed, "site")} inside`],
    })),
    ...sites.toSorted((a, b) => drawOrder(a) - drawOrder(b)).map((site) => ({
      ...site,
      kind: site.site_type,
      title: site.name,
      lines: [
        `${site.site_type === "plant" ? "Plant" : "Supplier"} in ${site.city}, ${site.country}`,
        site.exposed ? `Exposed: ${site.min_distance_km} km from an M${quakeById.get(site.nearest_event_id).magnitude.toFixed(1)}` : "Not exposed",
        ...(site.spend_usd_synthetic === null ? [] : [`${usd(site.spend_usd_synthetic)} a year (synthetic)`]),
      ],
    })),
  ].filter(onMap);
  for (const point of points) {
    point.x = mapX(point.longitude);
    point.y = mapY(point.latitude);
    point.node = draw(svg, "g", { class: `dot ${point.kind}${point.exposed ? " exposed" : ""}` });
    for (const layer of point.exposed ? ["halo", "ring", "mark"] : ["ring", "mark"]) {
      draw(point.node, "path", { class: layer, d: `M${point.x} ${point.y}h1` });
    }
  }

  const labels = draw(svg, "g");

  let view = WORLD;
  let active = null;
  const toScreen = (point) => [((point.x - view.x) * svg.clientWidth) / view.w, ((point.y - view.y) * svg.clientWidth) / view.w];

  function activate(point) {
    active?.node.classList.remove("on");
    active = point;
    tooltip.hidden = !point;
    if (!point) return;
    point.node.classList.add("on");
    showTooltip(tooltip, ...toScreen(point), point.title, point.lines);
  }

  function setView({ x, y, w }) {
    const width = Math.min(Math.max(w, 1200), WORLD.w);
    const height = (width * WORLD.h) / WORLD.w;
    view = {
      x: Math.min(Math.max(x, WORLD.x), WORLD.x + WORLD.w - width),
      y: Math.min(Math.max(y, WORLD.y), WORLD.y + WORLD.h - height),
      w: width,
    };
    svg.setAttribute("viewBox", `${view.x} ${view.y} ${width} ${height}`);
    svg.style.setProperty("--px", width / svg.clientWidth);
    for (const group of [link, labels]) group.style.display = width > 6000 ? "none" : ""; // too far out to read
    activate(null);
  }

  function glideTo(target) {
    const from = view;
    const start = performance.now();
    const duration = matchMedia("(prefers-reduced-motion: reduce)").matches ? 1 : 500;
    requestAnimationFrame(function step(now) {
      const t = Math.min(Math.max(now - start, 0) / duration, 1);
      const eased = 1 - (1 - t) ** 3;
      setView({ x: from.x + (target.x - from.x) * eased, y: from.y + (target.y - from.y) * eased, w: from.w + (target.w - from.w) * eased });
      if (t < 1) requestAnimationFrame(step);
    });
  }

  function centreOn(x, y, w) {
    glideTo({ x: x - w / 2, y: y - (w * WORLD.h) / WORLD.w / 2, w });
  }

  function zoom(factor) {
    const w = Math.min(Math.max(view.w * factor, 1200), WORLD.w);
    centreOn(view.x + view.w / 2, view.y + (view.w * WORLD.h) / WORLD.w / 2, w);
  }

  // Zoom to one exposed site and its nearest quake, with the distance between them.
  function focusOn(site) {
    const quake = quakeById.get(site.nearest_event_id);
    const [x1, y1, x2, y2] = [mapX(site.longitude), mapY(site.latitude), mapX(quake.longitude), mapY(quake.latitude)];
    link.replaceChildren();
    labels.replaceChildren();
    draw(link, "line", { class: "link", x1, y1, x2, y2 });
    const [siteAnchor, quakeAnchor] = x1 < x2 ? ["end", "start"] : ["start", "end"];
    const label = (x, y, anchor, text) => draw(labels, "text", { class: "label", x, y, dx: anchor === "end" ? "-1em" : "1em", dy: "0.35em", "text-anchor": anchor }, text);
    label(x1, y1, siteAnchor, site.city);
    label(x2, y2, quakeAnchor, `M${quake.magnitude.toFixed(1)}, ${site.min_distance_km} km away`);
    svg.scrollIntoView({ block: "center" });
    centreOn((x1 + x2) / 2, (y1 + y2) / 2, Math.max(1500, quake.radius_km * 9));
  }

  function nearest(event) {
    const box = svg.getBoundingClientRect();
    let best = null;
    let bestDistance = 24;
    for (const point of points) {
      const [x, y] = toScreen(point);
      const distance = Math.hypot(x - (event.clientX - box.left), y - (event.clientY - box.top));
      if (distance <= bestDistance) [best, bestDistance] = [point, distance];
    }
    return best;
  }

  let drag = null;
  svg.addEventListener("pointerdown", (event) => {
    drag = { x: event.clientX, y: event.clientY, view };
    svg.setPointerCapture(event.pointerId);
  });
  svg.addEventListener("pointermove", (event) => {
    if (!drag) return activate(nearest(event));
    const perPixel = drag.view.w / svg.clientWidth;
    setView({ x: drag.view.x - (event.clientX - drag.x) * perPixel, y: drag.view.y - (event.clientY - drag.y) * perPixel, w: drag.view.w });
  });
  for (const type of ["pointerup", "pointercancel"]) svg.addEventListener(type, () => (drag = null));
  svg.addEventListener("click", (event) => activate(nearest(event)));
  svg.addEventListener("pointerleave", () => activate(null));
  svg.addEventListener("blur", () => activate(null));
  svg.addEventListener("keydown", (event) => {
    const step = { ArrowRight: -1, ArrowDown: -1, ArrowLeft: 1, ArrowUp: 1 }[event.key];
    if (!step) return;
    event.preventDefault();
    const visible = points.filter((p) => p.x >= view.x && p.x <= view.x + view.w && p.y >= view.y && p.y <= view.y + (view.w * WORLD.h) / WORLD.w);
    const next = visible.indexOf(active) + step;
    activate(visible.at(active ? next % visible.length : -1) ?? null);
  });
  $("zoom-in").addEventListener("click", () => zoom(0.5));
  $("zoom-out").addEventListener("click", () => zoom(2));
  $("zoom-world").addEventListener("click", () => glideTo(WORLD));
  new ResizeObserver(() => setView(view)).observe(svg);

  const outside = quakes.filter((quake) => !onMap(quake)).length;
  $("map-note").textContent = `Drag to move, use the buttons to zoom.${outside ? ` ${count(outside, "quake")} near the poles ${outside === 1 ? "is" : "are"} only in the table.` : ""}`;
  fillTable($("quake-table"), [
    ["Magnitude", (q) => q.magnitude.toFixed(1), true],
    ["Place", eventLink],
    ["Time (UTC)", (q) => moment(q.time_utc).replace(" UTC", ""), true],
    ["Depth", depthOf, true],
    ["Radius", (q) => `${q.radius_km} km`, true],
    ["Sites inside", (q) => whole(q.sites_exposed), true],
  ], quakes);
  return focusOn;
}

// ---------------------------------------------------------------- the sites

function drawSites({ quakes, sites, window_days: days }, focusOn) {
  const quakeById = new Map(quakes.map((quake) => [quake.event_id, quake]));
  const exposed = sites.filter((site) => site.exposed);
  const type = ["Type", (s) => (s.site_type === "plant" ? "Plant" : "Supplier")];
  const place = ["Location", (s) => `${s.city}, ${s.country}`];
  const spend = ["Annual spend (synthetic)", (s) => (s.spend_usd_synthetic === null ? "–" : usd(s.spend_usd_synthetic)), true];
  if (exposed.length === 0) {
    $("exposed-table").textContent = `No plant or supplier was inside an exposure radius in the past ${days} days.`;
  } else {
    fillTable($("exposed-table"), [
      ["Site", (s) => {
        const button = el("button", { type: "button", class: "text", title: "Show on the map" }, s.name);
        button.addEventListener("click", () => focusOn(s));
        return button;
      }],
      type,
      place,
      ["Nearest quake", (s) => eventLink(quakeById.get(s.nearest_event_id))],
      ["Distance", (s) => `${s.min_distance_km} km`, true],
      ["Strongest", (s) => `M${s.max_magnitude.toFixed(1)}`, true],
      ["Quakes", (s) => whole(s.quake_count), true],
      spend,
    ], exposed);
    $("exposed-hint").hidden = false;
  }
  fillTable($("site-table"), [["Site", (s) => s.name], type, place, ["Exposed", (s) => (s.exposed ? "Yes" : "No")], spend], sites);
}

// ---------------------------------------------------------------- the weekly bars

function tickStep(max) {
  const power = 10 ** Math.floor(Math.log10(max / 3));
  return [1, 2, 5, 10].map((n) => n * power).find((step) => max / step <= 4);
}

function drawWeekly(weekly) {
  const weeks = weekly.slice(-26);
  const svg = $("weekly");
  const tooltip = $("weekly-tooltip");
  const spendOf = (week) => week.spend_exposed_usd_synthetic;
  const highest = Math.max(...weeks.map(spendOf));
  const step = tickStep(highest || 1e6);
  const top = Math.max(Math.ceil(highest / step), 1) * step;

  function render() {
    const [width, height] = [svg.clientWidth, svg.clientHeight];
    const plot = { left: 44, right: width - 24, top: 24, bottom: height - 40 };
    const slot = (plot.right - plot.left) / weeks.length;
    const barWidth = Math.min(24, slot - 2);
    const y = (value) => plot.bottom - (value / top) * (plot.bottom - plot.top);
    svg.replaceChildren();
    for (let value = 0; value <= top; value += step) {
      draw(svg, "line", { class: value ? "gridline" : "baseline", x1: plot.left, x2: plot.right, y1: y(value), y2: y(value) });
      draw(svg, "text", { x: plot.left - 8, y: y(value) + 4, "text-anchor": "end" }, value ? `$${value / 1e6}M` : "$0");
    }
    const every = Math.ceil(52 / slot); // room for one "12 Oct" label
    weeks.forEach((week, i) => {
      const centre = plot.left + slot * (i + 0.5);
      const cap = y(spendOf(week));
      const round = Math.min(4, plot.bottom - cap);
      const name = `${day(week.week_start)}${week.in_progress ? " (so far)" : ""}`;
      const lines = [`Week of ${name}`, count(week.suppliers_exposed, "supplier") + " exposed", `${count(week.quakes, "quake")} worldwide`];
      const hit = draw(svg, "rect", { class: "hit", x: centre - slot / 2, y: plot.top, width: slot, height: plot.bottom - plot.top, tabindex: 0, role: "img", "aria-label": `${usd(spendOf(week))}. ${lines.join(", ")}` });
      if (spendOf(week)) {
        const [left, right] = [centre - barWidth / 2, centre + barWidth / 2];
        draw(svg, "path", { class: `bar${week.in_progress ? " open" : ""}`, d: `M${left} ${plot.bottom}V${cap + round}Q${left} ${cap} ${left + round} ${cap}H${right - round}Q${right} ${cap} ${right} ${cap + round}V${plot.bottom}Z` });
      }
      if (spendOf(week) === highest || week.in_progress) draw(svg, "text", { class: "value", x: centre, y: cap - 8, "text-anchor": "middle" }, usd(spendOf(week)));
      const fromEnd = weeks.length - 1 - i;
      if (fromEnd % every === 0) draw(svg, "text", { x: centre, y: plot.bottom + 18, "text-anchor": "middle" }, day(week.week_start));
      if (week.in_progress) draw(svg, "text", { x: centre, y: plot.bottom + 33, "text-anchor": "middle" }, "so far");
      for (const type of ["pointerenter", "focus"]) hit.addEventListener(type, () => showTooltip(tooltip, centre, cap, usd(spendOf(week)), lines));
      for (const type of ["pointerleave", "blur"]) hit.addEventListener(type, () => (tooltip.hidden = true));
    });
  }
  new ResizeObserver(render).observe(svg);

  fillTable($("weekly-table"), [
    ["Week of", (w) => `${day(w.week_start)} ${w.week_start.slice(0, 4)}${w.in_progress ? " (so far)" : ""}`],
    ["Spend exposed (synthetic)", (w) => usd(spendOf(w)), true],
    ["Suppliers exposed", (w) => whole(w.suppliers_exposed), true],
    ["Quakes worldwide", (w) => whole(w.quakes), true],
  ], weekly.toReversed());
}

// ---------------------------------------------------------------- the run

function drawRun({ pipeline: run, as_of_utc: asOf }) {
  const commit = run.git_sha === "local" ? "a local copy" : el("a", { href: `${REPO}/commit/${run.git_sha}` }, `commit ${run.git_sha}`);
  const steps = [
    ["Fetch", [`USGS feed saved as received: ${Math.round(run.raw_bytes_latest / 1024)} KB at ${moment(asOf)}. ${count(run.raw_files, "raw file")} kept.`]],
    ["Silver", [`${whole(run.silver_rows)} events in an Apache Iceberg table, one row per event, latest revision wins.`]],
    ["Gold", [`${run.dbt.models_built} dbt models on DuckDB. This run calculated ${whole(run.dbt.distances_calculated)} of the ${whole(run.distances)} distances between quakes and sites, only what was new or had changed. ${run.dbt.tests_passed} of ${run.dbt.tests_total} tests passed. ${run.dbt.elapsed_s} s.`]],
    ["Check", ["The run stops if the table is empty or its data is older than 26 hours."]],
    ["Publish", ["Built from ", commit, ` at ${moment(run.built_at_utc)}. Run ${run.run_id}.`]],
  ];
  $("steps").replaceChildren(...steps.map(([name, text]) => el("li", {}, el("strong", {}, name), el("span", {}, ...text))));
}

function problem(message) {
  $("problem").textContent = message;
  $("problem").hidden = false;
}

async function load(path, read) {
  const response = await fetch(path, { cache: "no-cache" });
  if (!response.ok) throw new Error(`${path} answered ${response.status}`);
  return response[read]();
}

(async () => {
  try {
    const [data, land] = await Promise.all([load("data/dashboard.json", "json"), load("land.txt", "text")]);
    drawAnswer(data);
    $("report").hidden = false; // the charts measure their own width, so show them first
    drawSites(data, drawMap(data, land));
    drawWeekly(data.weekly);
    drawRun(data);
    document.documentElement.dataset.ready = "true"; // the refresh workflow waits for this before it publishes
  } catch (error) {
    problem(`The data could not be drawn: ${error.message}`);
    throw error;
  }
})();
