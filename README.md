**Live demo:** https://av-operations-console.onrender.com

Sign in as `mgr1` / `mgr123` (Manager) or `tech1` / `tech123` (Technician).
First load can take up to a minute while the free instance wakes up.

# AV Operations Console

Sample app for the Cloud and API Automation Developer position.

Puts an AV equipment inventory and a staff shift schedule in one dashboard, limits
device control to managers, and generates JSON command payloads for AV hardware.

## Run it

Requires Python 3.10 or newer.

```bash
cd web_app
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
python app.py
```

Open http://127.0.0.1:5050 (port 5050 because macOS uses 5000 for AirPlay).

## Sign in

| Username | Password | Role | Can do |
|---|---|---|---|
| `mgr1` | `mgr123` | Manager | View data, send device commands |
| `tech1` | `tech123` | Technician | View data only |

Both are shown on the sign in page. The selector in the top bar switches between
them.

## What to try

1. Sign in as `tech1`. Device Control is locked and shows the 403 the API returns.
2. Switch to `mgr1`. Device Control unlocks.
3. Pick a device and command, then Send Command. The payload appears beside the
   builder and updates live as you change the dropdowns.

```json
{
  "command": "set_input",
  "device": "PJ-001",
  "room": "Kimmel 905",
  "ip_address": "10.20.4.11",
  "requested_by": "mgr1",
  "timestamp": "2026-07-27T17:17:26Z",
  "value": "HDMI2"
}
```

Each device only offers the commands listed in its `supported_commands` column,
and the server rejects anything outside that list.

## Access control

Permissions are in one `ROLE_PERMISSIONS` map, applied by a `require_permission`
decorator on the API. Hiding the button is not what stops a technician:

```console
$ curl -b technician_session -X POST localhost:5050/api/command \
    -d '{"device_id":"PJ-001","command":"power_on"}'

{"error":"Forbidden.",
 "detail":"The Technician role does not have 'trigger_device_command' permission.",
 "required_permission":"trigger_device_command"}
```

Passwords are SHA-256 hashed and compared in constant time.

## Data

Two CSV files in `web_app/data/`: 24 devices across 8 rooms, and 10 staff shifts.
They are read by `load_equipment()` and `load_schedules()` in `app.py`, so
switching to the Google Sheets API means replacing those two functions.

## Tests

```bash
cd web_app && python test_app.py           # 33 tests
cd apps_script_bonus && node test_code.js  # 32 tests
```

Apps Script cannot run outside Google, so `test_code.js` mocks the Google services
and runs the real functions from `Code.gs`.

## Layout

`web_app/` is the main submission. `apps_script_bonus/` is a Google Apps Script
version with the same role check, tested but not yet deployed.
`streamlit_app/` is an earlier Streamlit build.

---

Student project for a job application. Not affiliated with NYU. The NYU name and
torch mark belong to New York University.
