/* AV Operations Console front end.
   All data is fetched from the Flask JSON API and rendered client side. */

const state = {
    user: null,
    equipment: [],
    schedules: [],
    operations: [],
    summary: {},
    page: "dashboard",
    lastPayload: null,
    filters: { type: "", status: "", search: "" },
};

const DATE = "2026-07-27";
const COMMAND_LABELS = {
    power_on: "Power On", power_off: "Power Off", mute: "Mute",
    unmute: "Unmute", set_input: "Set Input", set_volume: "Set Volume",
};

const $ = (id) => document.getElementById(id);
const esc = (s) => String(s).replace(/[&<>"']/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

async function api(path, options) {
    const res = await fetch(path, options);
    if (res.status === 401) { window.location.href = "/login"; return null; }
    return { ok: res.ok, status: res.status, data: await res.json().catch(() => ({})) };
}

function toast(message, isError) {
    const t = $("toast");
    t.textContent = message;
    t.className = "toast show" + (isError ? " err" : "");
    setTimeout(() => { t.className = "toast" + (isError ? " err" : ""); }, 3200);
}

/* ---------- Theme ---------- */

function applyTheme(theme) {
    document.documentElement.setAttribute("data-theme", theme);
    localStorage.setItem("av-theme", theme);
    $("themeLight").classList.toggle("active", theme === "light");
    $("themeDark").classList.toggle("active", theme === "dark");
}

/* ---------- Permissions ---------- */

const can = (perm) => !!state.user && state.user.permissions.includes(perm);

/* ---------- Rendering helpers ---------- */

function statusPill(status) {
    const cls = {
        Online: "status-online", Standby: "status-standby",
        Offline: "status-offline", Unassigned: "status-unassigned",
    }[status] || "status-unassigned";
    return `<span class="status ${cls}">${esc(status)}</span>`;
}

/* Coloured label for values that are not device statuses. */
function pill(text, tone) {
    return `<span class="status status-${tone}">${esc(text)}</span>`;
}

function icon(name) {
    const paths = {
        monitor: '<rect x="2" y="3" width="20" height="14" rx="2"/><path d="M8 21h8M12 17v4"/>',
        building: '<rect x="3" y="3" width="18" height="18" rx="2"/><path d="M9 9h.01M15 9h.01M9 13h.01M15 13h.01M9 17h.01M15 17h.01"/>',
        calendar: '<rect x="3" y="4" width="18" height="18" rx="2"/><path d="M16 2v4M8 2v4M3 10h18"/>',
        bell: '<path d="M18 8A6 6 0 0 0 6 8c0 7-3 9-3 9h18s-3-2-3-9"/><path d="M13.7 21a2 2 0 0 1-3.4 0"/>',
        play: '<circle cx="12" cy="12" r="10"/><path d="m10 8 6 4-6 4z"/>',
        code: '<path d="m16 18 6-6-6-6M8 6l-6 6 6 6"/>',
        file: '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6"/>',
        gear: '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.9 2 2 0 1 1-2.8 2.8 1.7 1.7 0 0 0-2.9 1.2 2 2 0 1 1-4 0 1.7 1.7 0 0 0-2.9-1.2 2 2 0 1 1-2.8-2.8A1.7 1.7 0 0 0 4.1 15a2 2 0 1 1 0-4 1.7 1.7 0 0 0 1.2-2.9 2 2 0 1 1 2.8-2.8A1.7 1.7 0 0 0 11 4.1a2 2 0 1 1 4 0 1.7 1.7 0 0 0 2.9 1.2 2 2 0 1 1 2.8 2.8A1.7 1.7 0 0 0 19.9 11a2 2 0 1 1 0 4z"/>',
        lock: '<rect x="3" y="11" width="18" height="11" rx="2"/><path d="M7 11V7a5 5 0 0 1 10 0v4"/>',
        info: '<circle cx="12" cy="12" r="10"/><path d="M12 16v-4M12 8h.01"/>',
        copy: '<rect x="9" y="9" width="13" height="13" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/>',
        download: '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4M7 10l5 5 5-5M12 15V3"/>',
        alert: '<path d="M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z"/><path d="M12 9v4M12 17h.01"/>',
        check: '<path d="M22 11.1V12a10 10 0 1 1-5.9-9.1"/><path d="M22 4 12 14.01l-3-3"/>',
    };
    return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">${paths[name] || ""}</svg>`;
}

function kpiCard(iconName, label, value, sub, isAlert) {
    return `<div class="card kpi ${isAlert ? "alert" : ""}">
        <div class="kpi-icon">${icon(iconName)}</div>
        <div>
            <div class="kpi-label">${esc(label)}</div>
            <div class="kpi-value">${esc(value)}</div>
            <div class="kpi-sub">${esc(sub)}</div>
        </div>
    </div>`;
}

/* Render a JSON object with line numbers and syntax colouring.
   Tokens are built from the object rather than from the serialised text, so
   values containing digits such as an IP address are not treated as numbers. */
function jsonToken(value) {
    if (typeof value === "string") return `<span class="tok-str">&quot;${esc(value)}&quot;</span>`;
    if (typeof value === "number" || typeof value === "boolean" || value === null) {
        return `<span class="tok-num">${esc(String(value))}</span>`;
    }
    return `<span class="tok-str">${esc(JSON.stringify(value))}</span>`;
}

function jsonBlock(obj) {
    const entries = Object.entries(obj);
    const lines = ['<span class="tok-punc">{</span>'];
    entries.forEach(([key, value], i) => {
        const comma = i < entries.length - 1 ? '<span class="tok-punc">,</span>' : "";
        lines.push(
            `  <span class="tok-key">&quot;${esc(key)}&quot;</span>` +
            `<span class="tok-punc">:</span> ${jsonToken(value)}${comma}`
        );
    });
    lines.push('<span class="tok-punc">}</span>');

    return `<pre class="code-block">${lines.map((html, i) =>
        `<div class="code-line"><span class="code-num">${i + 1}</span><span>${html}</span></div>`
    ).join("")}</pre>`;
}

/* ---------- Pages ---------- */

function renderDashboard() {
    const s = state.summary;
    const equipmentRows = state.equipment.slice(0, 6).map((d) => `
        <tr>
            <td class="mono">${esc(d.device_id)}</td>
            <td>${esc(d.device_name)}</td>
            <td>${esc(d.type)}</td>
            <td>${esc(d.room)}</td>
            <td>${statusPill(d.status)}</td>
        </tr>`).join("");

    const shiftRows = state.schedules.filter((x) => x.shift_date === DATE).slice(0, 6).map((x) => `
        <tr>
            <td>${esc(x.name)}</td>
            <td>${esc(x.role)}</td>
            <td>${esc(x.start_time)} – ${esc(x.end_time)}</td>
            <td>${esc(x.room)}</td>
        </tr>`).join("");

    return `
    <div class="grid-4">
        ${kpiCard("monitor", "Total Equipment", s.total_equipment, `Across ${s.total_rooms} rooms`)}
        ${kpiCard("building", "Active Rooms", s.active_rooms, "Rooms with online AV")}
        ${kpiCard("calendar", "Today's Shifts", s.shifts_today, "Staff on schedule")}
        ${kpiCard("bell", "Pending Alerts", s.alerts, "Require attention", s.alerts > 0)}
    </div>

    <div class="grid-2">
        <div class="card">
            <div class="card-head">
                <div class="card-icon">${icon("monitor")}</div>
                <h3>AV Equipment Inventory</h3>
                <button class="card-link" data-goto="equipment">View all</button>
            </div>
            <table class="data">
                <thead><tr><th>ID</th><th>Equipment</th><th>Type</th><th>Room</th><th>Status</th></tr></thead>
                <tbody>${equipmentRows}</tbody>
            </table>
            <div class="card-foot">
                <span>Showing 6 of ${s.total_equipment} equipment items</span>
                <span class="live-dot">Updated just now</span>
            </div>
        </div>

        <div class="card">
            <div class="card-head">
                <div class="card-icon">${icon("calendar")}</div>
                <h3>Staff Shift Schedule</h3>
                <button class="card-link" data-goto="schedules">View all</button>
            </div>
            <table class="data">
                <thead><tr><th>Staff</th><th>Role</th><th>Shift</th><th>Zone</th></tr></thead>
                <tbody>${shiftRows}</tbody>
            </table>
            <div class="card-foot">
                <span>Showing 6 of ${s.shifts_today} scheduled shifts</span>
                <span class="live-dot">Updated just now</span>
            </div>
        </div>
    </div>

    ${s.uncovered_devices > 0 ? `
    <div class="card" style="padding:16px 18px;margin-bottom:20px">
        <div class="notice warn">
            ${icon("alert")}
            <span><strong>${s.uncovered_devices} device(s) have no staff scheduled today</strong><br>
            Rooms affected: ${esc(s.uncovered_rooms.join(", "))}. This is the kind of gap that
            only shows up once you join the equipment and staffing data together.</span>
        </div>
    </div>` : ""}

    <div class="grid-2">
        ${controlCard()}
        ${payloadCard()}
    </div>`;
}

function controlCard() {
    if (!can("trigger_device_command")) {
        return `<div class="card">
            <div class="card-head">
                <div class="card-icon">${icon("lock")}</div>
                <h3>Trigger Device Command</h3>
            </div>
            <div class="control-body">
                <div class="notice warn">
                    ${icon("lock")}
                    <span><strong>Manager role required.</strong><br>
                    You are signed in as a Technician, so device control is disabled.
                    The API rejects these requests server-side as well, not just in the interface.</span>
                </div>
            </div>
        </div>`;
    }

    const options = state.equipment.map((d) =>
        `<option value="${esc(d.device_id)}">${esc(d.device_id)} – ${esc(d.device_name)}</option>`).join("");

    return `<div class="card control-card">
        <div class="card-head">
            <div class="card-icon">${icon("play")}</div>
            <div>
                <h3>Trigger Device Command</h3>
                <div style="color:var(--text-muted);font-size:.82rem">Send a command to a selected AV device. Manager role required.</div>
            </div>
        </div>
        <div class="control-body">
            <div class="control-row">
                <div class="field">
                    <label for="deviceSelect">Select Device</label>
                    <select id="deviceSelect">${options}</select>
                </div>
                <div class="field">
                    <label for="commandSelect">Select Command</label>
                    <select id="commandSelect"></select>
                </div>
            </div>
            <div id="valueField"></div>
            <div class="checkbox-row">
                <input type="checkbox" id="sendLive">
                <label for="sendLive" style="margin:0;font-weight:400">
                    Transmit over HTTP POST to a live test endpoint and report the real status code
                </label>
            </div>
            <div class="control-actions">
                <button class="btn-primary" id="sendCommand">${icon("play")} Send Command</button>
                <div class="notice">
                    ${icon("lock")}
                    <span>Only users with Manager role can trigger device commands.</span>
                </div>
            </div>
            <div id="commandResult" style="margin-top:14px"></div>
        </div>
    </div>`;
}

function payloadCard() {
    return `<div class="card">
        <div class="card-head">
            <div class="card-icon">${icon("code")}</div>
            <h3>JSON Payload Output</h3>
            <button class="card-link" id="copyJson">${icon("copy")} Copy JSON</button>
        </div>
        <div style="padding:16px 18px">
            <div id="payloadOut">${can("trigger_device_command") ? "" : `
                <div class="notice">${icon("info")}
                <span>Payloads appear here when a manager builds a device command.</span></div>`}
            </div>
        </div>
    </div>`;
}

function renderEquipment() {
    const types = [...new Set(state.equipment.map((d) => d.type))].sort();
    const statuses = [...new Set(state.equipment.map((d) => d.status))].sort();
    const f = state.filters;

    const filtered = state.equipment.filter((d) => {
        if (f.type && d.type !== f.type) return false;
        if (f.status && d.status !== f.status) return false;
        if (f.search) {
            const q = f.search.toLowerCase();
            if (![d.device_id, d.device_name, d.room].some((v) => v.toLowerCase().includes(q))) return false;
        }
        return true;
    });

    const rows = filtered.map((d) => `
        <tr>
            <td class="mono">${esc(d.device_id)}</td>
            <td>${esc(d.device_name)}</td>
            <td>${esc(d.type)}</td>
            <td>${esc(d.room)}</td>
            <td class="mono">${esc(d.ip_address)}</td>
            <td>${statusPill(d.status)}</td>
            <td>${d.supported_commands.map((c) => `<span class="tag">${esc(c)}</span>`).join("")}</td>
        </tr>`).join("");

    return `<div class="card">
        <div class="card-head">
            <div class="card-icon">${icon("monitor")}</div>
            <h3>AV Equipment Inventory</h3>
        </div>
        <div class="filters">
            <div class="field">
                <label for="fType">Type</label>
                <select id="fType"><option value="">All types</option>
                ${types.map((t) => `<option ${f.type === t ? "selected" : ""}>${esc(t)}</option>`).join("")}</select>
            </div>
            <div class="field">
                <label for="fStatus">Status</label>
                <select id="fStatus"><option value="">All statuses</option>
                ${statuses.map((s) => `<option ${f.status === s ? "selected" : ""}>${esc(s)}</option>`).join("")}</select>
            </div>
            <div class="field">
                <label for="fSearch">Search</label>
                <input type="search" id="fSearch" placeholder="Name, ID or room" value="${esc(f.search)}">
            </div>
        </div>
        <table class="data">
            <thead><tr><th>ID</th><th>Equipment</th><th>Type</th><th>Room</th><th>IP Address</th><th>Status</th><th>Supported Commands</th></tr></thead>
            <tbody>${rows || `<tr><td colspan="7" class="empty-row">No equipment matches those filters.</td></tr>`}</tbody>
        </table>
        <div class="card-foot">
            <span>Showing ${filtered.length} of ${state.equipment.length} equipment items</span>
            <span class="live-dot">Updated just now</span>
        </div>
    </div>`;
}

function renderSchedules() {
    const rows = state.schedules.map((x) => `
        <tr>
            <td class="mono">${esc(x.staff_id)}</td>
            <td>${esc(x.name)}</td>
            <td>${pill(x.role, x.role === "Manager" ? "standby" : "online")}</td>
            <td>${esc(x.room)}</td>
            <td>${esc(x.shift_date)}</td>
            <td>${esc(x.start_time)} – ${esc(x.end_time)}</td>
        </tr>`).join("");

    const opsRows = state.operations.map((o) => `
        <tr>
            <td class="mono">${esc(o.device_id)}</td>
            <td>${esc(o.device_name)}</td>
            <td>${esc(o.room)}</td>
            <td>${statusPill(o.status)}</td>
            <td>${o.covered ? esc(o.staff_on_duty) : `<span style="color:var(--red)">${esc(o.staff_on_duty)}</span>`}</td>
            <td>${esc(o.shift)}</td>
        </tr>`).join("");

    return `<div class="card" style="margin-bottom:20px">
        <div class="card-head">
            <div class="card-icon">${icon("calendar")}</div>
            <h3>Staff Shift Schedule</h3>
        </div>
        <table class="data">
            <thead><tr><th>ID</th><th>Staff</th><th>Role</th><th>Zone</th><th>Date</th><th>Shift</th></tr></thead>
            <tbody>${rows}</tbody>
        </table>
        <div class="card-foot"><span>${state.schedules.length} scheduled shifts</span>
        <span class="live-dot">Updated just now</span></div>
    </div>

    <div class="card">
        <div class="card-head">
            <div class="card-icon">${icon("building")}</div>
            <div>
                <h3>Coverage View, ${DATE}</h3>
                <div style="color:var(--text-muted);font-size:.82rem">Equipment joined to staffing by room</div>
            </div>
        </div>
        <table class="data">
            <thead><tr><th>ID</th><th>Equipment</th><th>Room</th><th>Status</th><th>Staff On Duty</th><th>Shift</th></tr></thead>
            <tbody>${opsRows}</tbody>
        </table>
    </div>`;
}

function renderControl() {
    if (!can("trigger_device_command")) {
        return `<div class="card">
            <div class="card-head">
                <div class="card-icon">${icon("lock")}</div>
                <h3>Access denied</h3>
            </div>
            <div class="control-body">
                <div class="notice warn">${icon("lock")}
                <span><strong>Device control requires the Manager role.</strong><br>
                You are signed in as ${esc(state.user.display_name)} (${esc(state.user.role)}),
                whose permissions are limited to <span class="tag">view_data</span>.</span></div>

                <p style="color:var(--text-muted);margin:16px 0 10px;font-size:.88rem">
                    This is not just a hidden button. The server refuses the request
                    independently of the interface:</p>
                ${jsonBlock({
                    error: "Forbidden.",
                    detail: "The Technician role does not have 'trigger_device_command' permission.",
                    required_permission: "trigger_device_command",
                    http_status: 403,
                })}
                <p style="color:var(--text-muted);margin:14px 0 0;font-size:.88rem">
                    Use the account switcher in the top bar to sign in as a Manager
                    and unlock this page.</p>
            </div>
        </div>`;
    }
    return `<div class="grid-2">${controlCard()}${payloadCard()}</div>`;
}

function renderLogs(logs) {
    if (!logs.length) {
        return `<div class="card"><div class="control-body">
            <div class="notice">${icon("info")}<span>No commands have been issued yet.
            Trigger one from Device Control and it will appear here.</span></div>
        </div></div>`;
    }
    const rows = logs.map((l) => `
        <tr>
            <td class="mono">${esc(l.timestamp)}</td>
            <td class="mono">${esc(l.device)}</td>
            <td>${esc(COMMAND_LABELS[l.command] || l.command)}</td>
            <td>${esc(l.user)} <span style="color:var(--text-faint)">(${esc(l.role || "—")})</span></td>
            <td>${l.http_status ? pill("HTTP " + l.http_status, "online") : pill("simulated", "standby")}</td>
        </tr>`).join("");

    return `<div class="card">
        <div class="card-head">
            <div class="card-icon">${icon("file")}</div>
            <h3>Command Audit Log</h3>
            <button class="card-link" id="downloadLogs">${icon("download")} Download JSON</button>
        </div>
        <table class="data">
            <thead><tr><th>Timestamp (UTC)</th><th>Device</th><th>Command</th><th>Issued By</th><th>Result</th></tr></thead>
            <tbody>${rows}</tbody>
        </table>
        <div class="card-foot">
            <span>${logs.length} command(s), persisted to command_audit_log.jsonl</span>
            <span class="live-dot">Updated just now</span>
        </div>
    </div>`;
}

function renderSettings() {
    const rows = Object.entries({
        "Spreadsheet A, equipment": "data/av_equipment_inventory.csv",
        "Spreadsheet B, schedules": "data/staff_shift_schedules.csv",
        "Device endpoint": "https://httpbin.org/post (test stand-in)",
        "Audit log": "command_audit_log.jsonl",
        "Session auth": "Flask server-side session cookie",
        "Password storage": "SHA-256 hash, constant-time compare",
    }).map(([k, v]) => `<tr><td>${esc(k)}</td><td class="mono">${esc(v)}</td></tr>`).join("");

    const perms = [
        ["Technician", ["view_data"]],
        ["Manager", ["view_data", "trigger_device_command"]],
    ].map(([r, ps]) => `<tr><td>${r}</td><td>${ps.map((p) => `<span class="tag">${p}</span>`).join("")}</td></tr>`).join("");

    return `<div class="card" style="margin-bottom:20px">
        <div class="card-head"><div class="card-icon">${icon("gear")}</div><h3>Configuration</h3></div>
        <table class="data"><tbody>${rows}</tbody></table>
    </div>
    <div class="card">
        <div class="card-head"><div class="card-icon">${icon("lock")}</div><h3>Role Permissions</h3></div>
        <table class="data">
            <thead><tr><th>Role</th><th>Permissions</th></tr></thead>
            <tbody>${perms}</tbody>
        </table>
        <div class="card-foot"><span>Enforced server-side by the require_permission decorator in app.py</span><span></span></div>
    </div>`;
}

/* ---------- Command builder wiring ---------- */

function currentDevice() {
    const sel = $("deviceSelect");
    return sel ? state.equipment.find((d) => d.device_id === sel.value) : null;
}

function refreshCommandOptions() {
    const device = currentDevice();
    const sel = $("commandSelect");
    if (!device || !sel) return;
    sel.innerHTML = device.supported_commands
        .map((c) => `<option value="${c}">${COMMAND_LABELS[c] || c}</option>`).join("");
    refreshValueField();
}

function refreshValueField() {
    const cmd = $("commandSelect") ? $("commandSelect").value : null;
    const box = $("valueField");
    if (!box) return;
    if (cmd === "set_input") {
        box.innerHTML = `<div class="field"><label for="cmdValue">Input Source</label>
            <select id="cmdValue"><option>HDMI1</option><option>HDMI2</option>
            <option>DisplayPort</option><option>USB-C</option></select></div>`;
    } else if (cmd === "set_volume") {
        box.innerHTML = `<div class="field"><label for="cmdValue">Volume: <span id="volOut">50</span></label>
            <input type="range" id="cmdValue" min="0" max="100" value="50"></div>`;
        $("cmdValue").addEventListener("input", (e) => { $("volOut").textContent = e.target.value; });
    } else {
        box.innerHTML = "";
    }
    previewPayload();
}

/* Build the payload locally so it can be previewed before sending. */
function previewPayload() {
    const device = currentDevice();
    const out = $("payloadOut");
    if (!device || !out) return;
    const valueEl = $("cmdValue");
    const payload = {
        command: $("commandSelect").value,
        device: device.device_id,
        device_name: device.device_name,
        room: device.room,
        ip_address: device.ip_address,
        requested_by: state.user.username,
        timestamp: new Date().toISOString().replace(/\.\d{3}Z$/, "Z"),
    };
    if (valueEl) payload.value = valueEl.type === "range" ? Number(valueEl.value) : valueEl.value;
    state.lastPayload = payload;
    out.innerHTML = jsonBlock(payload);
}

async function sendCommand() {
    const device = currentDevice();
    if (!device) return;
    const btn = $("sendCommand");
    const valueEl = $("cmdValue");
    btn.disabled = true;
    btn.textContent = "Sending…";

    const res = await api("/api/command", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
            device_id: device.device_id,
            command: $("commandSelect").value,
            value: valueEl ? (valueEl.type === "range" ? Number(valueEl.value) : valueEl.value) : null,
            send_live: $("sendLive").checked,
        }),
    });
    if (!res) return;

    btn.disabled = false;
    btn.innerHTML = icon("play") + " Send Command";
    const box = $("commandResult");

    if (!res.ok) {
        box.innerHTML = `<div class="notice error">${icon("alert")}
            <span><strong>${esc(res.data.error || "Request failed")}</strong>
            ${res.data.detail ? "<br>" + esc(res.data.detail) : ""}</span></div>`;
        toast(res.data.error || "Command failed", true);
        return;
    }

    state.lastPayload = res.data.payload;
    $("payloadOut").innerHTML = jsonBlock(res.data.payload);

    if (res.data.transmitted) {
        box.innerHTML = `<div class="notice ok">${icon("check")}
            <span>Payload transmitted. Endpoint responded <strong>HTTP ${res.data.http_status}</strong>.</span></div>`;
        toast("Command transmitted (HTTP " + res.data.http_status + ")");
    } else if (res.data.error) {
        box.innerHTML = `<div class="notice warn">${icon("alert")}<span>${esc(res.data.error)}</span></div>`;
        toast("Payload built, transmission failed", true);
    } else {
        box.innerHTML = `<div class="notice ok">${icon("check")}
            <span>JSON control payload generated and logged (simulated dispatch).</span></div>`;
        toast("Command payload generated");
    }
}

