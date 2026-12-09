"""
EcoRoute — Smart Waste Collection Route & Bin Fill-Level Tracker
Single-File Edition (Python + SQLite SQL + HTML + CSS + JS)

Run:
    python single_file_app.py
Then open:
    http://127.0.0.1:8000
"""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse
import json
import math
import os
import random
import sqlite3

DB_PATH = Path(__file__).resolve().parent / "waste_tracker_single.db"
GRID_TO_KM = 0.12  # 100x100 grid = 12 km x 12 km city zone

SCHEMA_SQL = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS bins (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    bin_code TEXT NOT NULL UNIQUE,
    zone TEXT NOT NULL,
    waste_type TEXT NOT NULL CHECK (waste_type IN ('General', 'Recyclable', 'Organic', 'E-Waste')),
    x REAL NOT NULL CHECK (x >= 0 AND x <= 100),
    y REAL NOT NULL CHECK (y >= 0 AND y <= 100),
    fill_level INTEGER NOT NULL DEFAULT 0 CHECK (fill_level >= 0 AND fill_level <= 100),
    capacity_liters INTEGER NOT NULL DEFAULT 240 CHECK (capacity_liters > 0),
    battery_pct INTEGER NOT NULL DEFAULT 100 CHECK (battery_pct >= 0 AND battery_pct <= 100),
    temperature_c REAL NOT NULL DEFAULT 24.0,
    last_updated TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS trucks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    truck_code TEXT NOT NULL UNIQUE,
    driver_name TEXT NOT NULL,
    capacity_liters INTEGER NOT NULL DEFAULT 3000,
    depot_x REAL NOT NULL DEFAULT 50.0,
    depot_y REAL NOT NULL DEFAULT 50.0
);

