"""
Tests for the AV Operations Console API.

Covers authentication, role based access control, the spreadsheet join, device
command validation and the audit log. Uses Flask's test client, so no server
needs to be running.

Run:  python test_app.py
"""

import json
import os
import tempfile
import unittest

import app as avapp


class BaseCase(unittest.TestCase):
    def setUp(self):
        avapp.app.config["TESTING"] = True
        self.client = avapp.app.test_client()
        # Write the audit log somewhere disposable so tests do not append to the
        # real one.
        self._log_fd, self._log_path = tempfile.mkstemp(suffix=".jsonl")
        self._original_log = avapp.AUDIT_LOG_PATH
        avapp.AUDIT_LOG_PATH = self._log_path

    def tearDown(self):
        avapp.AUDIT_LOG_PATH = self._original_log
        os.close(self._log_fd)
        os.unlink(self._log_path)

    def login(self, username, password):
        return self.client.post(
            "/api/login",
            json={"username": username, "password": password},
        )

    def login_as_manager(self):
        return self.login("mgr1", "mgr123")

    def login_as_technician(self):
        return self.login("tech1", "tech123")


class TestAuthentication(BaseCase):
    def test_valid_credentials_accepted(self):
        res = self.login_as_manager()
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.get_json()["user"]["role"], "Manager")

    def test_wrong_password_rejected(self):
        self.assertEqual(self.login("mgr1", "wrong").status_code, 401)

    def test_unknown_user_rejected(self):
        self.assertEqual(self.login("nobody", "x").status_code, 401)

    def test_password_hash_never_returned(self):
        body = self.login_as_manager().get_data(as_text=True)
        self.assertNotIn("password_hash", body)
        self.assertNotIn(avapp.hash_password("mgr123"), body)

    def test_password_is_not_stored_in_plaintext(self):
        for account in avapp.USERS.values():
            self.assertNotIn("password", account)
            self.assertEqual(len(account["password_hash"]), 64)

    def test_logout_clears_session(self):
        self.login_as_manager()
        self.client.post("/api/logout")
        self.assertEqual(self.client.get("/api/session").status_code, 401)


class TestUnauthenticatedAccess(BaseCase):
    def test_data_endpoints_require_login(self):
        for path in ("/api/session", "/api/equipment", "/api/schedules",
                     "/api/operations", "/api/summary", "/api/logs"):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 401)

    def test_command_endpoint_requires_login(self):
        res = self.client.post("/api/command", json={"device_id": "PJ-001",
                                                     "command": "power_on"})
        self.assertEqual(res.status_code, 401)

    def test_dashboard_redirects_to_login(self):
        res = self.client.get("/")
        self.assertEqual(res.status_code, 302)
        self.assertIn("/login", res.headers["Location"])


class TestRoleBasedAccessControl(BaseCase):
    def test_technician_may_read_data(self):
        self.login_as_technician()
        self.assertEqual(self.client.get("/api/equipment").status_code, 200)
        self.assertEqual(self.client.get("/api/schedules").status_code, 200)

    def test_technician_may_not_trigger_commands(self):
        self.login_as_technician()
        res = self.client.post("/api/command",
                               json={"device_id": "PJ-001", "command": "power_on"})
        self.assertEqual(res.status_code, 403)
        self.assertEqual(res.get_json()["required_permission"],
                         "trigger_device_command")

    def test_manager_may_trigger_commands(self):
        self.login_as_manager()
        res = self.client.post("/api/command",
                               json={"device_id": "PJ-001", "command": "power_on"})
        self.assertEqual(res.status_code, 200)

    def test_permission_table_matches_roles(self):
        self.assertEqual(avapp.ROLE_PERMISSIONS["Technician"], {"view_data"})
        self.assertIn("trigger_device_command", avapp.ROLE_PERMISSIONS["Manager"])
        self.assertFalse(avapp.can("Technician", "trigger_device_command"))
        self.assertTrue(avapp.can("Manager", "trigger_device_command"))

    def test_unknown_role_has_no_permissions(self):
        self.assertEqual(avapp.permissions_for("Intruder"), set())

    def test_technician_denial_survives_a_forged_request(self):
        """A technician cannot gain access by sending the request directly."""
        self.login_as_technician()
        res = self.client.post(
            "/api/command",
            json={"device_id": "PJ-001", "command": "power_on",
                  "role": "Manager", "permissions": ["trigger_device_command"]},
        )
        self.assertEqual(res.status_code, 403)


