# Streamlit version

An earlier implementation of the same application in Streamlit. The main
submission is the Flask app in `../web_app`.

Kept in the repository because it solves the same problem on a different stack
and is covered by its own tests.

## Running it

```bash
cd streamlit_app
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
```

Opens at http://localhost:8501

## Accounts

| Username | Password | Role | Permissions |
|---|---|---|---|
| `mgr1` | `mgr123` | Manager | View data, send device commands |
| `tech1` | `tech123` | Technician | View data |

Passwords are compared as SHA-256 hashes.

## Contents

A summary bar with device counts, online and offline totals, staff on shift and
the number of devices in rooms with no coverage.

Three tabs for both data sources and the joined view. Managers get a fourth tab
that builds a JSON control payload, previews it, and optionally sends it by HTTP
POST.

Commands are recorded to `command_audit_log.jsonl`.

## Differences from the Flask version

This version uses local JSON files rather than CSV, and the data set is smaller.
Access control is applied in the Python that renders the page, so the command tab
is never produced for a technician. The Flask version enforces access control at
the API layer instead, which is the stronger arrangement, and is the reason it
became the main submission.

## Theme

The app reads the active theme through `st.context.theme` and restyles its tables
and cards to match the System, Light or Dark option in Streamlit's appearance
menu.