CREATE TABLE IF NOT EXISTS routes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    truck_id INTEGER NOT NULL,
    threshold_pct INTEGER NOT NULL DEFAULT 70,
    total_distance_km REAL NOT NULL,
    baseline_distance_km REAL NOT NULL,
    distance_saved_pct REAL NOT NULL,
    estimated_volume_liters INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'PLANNED' CHECK (status IN ('PLANNED', 'COMPLETED')),
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    completed_at TEXT,
    FOREIGN KEY (truck_id) REFERENCES trucks(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS route_stops (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    route_id INTEGER NOT NULL,
    bin_id INTEGER NOT NULL,
    stop_order INTEGER NOT NULL,
    fill_at_plan INTEGER NOT NULL,
    FOREIGN KEY (route_id) REFERENCES routes(id) ON DELETE CASCADE,
    FOREIGN KEY (bin_id) REFERENCES bins(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS collection_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    route_id INTEGER,
    truck_code TEXT NOT NULL,
    bins_collected INTEGER NOT NULL,
    total_volume_liters INTEGER NOT NULL,
    distance_km REAL NOT NULL,
    collected_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    FOREIGN KEY (route_id) REFERENCES routes(id) ON DELETE SET NULL
);
"""

SEED_SQL = """
INSERT OR IGNORE INTO trucks (truck_code, driver_name, capacity_liters, depot_x, depot_y) VALUES
    ('TRK-01', 'Aarav Mehta', 2400, 50.0, 50.0),
    ('TRK-02', 'Priya Nair',  3200, 50.0, 50.0),
    ('TRK-03', 'Vikram Rao',  1800, 50.0, 50.0);

INSERT OR IGNORE INTO bins (bin_code, zone, waste_type, x, y, fill_level, capacity_liters, battery_pct, temperature_c) VALUES
    ('BIN-101', 'North Market',    'General',    18.0, 20.0, 92, 240, 88, 29.4),
    ('BIN-102', 'North Market',    'Organic',    28.0, 14.0, 84, 240, 91, 31.2),
    ('BIN-103', 'Tech Park',       'Recyclable', 74.0, 18.0, 78, 360, 95, 25.0),
    ('BIN-104', 'Tech Park',       'General',    86.0, 26.0, 42, 240, 76, 24.5),
    ('BIN-105', 'Central Plaza',   'General',    46.0, 34.0, 88, 360, 82, 27.8),
    ('BIN-106', 'Central Plaza',   'Recyclable', 56.0, 40.0, 35, 240, 97, 23.9),
    ('BIN-107', 'Harbor District', 'Organic',    14.0, 72.0, 95, 240, 64, 33.1),
    ('BIN-108', 'Harbor District', 'General',    25.0, 84.0, 66, 240, 89, 26.4),
    ('BIN-109', 'University Ave',  'Recyclable', 66.0, 76.0, 73, 360, 93, 24.1),
    ('BIN-110', 'University Ave',  'E-Waste',    82.0, 82.0, 28, 120, 99, 22.8),
    ('BIN-111', 'Old Town',        'Organic',    38.0, 66.0, 81, 240, 72, 30.5),
    ('BIN-112', 'East Industrial', 'General',    90.0, 56.0, 54, 360, 85, 26.0);
"""

HTML_PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>EcoRoute | Smart Waste Collection &amp; Bin Fill-Level Tracker</title>
<style>
  :root {
    --bg: #0b111b; --surface: #121b2b; --surface-alt: #182338; --border: #25344f;
    --text: #e8eef7; --muted: #8fa3bf; --primary: #10b981; --primary-hover: #059669;
    --warning: #f59e0b; --danger: #ef4444; --accent: #38bdf8; --radius: 12px;
  }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body {
    font-family: "Inter", "Segoe UI", system-ui, sans-serif;
    background: radial-gradient(circle at top right, #132238 0%, var(--bg) 55%);
    color: var(--text); min-height: 100vh; line-height: 1.45;
  }
  .topbar {
    display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 1rem;
    padding: 0.9rem 1.5rem; background: rgba(18, 27, 43, 0.92);
    border-bottom: 1px solid var(--border); position: sticky; top: 0; z-index: 20;
  }
  .brand { display: flex; align-items: center; gap: 0.8rem; }
  .brand-icon {
    width: 40px; height: 40px; border-radius: 10px; display: grid; place-items: center;
    background: rgba(16, 185, 129, 0.16); border: 1px solid rgba(16, 185, 129, 0.4); font-size: 1.25rem;
  }
  .brand h1 { font-size: 1.15rem; font-weight: 700; }
  .subtitle { font-size: 0.78rem; color: var(--muted); }
  .actions { display: flex; align-items: center; gap: 0.6rem; flex-wrap: wrap; }
  .container { max-width: 1380px; margin: 0 auto; padding: 1.2rem; display: flex; flex-direction: column; gap: 1.1rem; }
  .btn {
    border: 1px solid transparent; border-radius: 8px; padding: 0.5rem 0.9rem;
    font-size: 0.85rem; font-weight: 600; cursor: pointer; transition: 0.15s;
  }
  .btn-primary { background: var(--primary); color: #042117; }
  .btn-primary:hover { background: var(--primary-hover); color: #fff; }
  .btn-secondary { background: var(--surface-alt); color: var(--text); border-color: var(--border); }
  .btn-secondary:hover { border-color: var(--accent); }
  .btn-danger { background: rgba(239,68,68,0.15); color: #fca5a5; border-color: rgba(239,68,68,0.35); }
  .btn-danger:hover { background: var(--danger); color: #fff; }
  .btn-sm { padding: 0.3rem 0.6rem; font-size: 0.76rem; }
  .full { width: 100%; }
  .toggle-pill {
    display: inline-flex; align-items: center; gap: 0.4rem; background: var(--surface-alt);
    border: 1px solid var(--border); border-radius: 8px; padding: 0.45rem 0.75rem; font-size: 0.84rem; cursor: pointer;
  }
  .kpi-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 0.9rem; }
  .kpi-card {
    background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius);
    padding: 0.9rem 1.1rem; display: flex; flex-direction: column; gap: 0.2rem;
  }
  .kpi-danger { border-left: 3px solid var(--danger); }
  .kpi-success { border-left: 3px solid var(--primary); }
  .kpi-label { font-size: 0.74rem; color: var(--muted); text-transform: uppercase; }
  .kpi-value { font-size: 1.65rem; font-weight: 700; }
  .muted { color: var(--muted); font-size: 0.78rem; }
  .workspace { display: grid; grid-template-columns: 1.6fr 1fr; gap: 1.1rem; }
  .bottom { display: grid; grid-template-columns: 1.35fr 1fr; gap: 1.1rem; }
  @media (max-width: 1000px) { .workspace, .bottom { grid-template-columns: 1fr; } }
  .card {
    background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius);
    padding: 1rem; display: flex; flex-direction: column; gap: 0.85rem;
  }
  .card-header { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 0.6rem; }
  .card-header h2 { font-size: 1rem; }
  .legend { display: flex; gap: 0.75rem; font-size: 0.76rem; color: var(--muted); flex-wrap: wrap; }
  .dot { width: 9px; height: 9px; border-radius: 50%; display: inline-block; margin-right: 4px; }
  .canvas-wrap { position: relative; border: 1px solid var(--border); border-radius: 10px; overflow: hidden; background: #09101a; }
  #city-map { width: 100%; height: auto; display: block; cursor: pointer; }
  .tooltip {
    position: absolute; pointer-events: none; background: rgba(11,17,27,0.95);
    border: 1px solid var(--border); border-radius: 8px; padding: 0.45rem 0.65rem; font-size: 0.76rem; z-index: 10;
  }
  .inspector {
    display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 0.7rem;
    padding: 0.7rem 0.9rem; background: var(--surface-alt); border: 1px solid var(--border); border-radius: 10px;
  }
  .form-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 0.65rem; }
  .field { display: flex; flex-direction: column; gap: 0.25rem; }
  .field label { font-size: 0.76rem; color: var(--muted); }
  input, select {
    background: var(--surface-alt); color: var(--text); border: 1px solid var(--border);
    border-radius: 8px; padding: 0.45rem 0.6rem; font-size: 0.84rem;
  }
  .route-metrics { display: grid; grid-template-columns: repeat(3, 1fr); gap: 0.5rem; }
  .metric-box { background: var(--surface-alt); border: 1px solid var(--border); border-radius: 8px; padding: 0.55rem; text-align: center; }
  .metric-box span { display: block; font-size: 0.7rem; color: var(--muted); }
  .metric-box strong { color: var(--accent); font-size: 0.95rem; }
  .stop-list { list-style: none; display: flex; flex-direction: column; gap: 0.4rem; max-height: 210px; overflow-y: auto; }
  .stop-item {
    display: flex; justify-content: space-between; align-items: center; padding: 0.42rem 0.6rem;
    background: var(--surface-alt); border-radius: 8px; font-size: 0.8rem;
  }
  .stop-num {
    width: 20px; height: 20px; border-radius: 50%; background: var(--accent); color: #061826;
    font-weight: 700; font-size: 0.72rem; display: inline-grid; place-items: center; margin-right: 0.4rem;
  }
  .table-scroll { overflow: auto; max-height: 320px; }
  table { width: 100%; border-collapse: collapse; font-size: 0.82rem; }
  th, td { padding: 0.55rem 0.5rem; text-align: left; border-bottom: 1px solid var(--border); white-space: nowrap; }
  th { color: var(--muted); font-size: 0.72rem; text-transform: uppercase; position: sticky; top: 0; background: var(--surface); }
  .progress-wrap { display: flex; align-items: center; gap: 0.45rem; min-width: 120px; }
  .progress-bar { flex: 1; height: 7px; background: #0b111b; border-radius: 999px; overflow: hidden; border: 1px solid var(--border); }
  .progress-fill { height: 100%; }
  .badge { padding: 0.15rem 0.5rem; border-radius: 999px; font-size: 0.72rem; background: var(--surface-alt); border: 1px solid var(--border); }
  .modal { position: fixed; inset: 0; z-index: 50; display: grid; place-items: center; background: rgba(5,9,15,0.75); padding: 1rem; }
  .modal-panel { background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius); width: 100%; max-width: 440px; padding: 1.15rem; }
  .toast { position: fixed; bottom: 1rem; right: 1rem; background: var(--surface-alt); border: 1px solid var(--primary); padding: 0.65rem 0.95rem; border-radius: 10px; font-size: 0.84rem; z-index: 60; }
  .hidden { display: none !important; }
</style>
</head>
<body>
<header class="topbar">
  <div class="brand">
    <div class="brand-icon">♻️</div>
    <div>
      <h1>EcoRoute</h1>
      <p class="subtitle">Smart Waste Collection Route &amp; Bin Fill-Level Tracker</p>
    </div>
  </div>
  <div class="actions">
    <button id="btn-sim" class="btn btn-secondary">⚡ Simulate IoT Tick</button>
    <label class="toggle-pill"><input type="checkbox" id="toggle-auto" /> Auto-Sim</label>
    <button id="btn-add-open" class="btn btn-primary">+ Add Smart Bin</button>
  </div>
</header>

<main class="container">
  <section class="kpi-grid">
    <div class="kpi-card"><span class="kpi-label">Total Smart Bins</span><strong class="kpi-value" id="kpi-total">0</strong><span class="muted">Active IoT nodes</span></div>
    <div class="kpi-card kpi-danger"><span class="kpi-label">Critical Bins (&ge;80%)</span><strong class="kpi-value" id="kpi-crit">0</strong><span class="muted" id="kpi-warn">0 warning</span></div>
    <div class="kpi-card"><span class="kpi-label">Average Fill Level</span><strong class="kpi-value" id="kpi-avg">0%</strong><span class="muted">City-wide capacity</span></div>
    <div class="kpi-card kpi-success"><span class="kpi-label">Avg Distance Saved</span><strong class="kpi-value" id="kpi-saved">0%</strong><span class="muted" id="kpi-vol">0 L collected</span></div>
  </section>

  <section class="workspace">
    <div class="card">
      <div class="card-header">
        <div><h2>Live City Sensor &amp; Route Map</h2><p class="muted">Click any bin to inspect or adjust fill level</p></div>
        <div class="legend">
          <span><i class="dot" style="background:#10b981"></i>&lt;50%</span>
          <span><i class="dot" style="background:#f59e0b"></i>50–79%</span>
          <span><i class="dot" style="background:#ef4444"></i>&ge;80%</span>
          <span><i class="dot" style="background:#38bdf8;border-radius:2px"></i>Depot</span>
        </div>
      </div>
      <div class="canvas-wrap">
        <canvas id="city-map" width="760" height="480"></canvas>
        <div id="map-tooltip" class="tooltip hidden"></div>
      </div>
      <div id="inspector" class="inspector hidden">
        <div><strong id="insp-code"></strong> <span class="badge" id="insp-zone"></span> <span class="muted" id="insp-meta"></span></div>
        <div class="actions">
          <label class="muted">Fill: <strong id="insp-val">0%</strong></label>
          <input type="range" id="insp-slider" min="0" max="100" value="0" />
          <button id="insp-save" class="btn btn-sm btn-primary">Update</button>
          <button id="insp-empty" class="btn btn-sm btn-secondary">Empty</button>
        </div>
      </div>
    </div>

    <div class="card">
      <div class="card-header"><h2>Route Optimizer</h2><span class="badge" style="color:var(--accent)">2-Opt + Capacity</span></div>
      <form id="opt-form" class="form-grid">
        <div class="field"><label>Truck</label><select id="sel-truck"></select></div>
        <div class="field"><label>Min Fill (%)</label><input type="number" id="inp-thresh" min="10" max="95" value="70" /></div>
        <button type="submit" class="btn btn-primary full" style="grid-column:1/-1">🧭 Compute Optimal Route</button>
      </form>
      <div id="route-box"><p class="muted" style="text-align:center;padding:1rem;border:1px dashed var(--border);border-radius:8px;">No active route. Click <strong>Compute Optimal Route</strong>.</p></div>
    </div>
  </section>

  <section class="bottom">
    <div class="card">
      <div class="card-header">
        <h2>Bin Fill-Level Monitor</h2>
        <div class="actions">
          <input type="search" id="search-bins" placeholder="Search code or zone..." />
          <select id="filter-status">
            <option value="all">All</option><option value="critical">Critical (&ge;80%)</option>
            <option value="warning">Warning (50–79%)</option><option value="normal">Normal (&lt;50%)</option>
          </select>
        </div>
      </div>
      <div class="table-scroll">
        <table>
          <thead><tr><th>Bin</th><th>Zone</th><th>Type</th><th>Fill</th><th>Health</th><th>Action</th></tr></thead>
          <tbody id="bins-tbody"></tbody>
        </table>
      </div>
    </div>

    <div class="card">
      <div class="card-header"><h2>Collection History</h2><span class="muted">SQLite Log</span></div>
      <div class="table-scroll">
        <table>
          <thead><tr><th>Time</th><th>Truck</th><th>Bins</th><th>Volume</th><th>Dist</th></tr></thead>
          <tbody id="logs-tbody"></tbody>
        </table>
      </div>
    </div>
  </section>
</main>

<div id="add-modal" class="modal hidden">
  <div class="modal-panel">
    <div class="card-header" style="margin-bottom:0.8rem"><h3>Register Smart Bin</h3><button id="btn-add-close" class="btn btn-sm btn-secondary">&times;</button></div>
    <form id="add-form" style="display:flex;flex-direction:column;gap:0.7rem">
      <div class="form-grid">
        <div class="field"><label>Bin Code</label><input id="new-code" placeholder="BIN-113" required /></div>
        <div class="field"><label>Zone</label><input id="new-zone" placeholder="Central Plaza" required /></div>
        <div class="field"><label>Waste Type</label>
          <select id="new-type"><option>General</option><option>Recyclable</option><option>Organic</option><option>E-Waste</option></select>
        </div>
        <div class="field"><label>Capacity (L)</label><input id="new-cap" type="number" value="240" min="60" max="1200" required /></div>
        <div class="field"><label>Grid X (2-98)</label><input id="new-x" type="number" value="60" min="2" max="98" step="0.5" required /></div>
        <div class="field"><label>Grid Y (2-98)</label><input id="new-y" type="number" value="35" min="2" max="98" step="0.5" required /></div>
      </div>
      <div class="field"><label>Initial Fill (%)</label><input id="new-fill" type="number" value="45" min="0" max="100" required /></div>
      <div class="actions" style="justify-content:flex-end">
        <button type="button" id="btn-add-cancel" class="btn btn-secondary">Cancel</button>
        <button type="submit" class="btn btn-primary">Save Bin</button>
      </div>
    </form>
  </div>
</div>

<div id="toast" class="toast hidden"></div>

<script>
const state = { bins: [], trucks: [], activeRoute: null, logs: [], stats: {}, selectedId: null, timer: null, truckPos: null, busy: false };
const $ = (id) => document.getElementById(id);
const ctx = $("city-map").getContext("2d");

const esc = (s) => String(s).replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;").replace(/"/g,"&quot;").replace(/'/g,"&#39;");
const colorFor = (f) => f >= 80 ? "#ef4444" : f >= 50 ? "#f59e0b" : "#10b981";
const toast = (msg, err=false) => {
  const t = $("toast"); t.textContent = msg; t.style.borderColor = err ? "var(--danger)" : "var(--primary)";
  t.classList.remove("hidden"); clearTimeout(toast._t); toast._t = setTimeout(() => t.classList.add("hidden"), 3000);
};
async function api(url, opts={}) {
  const res = await fetch(url, { headers: {"Content-Type":"application/json"}, ...opts });
  const data = await res.json();
  if (!res.ok) throw new Error(data.error || "Request failed");
  return data;
}
function apply(d) {
  state.bins = d.bins || []; state.trucks = d.trucks || [];
  state.activeRoute = d.active_route || null; state.logs = d.logs || []; state.stats = d.stats || {};
  render();
}
function toCanvas(x, y) {
  const pad = 28, w = $("city-map").width - pad*2, h = $("city-map").height - pad*2;
  return { cx: pad + (x/100)*w, cy: pad + (y/100)*h };
}
function drawMap() {
  const c = $("city-map"); ctx.clearRect(0, 0, c.width, c.height);
  ctx.strokeStyle = "rgba(56,189,248,0.08)"; ctx.lineWidth = 1;
  for (let i=0; i<=10; i++) {
    let a = toCanvas(i*10,0), b = toCanvas(i*10,100); ctx.beginPath(); ctx.moveTo(a.cx,a.cy); ctx.lineTo(b.cx,b.cy); ctx.stroke();
    let p = toCanvas(0,i*10), q = toCanvas(100,i*10); ctx.beginPath(); ctx.moveTo(p.cx,p.cy); ctx.lineTo(q.cx,q.cy); ctx.stroke();
  }
  const r = state.activeRoute;
  if (r && r.stops && r.stops.length) {
    const dep = toCanvas(r.depot_x, r.depot_y);
    ctx.save(); ctx.strokeStyle = "#38bdf8"; ctx.lineWidth = 3; ctx.setLineDash([8,6]);
    ctx.beginPath(); ctx.moveTo(dep.cx, dep.cy);
    r.stops.forEach(s => { const pt = toCanvas(s.x, s.y); ctx.lineTo(pt.cx, pt.cy); });
    ctx.lineTo(dep.cx, dep.cy); ctx.stroke(); ctx.restore();
  }
  const dep = toCanvas(50, 50);
  ctx.fillStyle = "#38bdf8"; ctx.fillRect(dep.cx-9, dep.cy-9, 18, 18);
  ctx.fillStyle = "#e8eef7"; ctx.font = "700 11px sans-serif"; ctx.textAlign = "center"; ctx.fillText("DEPOT", dep.cx, dep.cy+22);

  const stopMap = new Map((r && r.stops ? r.stops : []).map(s => [s.bin_id, s.stop_order]));
  state.bins.forEach(b => {
    const { cx, cy } = toCanvas(b.x, b.y);
    if (b.fill_level >= 80) { ctx.beginPath(); ctx.arc(cx, cy, 17, 0, Math.PI*2); ctx.fillStyle = "rgba(239,68,68,0.22)"; ctx.fill(); }
    if (b.id === state.selectedId) { ctx.beginPath(); ctx.arc(cx, cy, 18, 0, Math.PI*2); ctx.strokeStyle = "#fff"; ctx.lineWidth = 2; ctx.stroke(); }
    ctx.beginPath(); ctx.arc(cx, cy, 11, 0, Math.PI*2); ctx.fillStyle = colorFor(b.fill_level); ctx.fill();
    ctx.strokeStyle = "#0b111b"; ctx.lineWidth = 2; ctx.stroke();
    if (stopMap.has(b.id)) {
      ctx.beginPath(); ctx.arc(cx+10, cy-10, 8, 0, Math.PI*2); ctx.fillStyle = "#38bdf8"; ctx.fill();
      ctx.fillStyle = "#061826"; ctx.font = "700 10px sans-serif"; ctx.fillText(String(stopMap.get(b.id)), cx+10, cy-6.5);
    }
    ctx.fillStyle = "#e8eef7"; ctx.font = "600 10.5px sans-serif"; ctx.fillText(`${b.bin_code} (${b.fill_level}%)`, cx, cy+23);
  });
  if (state.truckPos) {
    const tp = toCanvas(state.truckPos.x, state.truckPos.y);
    ctx.font = "22px sans-serif"; ctx.fillText("🚛", tp.cx, tp.cy+7);
  }
}
function render() {
  const s = state.stats;
  $("kpi-total").textContent = s.total_bins ?? 0;
  $("kpi-crit").textContent = s.critical_bins ?? 0;
  $("kpi-warn").textContent = `${s.warning_bins ?? 0} warning (50–79%)`;
  $("kpi-avg").textContent = `${s.avg_fill ?? 0}%`;
  $("kpi-saved").textContent = `${s.avg_distance_saved_pct ?? 0}%`;
  $("kpi-vol").textContent = `${(s.total_collected_liters ?? 0).toLocaleString()} L collected`;

  const cur = $("sel-truck").value;
  $("sel-truck").innerHTML = state.trucks.map(t => `<option value="${t.id}">${esc(t.truck_code)} — ${esc(t.driver_name)} (${t.capacity_liters}L)</option>`).join("");
  if (cur && state.trucks.some(t => String(t.id) === cur)) $("sel-truck").value = cur;

  const r = state.activeRoute;
  if (!r) {
    $("route-box").innerHTML = `<p class="muted" style="text-align:center;padding:1rem;border:1px dashed var(--border);border-radius:8px;">No active route. Click <strong>Compute Optimal Route</strong>.</p>`;
  } else {
    $("route-box").innerHTML = `
      <div class="route-metrics">
        <div class="metric-box"><span>Optimal</span><strong>${r.total_distance_km} km</strong></div>
        <div class="metric-box"><span>Baseline</span><strong>${r.baseline_distance_km} km</strong></div>
        <div class="metric-box"><span>Saved</span><strong style="color:var(--primary)">${r.distance_saved_pct}%</strong></div>
      </div>
      <div class="muted" style="margin:0.5rem 0">${esc(r.truck_code)} &bull; Load ${r.estimated_volume_liters}/${r.truck_capacity} L</div>
      <ul class="stop-list">${r.stops.map(st => `<li class="stop-item"><div><span class="stop-num">${st.stop_order}</span><strong>${esc(st.bin_code)}</strong> (${esc(st.zone)})</div><span class="badge" style="color:${colorFor(st.fill_at_plan)}">${st.fill_at_plan}%</span></li>`).join("")}</ul>
      <button id="btn-dispatch" class="btn btn-primary full" style="margin-top:0.6rem" ${state.busy ? "disabled" : ""}>${state.busy ? "🚛 En Route..." : "🚛 Dispatch & Collect"}</button>`;
    $("btn-dispatch").onclick = () => dispatchRoute(r);
  }

  const q = $("search-bins").value.trim().toLowerCase(), fs = $("filter-status").value;
  $("bins-tbody").innerHTML = state.bins.filter(b => {
    if (q && !b.bin_code.toLowerCase().includes(q) && !b.zone.toLowerCase().includes(q)) return false;
    if (fs === "critical") return b.fill_level >= 80;
    if (fs === "warning") return b.fill_level >= 50 && b.fill_level < 80;
    if (fs === "normal") return b.fill_level < 50;
    return true;
  }).map(b => `<tr>
    <td><strong>${esc(b.bin_code)}</strong></td><td>${esc(b.zone)}</td><td><span class="badge">${esc(b.waste_type)}</span></td>
    <td><div class="progress-wrap"><div class="progress-bar"><div class="progress-fill" style="width:${b.fill_level}%;background:${colorFor(b.fill_level)}"></div></div><strong>${b.fill_level}%</strong></div></td>
    <td class="muted">🔋${b.battery_pct}% &bull; ${b.temperature_c}°C</td>
    <td><button class="btn btn-sm btn-secondary btn-insp" data-id="${b.id}">Inspect</button> <button class="btn btn-sm btn-danger btn-del" data-id="${b.id}" data-code="${esc(b.bin_code)}">Del</button></td>
  </tr>`).join("");

  $("logs-tbody").innerHTML = state.logs.length ? state.logs.map(l => `<tr><td class="muted">${esc(l.collected_at)}</td><td><strong>${esc(l.truck_code)}</strong></td><td>${l.bins_collected}</td><td>${l.total_volume_liters} L</td><td>${l.distance_km} km</td></tr>`).join("") : `<tr><td colspan="5" class="muted">No logs yet.</td></tr>`;

  const sel = state.bins.find(b => b.id === state.selectedId);
  if (!sel) $("inspector").classList.add("hidden");
  else {
    $("inspector").classList.remove("hidden");
    $("insp-code").textContent = sel.bin_code; $("insp-zone").textContent = sel.zone;
    $("insp-meta").textContent = `${sel.waste_type} • 🔋${sel.battery_pct}% • ${sel.temperature_c}°C`;
    $("insp-slider").value = sel.fill_level; $("insp-val").textContent = `${sel.fill_level}%`;
  }
  drawMap();
}
function binAt(cx, cy) {
  const rect = $("city-map").getBoundingClientRect();
  const mx = (cx - rect.left) * ($("city-map").width / rect.width);
  const my = (cy - rect.top) * ($("city-map").height / rect.height);
  return state.bins.find(b => { const p = toCanvas(b.x, b.y); return Math.hypot(mx - p.cx, my - p.cy) <= 15; });
}
$("city-map").onmousemove = (e) => {
  const b = binAt(e.clientX, e.clientY), tip = $("map-tooltip");
  if (!b) return tip.classList.add("hidden");
  const rect = $("city-map").getBoundingClientRect();
  tip.style.left = `${e.clientX - rect.left + 12}px`; tip.style.top = `${e.clientY - rect.top - 10}px`;
  tip.innerHTML = `<strong>${esc(b.bin_code)}</strong> (${esc(b.zone)})<br/>Fill: <strong>${b.fill_level}%</strong> &bull; ${esc(b.waste_type)}`;
  tip.classList.remove("hidden");
};
$("city-map").onmouseleave = () => $("map-tooltip").classList.add("hidden");
$("city-map").onclick = (e) => { const b = binAt(e.clientX, e.clientY); if (b) { state.selectedId = b.id; render(); } };
$("bins-tbody").onclick = async (e) => {
  const insp = e.target.closest(".btn-insp"), del = e.target.closest(".btn-del");
  if (insp) { state.selectedId = Number(insp.dataset.id); render(); }
  if (del && confirm(`Delete ${del.dataset.code}?`)) {
    try { const r = await api(`/api/bins/${del.dataset.id}`, {method:"DELETE"}); if (state.selectedId===Number(del.dataset.id)) state.selectedId=null; apply(r.dashboard); toast("Bin deleted"); }
    catch(err) { toast(err.message, true); }
  }
};
$("insp-slider").oninput = () => $("insp-val").textContent = `${$("insp-slider").value}%`;
const patchFill = async (v) => {
  if (!state.selectedId) return;
  try { const r = await api(`/api/bins/${state.selectedId}`, {method:"PATCH", body:JSON.stringify({fill_level:Number(v)})}); apply(r.dashboard); toast("Fill updated"); }
  catch(err) { toast(err.message, true); }
};
$("insp-save").onclick = () => patchFill($("insp-slider").value);
$("insp-empty").onclick = () => patchFill(0);
$("btn-sim").onclick = async () => { try { apply((await api("/api/simulate-tick",{method:"POST"})).dashboard); } catch(e){ toast(e.message, true); } };
$("toggle-auto").onchange = (e) => {
  if (e.target.checked) { state.timer = setInterval(() => !state.busy && $("btn-sim").click(), 5000); toast("Auto-Sim ON"); }
  else { clearInterval(state.timer); state.timer = null; toast("Auto-Sim OFF"); }
};
$("opt-form").onsubmit = async (e) => {
  e.preventDefault();
  try {
    const r = await api("/api/routes/optimize", {method:"POST", body:JSON.stringify({truck_id:Number($("sel-truck").value), threshold_pct:Number($("inp-thresh").value)})});
    apply(r.dashboard); toast("Optimal route computed");
  } catch(err) { toast(err.message, true); }
};
async function dispatchRoute(route) {
  if (state.busy || !route.stops.length) return;
  state.busy = true; render();
  const pts = [{x:route.depot_x, y:route.depot_y}, ...route.stops.map(s=>({x:s.x, y:s.y, id:s.bin_id})), {x:route.depot_x, y:route.depot_y}];
  for (let i=0; i<pts.length-1; i++) {
    for (let k=0; k<=16; k++) {
      const t = k/16; state.truckPos = { x: pts[i].x+(pts[i+1].x-pts[i].x)*t, y: pts[i].y+(pts[i+1].y-pts[i].y)*t };
      drawMap(); await new Promise(res => setTimeout(res, 20));
    }
    const b = pts[i+1].id && state.bins.find(x => x.id === pts[i+1].id);
    if (b) { b.fill_level = 0; drawMap(); }
  }
  state.truckPos = null;
  try { const r = await api(`/api/routes/${route.id}/dispatch`, {method:"POST"}); state.busy = false; apply(r.dashboard); toast("Route dispatched & logged!"); }
  catch(err) { state.busy = false; toast(err.message, true); }
}
$("search-bins").oninput = render; $("filter-status").onchange = render;
$("btn-add-open").onclick = () => $("add-modal").classList.remove("hidden");
$("btn-add-close").onclick = $("btn-add-cancel").onclick = () => $("add-modal").classList.add("hidden");
$("add-form").onsubmit = async (e) => {
  e.preventDefault();
  try {
    const r = await api("/api/bins", {method:"POST", body:JSON.stringify({
      bin_code:$("new-code").value, zone:$("new-zone").value, waste_type:$("new-type").value,
      capacity_liters:Number($("new-cap").value), x:Number($("new-x").value), y:Number($("new-y").value), fill_level:Number($("new-fill").value)
    })});
    apply(r.dashboard); $("add-form").reset(); $("add-modal").classList.add("hidden"); toast("Smart bin added");
  } catch(err) { toast(err.message, true); }
};
api("/api/dashboard").then(apply).catch(e => toast(e.message, true));
</script>
</body>
</html>
"""


def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_db() -> None:
    with get_conn() as conn:
        conn.executescript(SCHEMA_SQL)
        if conn.execute("SELECT COUNT(*) FROM bins").fetchone()[0] == 0:
            conn.executescript(SEED_SQL)
        conn.commit()


def dist_km(p1: tuple[float, float], p2: tuple[float, float]) -> float:
    return math.hypot(p1[0] - p2[0], p1[1] - p2[1]) * GRID_TO_KM


def tour_km(depot: tuple[float, float], stops: list[dict]) -> float:
    if not stops:
        return 0.0
    d = dist_km(depot, (stops[0]["x"], stops[0]["y"]))
    for i in range(len(stops) - 1):
        d += dist_km((stops[i]["x"], stops[i]["y"]), (stops[i + 1]["x"], stops[i + 1]["y"]))
    return d + dist_km((stops[-1]["x"], stops[-1]["y"]), depot)


def optimize_order(depot: tuple[float, float], stops: list[dict]) -> list[dict]:
    remaining, tour, cur = list(stops), [], depot
    while remaining:
        nxt = min(remaining, key=lambda b: dist_km(cur, (b["x"], b["y"])))
        tour.append(nxt)
        remaining.remove(nxt)
        cur = (nxt["x"], nxt["y"])

    improved = True
    best = tour_km(depot, tour)
    while improved and len(tour) > 2:
        improved = False
        for i in range(len(tour) - 1):
            for j in range(i + 1, len(tour)):
                cand = tour[:i] + list(reversed(tour[i : j + 1])) + tour[j + 1 :]
                cand_d = tour_km(depot, cand)
                if cand_d + 1e-6 < best:
                    tour, best, improved = cand, cand_d, True
                    break
            if improved:
                break
    return tour


def dashboard_data() -> dict:
    with get_conn() as conn:
        bins = [dict(r) for r in conn.execute("SELECT * FROM bins ORDER BY fill_level DESC, bin_code ASC")]
        trucks = [dict(r) for r in conn.execute("SELECT * FROM trucks ORDER BY id ASC")]
        logs = [dict(r) for r in conn.execute("SELECT * FROM collection_logs ORDER BY id DESC LIMIT 15")]
        ar = conn.execute(
            """
            SELECT r.*, t.truck_code, t.driver_name, t.capacity_liters AS truck_capacity, t.depot_x, t.depot_y
            FROM routes r JOIN trucks t ON t.id = r.truck_id
            WHERE r.status = 'PLANNED' ORDER BY r.id DESC LIMIT 1
            """
        ).fetchone()
        active_route = dict(ar) if ar else None
        if active_route:
            active_route["stops"] = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT rs.stop_order, rs.fill_at_plan, b.id AS bin_id, b.bin_code, b.zone, b.x, b.y
                    FROM route_stops rs JOIN bins b ON b.id = rs.bin_id
                    WHERE rs.route_id = ? ORDER BY rs.stop_order ASC
                    """,
                    (active_route["id"],),
                )
            ]
        vol = conn.execute("SELECT COALESCE(SUM(total_volume_liters), 0) FROM collection_logs").fetchone()[0]
        avg_saved = conn.execute("SELECT COALESCE(AVG(distance_saved_pct), 0) FROM routes").fetchone()[0]

    total = len(bins)
    return {
        "bins": bins,
        "trucks": trucks,
        "active_route": active_route,
        "logs": logs,
        "stats": {
            "total_bins": total,
            "critical_bins": sum(1 for b in bins if b["fill_level"] >= 80),
            "warning_bins": sum(1 for b in bins if 50 <= b["fill_level"] < 80),
            "avg_fill": round(sum(b["fill_level"] for b in bins) / total, 1) if total else 0.0,
            "total_collected_liters": vol,
            "avg_distance_saved_pct": round(avg_saved, 1),
        },
    }


class Handler(BaseHTTPRequestHandler):
    def _json(self, code: int, data: dict) -> None:
        raw = json.dumps(data).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _body(self) -> dict:
        n = int(self.headers.get("Content-Length", "0"))
        return json.loads(self.rfile.read(n).decode("utf-8")) if n > 0 else {}

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if path == "/":
            raw = HTML_PAGE.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
        elif path == "/api/dashboard":
            self._json(200, dashboard_data())
        else:
            self._json(404, {"error": "Not found"})

    def do_POST(self) -> None:
        path, body = urlparse(self.path).path, self._body()
        if path == "/api/bins":
            code = str(body.get("bin_code", "")).strip().upper()
            zone = str(body.get("zone", "")).strip()
            wtype = str(body.get("waste_type", "General")).strip()
            if not code or not zone or wtype not in ("General", "Recyclable", "Organic", "E-Waste"):
                return self._json(400, {"error": "Valid bin_code, zone, and waste_type required"})
            try:
                with get_conn() as conn:
                    conn.execute(
                        "INSERT INTO bins (bin_code, zone, waste_type, x, y, fill_level, capacity_liters) VALUES (?,?,?,?,?,?,?)",
                        (code, zone, wtype, max(2.0, min(98.0, float(body.get("x", 50)))),
                         max(2.0, min(98.0, float(body.get("y", 50)))),
                         max(0, min(100, int(body.get("fill_level", 0)))),
                         max(60, min(1200, int(body.get("capacity_liters", 240))))),
                    )
                    conn.commit()
            except sqlite3.IntegrityError:
                return self._json(409, {"error": f"Bin '{code}' already exists"})
            return self._json(201, {"dashboard": dashboard_data()})

        if path == "/api/simulate-tick":
            rates = {"Organic": (4, 15), "General": (3, 12), "Recyclable": (2, 10), "E-Waste": (1, 5)}
            with get_conn() as conn:
                for b in conn.execute("SELECT id, waste_type, fill_level, battery_pct, temperature_c FROM bins"):
                    lo, hi = rates.get(b["waste_type"], (2, 10))
                    conn.execute(
                        "UPDATE bins SET fill_level=?, battery_pct=?, temperature_c=?, last_updated=datetime('now','localtime') WHERE id=?",
                        (min(100, b["fill_level"] + random.randint(lo, hi)),
                         max(15, b["battery_pct"] - (1 if random.random() < 0.25 else 0)),
                         round(max(18.0, min(42.0, b["temperature_c"] + random.uniform(-0.4, 0.7))), 1), b["id"]),
                    )
                conn.commit()
            return self._json(200, {"dashboard": dashboard_data()})

        if path == "/api/routes/optimize":
            truck_id, thresh = int(body.get("truck_id", 1)), max(10, min(95, int(body.get("threshold_pct", 70))))
            with get_conn() as conn:
                truck = conn.execute("SELECT * FROM trucks WHERE id=?", (truck_id,)).fetchone()
                if not truck:
                    return self._json(404, {"error": "Truck not found"})
                all_bins = [dict(r) for r in conn.execute("SELECT * FROM bins ORDER BY fill_level DESC, id ASC")]
                cands = [b for b in all_bins if b["fill_level"] >= thresh]
                if not cands:
                    return self._json(400, {"error": f"No bins >= {thresh}% fill level"})
                sel, used = [], 0
                for b in cands:
                    vol = round(b["capacity_liters"] * (b["fill_level"] / 100.0))
                    if used + vol <= truck["capacity_liters"] or not sel:
                        sel.append(b)
                        used += vol
                depot = (truck["depot_x"], truck["depot_y"])
                ordered = optimize_order(depot, sel)
                opt_km = round(tour_km(depot, ordered), 2)
                base_km = round(tour_km(depot, optimize_order(depot, all_bins)), 2)
                saved = round(max(0.0, (base_km - opt_km) / base_km * 100.0), 1) if base_km > 0 else 0.0
                conn.execute("DELETE FROM routes WHERE status='PLANNED'")
                rid = conn.execute(
                    "INSERT INTO routes (truck_id,threshold_pct,total_distance_km,baseline_distance_km,distance_saved_pct,estimated_volume_liters,status) VALUES (?,?,?,?,?,?,'PLANNED')",
                    (truck["id"], thresh, opt_km, base_km, saved, used),
                ).lastrowid
                for idx, st in enumerate(ordered, 1):
                    conn.execute("INSERT INTO route_stops (route_id,bin_id,stop_order,fill_at_plan) VALUES (?,?,?,?)", (rid, st["id"], idx, st["fill_level"]))
                conn.commit()
            return self._json(200, {"dashboard": dashboard_data()})

        if path.startswith("/api/routes/") and path.endswith("/dispatch"):
            parts = path.strip("/").split("/")
            if len(parts) != 4 or not parts[2].isdigit():
                return self._json(400, {"error": "Invalid route ID"})
            rid = int(parts[2])
            with get_conn() as conn:
                rt = conn.execute("SELECT r.*, t.truck_code FROM routes r JOIN trucks t ON t.id=r.truck_id WHERE r.id=? AND r.status='PLANNED'", (rid,)).fetchone()
                if not rt:
                    return self._json(404, {"error": "Planned route not found"})
                stops = conn.execute("SELECT bin_id FROM route_stops WHERE route_id=?", (rid,)).fetchall()
                for s in stops:
                    conn.execute("UPDATE bins SET fill_level=0, last_updated=datetime('now','localtime') WHERE id=?", (s["bin_id"],))
                conn.execute("UPDATE routes SET status='COMPLETED', completed_at=datetime('now','localtime') WHERE id=?", (rid,))
                conn.execute("INSERT INTO collection_logs (route_id,truck_code,bins_collected,total_volume_liters,distance_km) VALUES (?,?,?,?,?)",
                             (rid, rt["truck_code"], len(stops), rt["estimated_volume_liters"], rt["total_distance_km"]))
                conn.commit()
            return self._json(200, {"dashboard": dashboard_data()})
        self._json(404, {"error": "Not found"})

    def do_PATCH(self) -> None:
        parts = urlparse(self.path).path.strip("/").split("/")
        if len(parts) == 3 and parts[:2] == ["api", "bins"] and parts[2].isdigit():
            fill = max(0, min(100, int(self._body().get("fill_level", 0))))
            with get_conn() as conn:
                conn.execute("UPDATE bins SET fill_level=?, last_updated=datetime('now','localtime') WHERE id=?", (fill, int(parts[2])))
                conn.commit()
            return self._json(200, {"dashboard": dashboard_data()})
        self._json(404, {"error": "Not found"})

    def do_DELETE(self) -> None:
        parts = urlparse(self.path).path.strip("/").split("/")
        if len(parts) == 3 and parts[:2] == ["api", "bins"] and parts[2].isdigit():
            with get_conn() as conn:
                conn.execute("DELETE FROM bins WHERE id=?", (int(parts[2]),))
                conn.commit()
            return self._json(200, {"dashboard": dashboard_data()})
        self._json(404, {"error": "Not found"})


if __name__ == "__main__":
    init_db()
    port = int(os.environ.get("PORT", "8000"))
    print(f"EcoRoute single-file server running at http://127.0.0.1:{port}")
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()