/* ---------- Navigation ---------- */

const PAGE_META = {
    dashboard: ["AV Operations Dashboard", "Unified control center for inventory, schedules, and device automation"],
    equipment: ["Equipment Inventory", "All AV hardware tracked across campus rooms"],
    schedules: ["Staff Schedules", "Shift coverage and how it maps onto equipment by room"],
    control: ["Device Control", "Build and dispatch JSON control payloads to AV hardware"],
    logs: ["Command Logs", "Every device command issued through this console"],
    settings: ["Settings", "Data sources, endpoints, and role permissions"],
};

async function navigate(page) {
    state.page = page;
    document.querySelectorAll(".nav-item").forEach((b) =>
        b.classList.toggle("active", b.dataset.page === page));
    $("pageTitle").textContent = PAGE_META[page][0];
    $("pageSub").textContent = PAGE_META[page][1];

    const content = $("pageContent");
    if (page === "dashboard") content.innerHTML = renderDashboard();
    else if (page === "equipment") content.innerHTML = renderEquipment();
    else if (page === "schedules") content.innerHTML = renderSchedules();
    else if (page === "control") content.innerHTML = renderControl();
    else if (page === "settings") content.innerHTML = renderSettings();
    else if (page === "logs") {
        const res = await api("/api/logs");
        content.innerHTML = renderLogs(res ? res.data.logs : []);
    }
    wirePage();
    window.scrollTo(0, 0);
}

