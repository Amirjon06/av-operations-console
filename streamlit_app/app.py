"""
AV Ops Console
==============
Connects two data sources (AV Equipment Inventory + Staff Shift Schedules) into a
single dashboard with role-based access control and a JSON device command trigger.

Technician role : read-only access to all data views.
Manager role    : same, plus the ability to build and dispatch a JSON control
                  payload to a network-connected AV device.

Run with:  streamlit run app.py
"""

import hashlib
import json
import os
from datetime import datetime

import pandas as pd
import streamlit as st

try:
    import requests
    HAS_REQUESTS = True
except ImportError:
    HAS_REQUESTS = False


APP_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(APP_DIR, "data")
AUDIT_LOG_PATH = os.path.join(APP_DIR, "command_audit_log.jsonl")

# Endpoint that stands in for a real device. In production this would be the
# device's own control URL, e.g. http://10.20.4.11/api/command
TEST_ENDPOINT = "https://httpbin.org/post"


# ---------------------------------------------------------------------------
# Authentication
#
# Passwords are never stored or compared in plaintext: only SHA-256 hashes are
# kept, and every login hashes the submitted password before comparing. In a
# real deployment this user table would live in a staff directory or an identity
# provider rather than in source.
# ---------------------------------------------------------------------------

def hash_password(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


USER_DB = {
    "tech1": {
        "password_hash": hash_password("tech123"),
        "role": "Technician",
        "display_name": "Jordan Blake",
    },
    "mgr1": {
        "password_hash": hash_password("mgr123"),
        "role": "Manager",
        "display_name": "Marcus Webb",
    },
}

# Actions each role is allowed to perform. Checked server-side before any
# command is built or sent, so the UI is not the only thing enforcing access.
ROLE_PERMISSIONS = {
    "Technician": {"view_data"},
    "Manager": {"view_data", "trigger_device_command"},
}


def can(role: str, action: str) -> bool:
    return action in ROLE_PERMISSIONS.get(role, set())


DEVICE_COMMAND_LABELS = {
    "power_on": "Power On",
    "power_off": "Power Off",
    "mute": "Mute",
    "unmute": "Unmute",
    "set_input": "Set Input",
    "set_volume": "Set Volume",
}


# ---------------------------------------------------------------------------
# Theming: follow whatever the user picks in Streamlit's appearance menu
# (System / Light / Dark) rather than hard-coding one palette.
# ---------------------------------------------------------------------------

PALETTES = {
    "dark": {
        "surface": "#151b23",
        "surface_alt": "#0e141b",
        "border": "rgba(255,255,255,.09)",
        "border_soft": "rgba(255,255,255,.05)",
        "text": "#dbe2e9",
        "muted": "#8b98a5",
        "hover": "rgba(255,255,255,.03)",
        "accent": "#e8a33d",
    },
    "light": {
        "surface": "#ffffff",
        "surface_alt": "#f4f6f8",
        "border": "rgba(0,0,0,.12)",
        "border_soft": "rgba(0,0,0,.07)",
        "text": "#1f2933",
        "muted": "#5f6b76",
        "hover": "rgba(0,0,0,.02)",
        "accent": "#b9740f",
    },
}


def active_theme() -> str:
    try:
        return "light" if st.context.theme.type == "light" else "dark"
    except Exception:
        return "dark"


BADGE_TONES = {
    "Online": ("#1f9d5f", "rgba(31,157,95,.14)"),
    "Offline": ("#d94848", "rgba(217,72,72,.14)"),
    "Manager": ("#b9740f", "rgba(232,163,61,.16)"),
    "Technician": ("#2f7fd4", "rgba(47,127,212,.14)"),
    "Unassigned": ("#8b8b8b", "rgba(140,140,140,.16)"),
}


def _badge(value: str) -> str:
    fg, bg = BADGE_TONES.get(value, ("#7a869a", "rgba(122,134,154,.14)"))
    return (
        f'<span class="badge" style="color:{fg};background:{bg};'
        f'border:1px solid {fg}44;">{value}</span>'
    )


def _pills(values) -> str:
    """Render a list column (e.g. supported_commands) as small pills instead of
    a raw Python list repr."""
    if not isinstance(values, (list, tuple)):
        return str(values)
    return "".join(f'<span class="pill">{v}</span>' for v in values)


def render_table(df: pd.DataFrame, badge_cols=(), mono_cols=(), pill_cols=()) -> None:
    """Render a DataFrame as a styled HTML table so status and role columns can
    carry colour, and command lists render as pills rather than list literals."""
    badge_cols, mono_cols, pill_cols = set(badge_cols), set(mono_cols), set(pill_cols)
    headers = "".join(f"<th>{c.replace('_', ' ').title()}</th>" for c in df.columns)
    rows = []
    for _, row in df.iterrows():
        cells = []
        for col in df.columns:
            val = row[col]
            if col in pill_cols:
                cells.append(f"<td>{_pills(val)}</td>")
            elif col in badge_cols and isinstance(val, str):
                cells.append(f"<td>{_badge(val)}</td>")
            elif col in mono_cols:
                cells.append(f'<td><span class="mono">{val}</span></td>')
            else:
                cells.append(f"<td>{val}</td>")
        rows.append(f"<tr>{''.join(cells)}</tr>")
    st.markdown(
        f'<div class="av-table-wrap"><table class="av-table">'
        f"<thead><tr>{headers}</tr></thead><tbody>{''.join(rows)}</tbody>"
        f"</table></div>",
        unsafe_allow_html=True,
    )


def stat_cards(items) -> None:
    """items: list of (label, value, tone) where tone is a hex colour or None."""
    cards = []
    for label, value, tone in items:
        color = f"color:{tone};" if tone else ""
        cards.append(
            f'<div class="stat"><div class="stat-label">{label}</div>'
            f'<div class="stat-value" style="{color}">{value}</div></div>'
        )
    st.markdown(f'<div class="stat-row">{"".join(cards)}</div>', unsafe_allow_html=True)


def inject_css(p: dict) -> None:
    st.markdown(
        f"""
        <style>
        .block-container {{ padding-top: 2rem; max-width: 1240px; }}

        .av-header {{ display:flex; align-items:center; gap:14px; margin-bottom:2px; }}
        .av-logo {{
            width:44px; height:44px; border-radius:11px; flex-shrink:0;
            background:linear-gradient(145deg,#e8a33d,#b9740f);
            display:flex; align-items:center; justify-content:center;
            font-weight:700; color:#1a1206; font-size:17px; letter-spacing:.02em;
            box-shadow:0 2px 12px rgba(232,163,61,.3);
        }}
        .av-header h1 {{ margin:0; font-size:1.6rem; font-weight:700; letter-spacing:-.02em; }}
        .av-subtitle {{ color:{p['muted']}; font-size:.92rem; margin:3px 0 20px 0; }}
        hr.av-rule {{ border:none; border-top:1px solid {p['border']}; margin:0 0 22px 0; }}

        .stat-row {{ display:flex; gap:12px; flex-wrap:wrap; margin:2px 0 22px 0; }}
        .stat {{
            flex:1; min-width:135px; background:{p['surface']};
            border:1px solid {p['border']}; border-radius:11px; padding:14px 16px;
        }}
        .stat-label {{
            color:{p['muted']}; font-size:.7rem; font-weight:600;
            text-transform:uppercase; letter-spacing:.06em; margin-bottom:6px;
        }}
        .stat-value {{ font-size:1.5rem; font-weight:700; line-height:1.1; }}

        .badge {{
            display:inline-block; padding:2px 10px; border-radius:999px;
            font-size:.76rem; font-weight:600; white-space:nowrap;
        }}
        .pill {{
            display:inline-block; padding:1px 8px; margin:2px 4px 2px 0;
            border-radius:6px; font-size:.72rem; font-family:"SF Mono",Consolas,monospace;
            background:{p['surface_alt']}; border:1px solid {p['border']}; color:{p['muted']};
        }}
        .mono {{ font-family:"SF Mono",Consolas,monospace; font-size:.85rem; }}

        .av-table-wrap {{
            border:1px solid {p['border']}; border-radius:10px;
            overflow:hidden; margin-top:6px;
        }}
        table.av-table {{ width:100%; border-collapse:collapse; font-size:.87rem; }}
        table.av-table thead th {{
            text-align:left; background:{p['surface_alt']}; color:{p['muted']};
            font-weight:600; font-size:.71rem; text-transform:uppercase;
            letter-spacing:.06em; padding:10px 14px;
            border-bottom:1px solid {p['border']};
        }}
        table.av-table tbody td {{
            padding:10px 14px; border-bottom:1px solid {p['border_soft']};
            color:{p['text']}; vertical-align:middle;
        }}
        table.av-table tbody tr:last-child td {{ border-bottom:none; }}
        table.av-table tbody tr:hover {{ background:{p['hover']}; }}

        .info-panel {{
            background:{p['surface']}; border:1px solid {p['border']};
            border-radius:12px; padding:22px 24px;
        }}
        .info-panel h4 {{ margin:0 0 12px 0; font-size:1rem; }}
        .info-panel ul {{ margin:0; padding-left:18px; color:{p['muted']}; font-size:.88rem; line-height:1.9; }}

        .role-pill {{
            display:inline-block; padding:3px 12px; border-radius:999px;
            font-size:.78rem; font-weight:600;
        }}
        section[data-testid="stSidebar"] .av-sidebar-card {{
            background:{p['surface']}; border:1px solid {p['border']};
            border-radius:10px; padding:15px; margin-bottom:12px;
        }}
        .av-sidebar-label {{
            color:{p['muted']}; font-size:.68rem; font-weight:600;
            text-transform:uppercase; letter-spacing:.06em; margin-bottom:5px;
        }}
        .av-sidebar-name {{ font-size:1rem; font-weight:600; margin-bottom:9px; }}

        .endpoint-box {{
            background:{p['surface_alt']}; border:1px solid {p['border']};
            border-radius:8px; padding:9px 12px; font-family:"SF Mono",Consolas,monospace;
            font-size:.79rem; color:{p['muted']}; margin-bottom:6px; word-break:break-all;
        }}
        .av-footer {{
            color:{p['muted']}; font-size:.78rem; text-align:center;
            margin-top:34px; padding-top:16px; border-top:1px solid {p['border']};
        }}
        </style>
        """,
        unsafe_allow_html=True,
    )


# ---------------------------------------------------------------------------
# Data access. These two functions are the only place the app touches its data
# source, so pointing this at live Google Sheets means changing these and
# nothing else.
# ---------------------------------------------------------------------------

@st.cache_data
def load_equipment() -> pd.DataFrame:
    with open(os.path.join(DATA_DIR, "av_equipment_inventory.json")) as f:
        return pd.DataFrame(json.load(f))


@st.cache_data
def load_schedules() -> pd.DataFrame:
    with open(os.path.join(DATA_DIR, "staff_shift_schedules.json")) as f:
        return pd.DataFrame(json.load(f))


def build_operations_view(equipment: pd.DataFrame, schedules: pd.DataFrame, on_date: str) -> pd.DataFrame:
    """Join the two data sources on `location` so an operator can see which staff
    member is on duty near each piece of equipment on a given date."""
    todays = schedules[schedules["shift_date"] == on_date]
    merged = equipment.merge(
        todays[["name", "role", "location", "start_time", "end_time"]],
        on="location",
        how="left",
        suffixes=("", "_staff"),
    )
    merged = merged.rename(columns={"name": "staff_on_duty", "role": "staff_role"})
    merged["staff_on_duty"] = merged["staff_on_duty"].fillna("No one scheduled")
    merged["staff_role"] = merged["staff_role"].fillna("Unassigned")
    merged["start_time"] = merged["start_time"].fillna("—")
    merged["end_time"] = merged["end_time"].fillna("—")
    return merged


# ---------------------------------------------------------------------------
# Audit log. Every dispatched command is appended to a JSON Lines file so the
# history survives a restart, which is what an ops team would actually need.
# ---------------------------------------------------------------------------

def append_audit(entry: dict) -> None:
    try:
        with open(AUDIT_LOG_PATH, "a") as f:
            f.write(json.dumps(entry) + "\n")
    except OSError:
        pass  # read-only filesystem: session log still works


def read_audit(limit: int = 25) -> list:
    if not os.path.exists(AUDIT_LOG_PATH):
        return []
    try:
        with open(AUDIT_LOG_PATH) as f:
            lines = [json.loads(l) for l in f if l.strip()]
        return list(reversed(lines))[:limit]
    except (OSError, json.JSONDecodeError):
        return []


# ---------------------------------------------------------------------------
# Session state
# ---------------------------------------------------------------------------

if "authenticated" not in st.session_state:
    st.session_state.authenticated = False
if "username" not in st.session_state:
    st.session_state.username = None
if "command_log" not in st.session_state:
    st.session_state.command_log = []


def login(username: str, password: str) -> bool:
    user = USER_DB.get(username)
    if user and user["password_hash"] == hash_password(password):
        st.session_state.authenticated = True
        st.session_state.username = username
        return True
    return False


def logout() -> None:
    st.session_state.authenticated = False
    st.session_state.username = None


# ---------------------------------------------------------------------------
# Page setup
# ---------------------------------------------------------------------------

st.set_page_config(page_title="AV Ops Console", page_icon="🎛️", layout="wide")
palette = PALETTES[active_theme()]
inject_css(palette)

st.markdown(
    """
    <div class="av-header">
        <div class="av-logo">AV</div>
        <h1>AV Ops Console</h1>
    </div>
    <div class="av-subtitle">
        Equipment inventory and staff schedules in one view, with role-based device control.
    </div>
    <hr class="av-rule" />
    """,
    unsafe_allow_html=True,
)

# ---------------------------------------------------------------------------
# Login gate
# ---------------------------------------------------------------------------

if not st.session_state.authenticated:
    info_col, form_col = st.columns([1.15, 1], gap="large")

    with info_col:
        st.markdown(
            """
            <div class="info-panel">
                <h4>What this console does</h4>
                <ul>
                    <li>Pulls AV equipment inventory and staff shift schedules into one interface</li>
                    <li>Joins both sources by location to show who is on duty near each device</li>
                    <li>Flags rooms running equipment with no technician on shift</li>
                    <li>Builds JSON control payloads and dispatches them over HTTP to AV hardware</li>
                    <li>Restricts device control to managers and logs every command issued</li>
                </ul>
            </div>
            """,
            unsafe_allow_html=True,
        )

    with form_col:
        with st.form("login_form"):
            st.markdown("#### Sign in")
            username = st.text_input("Username", key="login_username")
            password = st.text_input("Password", type="password", key="login_password")
            submitted = st.form_submit_button("Log in", width="stretch")
        if submitted:
            if login(username, password):
                st.rerun()
            else:
                st.error("Invalid username or password.")

        with st.expander("Test accounts for reviewers"):
            st.markdown(
                """
                | Username | Password  | Role       | Access |
                |----------|-----------|------------|--------|
                | `tech1`  | `tech123` | Technician | View data only |
                | `mgr1`   | `mgr123`  | Manager    | View data + trigger device commands |
                """
            )
    st.stop()

# ---------------------------------------------------------------------------
# Authenticated views
# ---------------------------------------------------------------------------

user = USER_DB[st.session_state.username]
role = user["role"]
accent = "#b9740f" if role == "Manager" else "#2f7fd4"
accent_bg = "rgba(232,163,61,.16)" if role == "Manager" else "rgba(47,127,212,.14)"

equipment_df = load_equipment()
schedules_df = load_schedules()

with st.sidebar:
    st.markdown(
        f"""
        <div class="av-sidebar-card">
            <div class="av-sidebar-label">Signed in as</div>
            <div class="av-sidebar-name">{user['display_name']}</div>
            <span class="role-pill" style="color:{accent};background:{accent_bg};
                  border:1px solid {accent}55;">{role}</span>
        </div>
        """,
        unsafe_allow_html=True,
    )
    if st.button("Log out", key="logout_button", width="stretch"):
        logout()
        st.rerun()

    st.markdown('<div class="av-sidebar-label">Permissions</div>', unsafe_allow_html=True)
    for action in ("view_data", "trigger_device_command"):
        mark = "✓" if can(role, action) else "✕"
        color = "#1f9d5f" if can(role, action) else palette["muted"]
        st.markdown(
            f'<div style="font-size:.83rem;color:{color};padding:1px 0;">'
            f"{mark} {action.replace('_', ' ')}</div>",
            unsafe_allow_html=True,
        )

REPORT_DATE = "2026-07-27"
ops_today = build_operations_view(equipment_df, schedules_df, REPORT_DATE)
online = int((equipment_df["status"] == "Online").sum())
offline = int((equipment_df["status"] == "Offline").sum())
on_shift = int((schedules_df["shift_date"] == REPORT_DATE).sum())
uncovered = int((ops_today["staff_on_duty"] == "No one scheduled").sum())

stat_cards([
    ("Devices tracked", len(equipment_df), None),
    ("Online", online, "#1f9d5f"),
    ("Offline", offline, "#d94848" if offline else None),
    ("Staff on shift today", on_shift, None),
    ("Devices without cover", uncovered, "#d94848" if uncovered else "#1f9d5f"),
])

tab_labels = ["Equipment Inventory", "Staff Schedules", "Operations View"]
if can(role, "trigger_device_command"):
    tab_labels.append("Trigger Device Command")
tabs = st.tabs(tab_labels)

# --- Equipment inventory ---------------------------------------------------
with tabs[0]:
    st.markdown("#### AV Equipment Inventory")
    st.caption("Source A: the equipment spreadsheet, with filters an AV tech would actually use.")

    f1, f2, f3 = st.columns([1, 1, 1.4])
    with f1:
        type_filter = st.multiselect(
            "Type", sorted(equipment_df["type"].unique()), key="filter_type"
        )
    with f2:
        status_filter = st.multiselect(
            "Status", sorted(equipment_df["status"].unique()), key="filter_status"
        )
    with f3:
        search = st.text_input("Search name, ID or location", key="filter_search")

    view = equipment_df.copy()
    if type_filter:
        view = view[view["type"].isin(type_filter)]
    if status_filter:
        view = view[view["status"].isin(status_filter)]
    if search:
        q = search.lower()
        view = view[
            view["device_name"].str.lower().str.contains(q)
            | view["device_id"].str.lower().str.contains(q)
            | view["location"].str.lower().str.contains(q)
        ]

    st.caption(f"Showing {len(view)} of {len(equipment_df)} devices")
    if view.empty:
        st.info("No devices match those filters.")
    else:
        render_table(
            view,
            badge_cols=("status",),
            mono_cols=("device_id", "ip_address"),
            pill_cols=("supported_commands",),
        )

# --- Staff schedules -------------------------------------------------------
with tabs[1]:
    st.markdown("#### Staff Shift Schedules")
    st.caption("Source B: the staffing spreadsheet.")
    render_table(schedules_df, badge_cols=("role",), mono_cols=("staff_id",))

# --- Operations view (the join) -------------------------------------------
with tabs[2]:
    st.markdown("#### Operations View")
    st.caption(
        "The two sources joined on location, so you can see who is on duty near each "
        "device instead of cross-referencing two spreadsheets by hand."
    )
    on_date = st.date_input(
        "Date", value=datetime.strptime(REPORT_DATE, "%Y-%m-%d"), key="ops_view_date"
    ).strftime("%Y-%m-%d")
    ops_df = build_operations_view(equipment_df, schedules_df, on_date)

    gaps = ops_df[ops_df["staff_on_duty"] == "No one scheduled"]
    if not gaps.empty:
        rooms = ", ".join(sorted(gaps["location"].unique()))
        st.warning(
            f"{len(gaps)} device(s) have no staff scheduled on {on_date}: {rooms}"
        )
    else:
        st.success(f"Every device location has staff coverage on {on_date}.")

    render_table(
        ops_df[[
            "device_id", "device_name", "location", "status",
            "staff_on_duty", "staff_role", "start_time", "end_time",
        ]],
        badge_cols=("status", "staff_role"),
        mono_cols=("device_id",),
    )

# --- Manager-only: JSON device command trigger -----------------------------
# The role is re-checked here, so this whole block (including payload
# construction and dispatch) is unreachable for a Technician.
if can(role, "trigger_device_command"):
    with tabs[3]:
        st.markdown("#### Trigger Device Command")
        st.caption(
            "Build a JSON control payload and dispatch it to a network-connected AV "
            "device. The payload updates live as you change the options."
        )

        builder, preview = st.columns([1, 1], gap="large")

        with builder:
            device_options = (
                equipment_df["device_id"] + " — " + equipment_df["device_name"]
            ).tolist()
            device_choice = st.selectbox("Device", options=device_options, key="device_select")
            device_id = device_choice.split(" — ")[0]
            device_row = equipment_df[equipment_df["device_id"] == device_id].iloc[0]

            if device_row["status"] == "Offline":
                st.warning(f"{device_id} is currently offline. The command will still be built.")

            command = st.selectbox(
                "Command",
                options=device_row["supported_commands"],
                format_func=lambda c: DEVICE_COMMAND_LABELS.get(c, c),
                key="command_select",
            )

            value = None
            if command == "set_input":
                value = st.selectbox(
                    "Input source",
                    options=["HDMI1", "HDMI2", "DisplayPort", "USB-C"],
                    key="input_source_select",
                )
            elif command == "set_volume":
                value = st.slider("Volume level", 0, 100, 50, key="volume_slider")

            send_live = False
            if HAS_REQUESTS:
                send_live = st.checkbox(
                    "Send over HTTP POST to a live test endpoint",
                    value=False,
                    key="send_live_checkbox",
                    help=(
                        "Actually transmits the payload to httpbin.org and reports the "
                        "real status code, demonstrating the network round trip."
                    ),
                )

            triggered = st.button(
                "Trigger Device Command", type="primary", key="trigger_button", width="stretch"
            )

        # Payload is assembled on every rerun so the preview always reflects the
        # current selections, not just what was last sent.
        payload = {
            "command": command,
            "device": device_id,
            "ip_address": device_row["ip_address"],
            "issued_by": st.session_state.username,
            "timestamp": datetime.utcnow().isoformat() + "Z",
        }
        if value is not None:
            payload["value"] = value
        payload_json = json.dumps(payload, indent=2)

        with preview:
            st.markdown("**Payload preview**")
            st.markdown(
                f'<div class="endpoint-box">POST {TEST_ENDPOINT if send_live else "device://" + str(device_row["ip_address"])}</div>',
                unsafe_allow_html=True,
            )
            st.code(payload_json, language="json")
            st.download_button(
                "Download payload as .json",
                data=payload_json,
                file_name=f"{device_id}_{command}.json",
                mime="application/json",
                key="download_payload",
                width="stretch",
            )

        if triggered:
            entry = {
                "timestamp": payload["timestamp"],
                "user": st.session_state.username,
                "device": device_id,
                "command": command,
                "payload": payload,
                "http_status": None,
            }

            if send_live and HAS_REQUESTS:
                try:
                    resp = requests.post(TEST_ENDPOINT, json=payload, timeout=5)
                    entry["http_status"] = resp.status_code
                    st.success(f"Payload transmitted. Endpoint responded HTTP {resp.status_code}.")
                    with st.expander("Endpoint response"):
                        st.code(resp.text[:2000], language="json")
                except Exception as exc:
                    st.warning(f"Could not reach the test endpoint ({exc}). Payload was still built.")
            else:
                st.success("JSON control payload generated (simulated dispatch).")

            st.session_state.command_log.insert(0, entry)
            append_audit(entry)

        # --- Command history ---
        st.markdown("---")
        st.markdown("**Command history**")
        st.caption(
            "Commands issued this session, plus anything persisted to "
            "`command_audit_log.jsonl` from earlier runs."
        )

        history = st.session_state.command_log or read_audit()
        if not history:
            st.caption("No commands issued yet.")
        else:
            hist_df = pd.DataFrame([
                {
                    "timestamp": e["timestamp"],
                    "device": e["device"],
                    "command": e["command"],
                    "issued_by": e["user"],
                    "result": f"HTTP {e['http_status']}" if e["http_status"] else "simulated",
                }
                for e in history
            ])
            render_table(hist_df, mono_cols=("timestamp", "device"))

            st.download_button(
                "Download command log as .json",
                data=json.dumps([e["payload"] for e in history], indent=2),
                file_name="command_log.json",
                mime="application/json",
                key="download_log",
            )

st.markdown(
    '<div class="av-footer">AV Ops Console · Python · Streamlit · '
    'JSON device control over HTTP</div>',
    unsafe_allow_html=True,
)