class TestSpreadsheetSources(BaseCase):
    def test_equipment_loads_from_csv(self):
        equipment = avapp.load_equipment()
        self.assertEqual(len(equipment), 24)
        self.assertEqual(len({d["room"] for d in equipment}), 8)

    def test_supported_commands_parsed_into_list(self):
        device = avapp.load_equipment()[0]
        self.assertIsInstance(device["supported_commands"], list)
        self.assertIn("power_on", device["supported_commands"])

    def test_schedules_load_from_csv(self):
        self.assertEqual(len(avapp.load_schedules()), 10)

    def test_every_device_has_required_columns(self):
        required = {"device_id", "device_name", "type", "room",
                    "ip_address", "status", "supported_commands"}
        for device in avapp.load_equipment():
            self.assertTrue(required.issubset(device.keys()))


class TestOperationsJoin(BaseCase):
    def test_join_attaches_staff_to_devices(self):
        rows = avapp.build_operations_view("2026-07-27")
        self.assertEqual(len(rows), 24)
        covered = [r for r in rows if r["covered"]]
        self.assertTrue(covered)
        self.assertNotEqual(covered[0]["staff_on_duty"], "No one scheduled")

    def test_uncovered_rooms_are_detected(self):
        summary = avapp.build_summary("2026-07-27")
        self.assertIn("Silver Center 405", summary["uncovered_rooms"])

    def test_summary_counts(self):
        summary = avapp.build_summary("2026-07-27")
        self.assertEqual(summary["total_equipment"], 24)
        self.assertEqual(summary["total_rooms"], 8)
        self.assertEqual(summary["shifts_today"], 8)
        self.assertEqual(summary["alerts"], 2)

    def test_date_with_no_shifts_leaves_everything_uncovered(self):
        rows = avapp.build_operations_view("2030-01-01")
        self.assertTrue(all(not r["covered"] for r in rows))


class TestDeviceCommand(BaseCase):
    def setUp(self):
        super().setUp()
        self.login_as_manager()

    def test_payload_contains_expected_fields(self):
        res = self.client.post("/api/command",
                               json={"device_id": "PJ-001", "command": "power_on"})
        payload = res.get_json()["payload"]
        for field in ("command", "device", "device_name", "room",
                      "ip_address", "requested_by", "timestamp"):
            self.assertIn(field, payload)
        self.assertEqual(payload["command"], "power_on")
        self.assertEqual(payload["device"], "PJ-001")
        self.assertEqual(payload["requested_by"], "mgr1")

    def test_payload_is_valid_json(self):
        res = self.client.post("/api/command",
                               json={"device_id": "PJ-001", "command": "power_on"})
        json.loads(json.dumps(res.get_json()["payload"]))

    def test_value_included_when_supplied(self):
        res = self.client.post("/api/command",
                               json={"device_id": "PJ-001", "command": "set_input",
                                     "value": "HDMI2"})
        self.assertEqual(res.get_json()["payload"]["value"], "HDMI2")

    def test_value_omitted_when_not_supplied(self):
        res = self.client.post("/api/command",
                               json={"device_id": "PJ-001", "command": "power_on"})
        self.assertNotIn("value", res.get_json()["payload"])

    def test_unsupported_command_rejected(self):
        res = self.client.post("/api/command",
                               json={"device_id": "PJ-001", "command": "set_volume"})
        self.assertEqual(res.status_code, 400)
        self.assertIn("supported_commands", res.get_json())

    def test_unknown_device_rejected(self):
        res = self.client.post("/api/command",
                               json={"device_id": "NOPE-99", "command": "power_on"})
        self.assertEqual(res.status_code, 404)

    def test_command_not_transmitted_unless_requested(self):
        res = self.client.post("/api/command",
                               json={"device_id": "PJ-001", "command": "power_on"})
        self.assertFalse(res.get_json()["transmitted"])


class TestAuditLog(BaseCase):
    def test_command_is_written_to_the_audit_log(self):
        self.login_as_manager()
        self.client.post("/api/command",
                         json={"device_id": "PJ-001", "command": "power_on"})
        with open(self._log_path) as f:
            entries = [json.loads(line) for line in f if line.strip()]
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["device"], "PJ-001")
        self.assertEqual(entries[0]["user"], "mgr1")
        self.assertEqual(entries[0]["role"], "Manager")

    def test_denied_commands_are_not_logged(self):
        self.login_as_technician()
        self.client.post("/api/command",
                         json={"device_id": "PJ-001", "command": "power_on"})
        with open(self._log_path) as f:
            self.assertEqual(f.read().strip(), "")

    def test_log_endpoint_returns_entries(self):
        self.login_as_manager()
        self.client.post("/api/command",
                         json={"device_id": "PJ-001", "command": "power_on"})
        logs = self.client.get("/api/logs").get_json()["logs"]
        self.assertEqual(len(logs), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