function wirePage() {
    if ($("deviceSelect")) {
        $("deviceSelect").addEventListener("change", refreshCommandOptions);
        $("commandSelect").addEventListener("change", refreshValueField);
        $("sendCommand").addEventListener("click", sendCommand);
        refreshCommandOptions();
    }
    if ($("copyJson")) {
        $("copyJson").addEventListener("click", () => {
            if (!state.lastPayload) return;
            navigator.clipboard.writeText(JSON.stringify(state.lastPayload, null, 2))
                .then(() => toast("JSON payload copied to clipboard"))
                .catch(() => toast("Could not copy", true));
        });
    }
    if ($("downloadLogs")) {
        $("downloadLogs").addEventListener("click", async () => {
            const res = await api("/api/logs");
            if (!res) return;
            const blob = new Blob([JSON.stringify(res.data.logs, null, 2)], { type: "application/json" });
            const a = document.createElement("a");
            a.href = URL.createObjectURL(blob);
            a.download = "command_audit_log.json";
            a.click();
        });
    }
    ["fType", "fStatus", "fSearch"].forEach((id) => {
        const el = $(id);
        if (!el) return;
        const key = { fType: "type", fStatus: "status", fSearch: "search" }[id];
        el.addEventListener(id === "fSearch" ? "input" : "change", (e) => {
            state.filters[key] = e.target.value;
            const pos = e.target.selectionStart;
            navigate("equipment");
            if (id === "fSearch") {
                const again = $("fSearch");
                again.focus();
                again.setSelectionRange(pos, pos);
            }
        });
    });
    document.querySelectorAll("[data-goto]").forEach((b) =>
        b.addEventListener("click", () => navigate(b.dataset.goto)));
}

/* ---------- Boot ---------- */

async function boot() {
    applyTheme(localStorage.getItem("av-theme") || "light");
    $("themeLight").addEventListener("click", () => applyTheme("light"));
    $("themeDark").addEventListener("click", () => applyTheme("dark"));

    const sessionRes = await api("/api/session");
    if (!sessionRes) return;
    state.user = sessionRes.data.user;

    const [eq, sc, ops, sum] = await Promise.all([
        api("/api/equipment"), api("/api/schedules"),
        api("/api/operations?date=" + DATE), api("/api/summary?date=" + DATE),
    ]);
    state.equipment = eq.data.equipment;
    state.schedules = sc.data.schedules;
    state.operations = ops.data.operations;
    state.summary = sum.data;

    // Identity chrome
    $("roleLabel").textContent = state.user.role;
    $("avatar").textContent = state.user.initials;
    $("ddName").textContent = state.user.display_name;
    $("ddMeta").textContent = state.user.username + " · " + state.user.role;
    $("accessRole").textContent = state.user.role;

    const isManager = can("trigger_device_command");
    $("accessNote").textContent = isManager
        ? "Can view all data and trigger device commands."
        : "Can view data. Device control is restricted.";
    if (!isManager) {
        $("navControl").classList.add("locked");
        $("controlLock").classList.remove("hidden");
    }

    // User menu
    $("userMenuBtn").addEventListener("click", (e) => {
        e.stopPropagation();
        $("userDropdown").classList.toggle("open");
    });
    document.addEventListener("click", () => $("userDropdown").classList.remove("open"));

    const signOut = async () => {
        await api("/api/logout", { method: "POST" });
        window.location.href = "/login";
    };
    $("signOutTop").addEventListener("click", signOut);
    $("signOutSide").addEventListener("click", signOut);

    // Restricted pages still open, and explain why access was denied.
    document.querySelectorAll(".nav-item").forEach((b) =>
        b.addEventListener("click", () => navigate(b.dataset.page)));

    wireRoleSwitcher();
    navigate("dashboard");
}

/* Demo account switcher. Uses the test credentials shown on the sign in page
   and posts them to /api/login, so the server re-authenticates and issues a new
   session. Roles are not changed in the browser. */
const DEMO_ACCOUNTS = { mgr1: "mgr123", tech1: "tech123" };

function wireRoleSwitcher() {
    const chip = $("roleChip");
    const menu = $("roleDropdown");

    chip.addEventListener("click", (e) => {
        e.stopPropagation();
        const open = menu.classList.toggle("open");
        chip.setAttribute("aria-expanded", open ? "true" : "false");
        $("userDropdown").classList.remove("open");
    });
    document.addEventListener("click", () => {
        menu.classList.remove("open");
        chip.setAttribute("aria-expanded", "false");
    });
    menu.addEventListener("click", (e) => e.stopPropagation());

    menu.querySelectorAll("button[data-user]").forEach((btn) => {
        btn.classList.toggle("current", btn.dataset.user === state.user.username);
        btn.addEventListener("click", async () => {
            const username = btn.dataset.user;
            if (username === state.user.username) {
                menu.classList.remove("open");
                toast("Already signed in as " + state.user.display_name);
                return;
            }
            const res = await api("/api/login", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ username, password: DEMO_ACCOUNTS[username] }),
            });
            if (res && res.ok) window.location.reload();
            else toast("Could not switch account", true);
        });
    });
}

boot();
