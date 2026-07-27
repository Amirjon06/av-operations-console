/**
 * Test harness for Code.gs.
 *
 * Apps Script cannot run outside Google, so this file provides stand-ins for the
 * Google services Code.gs uses (Utilities, CacheService, SpreadsheetApp,
 * UrlFetchApp) and then runs the real functions from Code.gs against the sample
 * CSVs. It verifies the login, session and role-checking logic without needing a
 * Google account.
 *
 * Run:  node test_code.js
 */

const fs = require("fs");
const path = require("path");
const crypto = require("crypto");
const vm = require("vm");

// --- Google service stand-ins ---------------------------------------------

const Utilities = {
    DigestAlgorithm: { SHA_256: "SHA_256" },
    Charset: { UTF_8: "UTF_8" },
    // Apps Script returns signed bytes, so match that here.
    computeDigest(_algorithm, value, _charset) {
        const buf = crypto.createHash("sha256").update(value, "utf8").digest();
        return Array.from(buf).map((b) => (b > 127 ? b - 256 : b));
    },
    getUuid() {
        return crypto.randomUUID();
    },
};

const cacheStore = new Map();
const CacheService = {
    getScriptCache() {
        return {
            put: (key, value) => cacheStore.set(key, value),
            get: (key) => (cacheStore.has(key) ? cacheStore.get(key) : null),
        };
    },
};

// Minimal CSV reader that understands quoted fields.
function readCsv(file) {
    const text = fs.readFileSync(file, "utf8").trim();
    return text.split("\n").map((line) => {
        const cells = [];
        let cur = "";
        let inQuotes = false;
        for (const ch of line) {
            if (ch === '"') inQuotes = !inQuotes;
            else if (ch === "," && !inQuotes) { cells.push(cur); cur = ""; }
            else cur += ch;
        }
        cells.push(cur);
        return cells;
    });
}

const SHEETS = {
    AV_Equipment_Inventory: readCsv(path.join(__dirname, "sample_data/AV_Equipment_Inventory.csv")),
    Staff_Shift_Schedules: readCsv(path.join(__dirname, "sample_data/Staff_Shift_Schedules.csv")),
};

const SpreadsheetApp = {
    getActiveSpreadsheet() {
        return {
            getSheetByName(name) {
                if (!SHEETS[name]) return null;
                return { getDataRange: () => ({ getValues: () => SHEETS[name].map((r) => r.slice()) }) };
            },
        };
    },
};

let lastFetch = null;
const UrlFetchApp = {
    fetch(url, options) {
        lastFetch = { url, options };
        return { getResponseCode: () => 200, getContentText: () => "{}" };
    },
};

const HtmlService = {
    createHtmlOutputFromFile: () => ({ setTitle: () => ({ addMetaTag: () => "html" }) }),
};

// --- Load Code.gs into this context ---------------------------------------

const sandbox = {
    Utilities, CacheService, SpreadsheetApp, UrlFetchApp, HtmlService,
    console, JSON, Date, Error, String, Object, Array,
};
vm.createContext(sandbox);
vm.runInContext(fs.readFileSync(path.join(__dirname, "Code.gs"), "utf8"), sandbox);

// --- Assertions ------------------------------------------------------------

let passed = 0;
let failed = 0;

function check(label, condition, detail) {
    if (condition) {
        passed++;
        console.log("  PASS  " + label);
    } else {
        failed++;
        console.log("  FAIL  " + label + (detail ? "  [" + detail + "]" : ""));
    }
}

function expectThrows(label, fn, expectedFragment) {
    try {
        fn();
        check(label, false, "no error raised");
    } catch (err) {
        check(label, err.message.indexOf(expectedFragment) !== -1, err.message);
    }
}

console.log("\nApps Script logic tests\n");

// Authentication
console.log("Authentication");
const badLogin = sandbox.login("mgr1", "wrong");
check("wrong password is rejected", badLogin.success === false);
check("rejection carries a message", typeof badLogin.message === "string");
check("unknown user is rejected", sandbox.login("nobody", "x").success === false);

const techLogin = sandbox.login("tech1", "tech123");
check("technician can log in", techLogin.success === true);
check("technician role returned", techLogin.role === "Technician");
check("session token issued", typeof techLogin.token === "string" && techLogin.token.length > 0);

const mgrLogin = sandbox.login("mgr1", "mgr123");
check("manager can log in", mgrLogin.success === true);
check("manager role returned", mgrLogin.role === "Manager");
check("password hash never returned to client",
    JSON.stringify(mgrLogin).indexOf("passwordHash") === -1);

// Data access
console.log("\nData access");
const equipment = sandbox.getEquipment(techLogin.token);
check("technician can read equipment", Array.isArray(equipment) && equipment.length === 24,
    "got " + equipment.length);
check("rows keyed by header", equipment[0].device_id === "PJ-001", equipment[0].device_id);
check("room column present", equipment[0].room === "Kimmel 905", equipment[0].room);

const schedules = sandbox.getSchedules(techLogin.token);
check("technician can read schedules", Array.isArray(schedules) && schedules.length === 10,
    "got " + schedules.length);

expectThrows("invalid token is refused",
    () => sandbox.getEquipment("not-a-real-token"), "Not authenticated");

// Role based access control
console.log("\nRole based access control");
expectThrows("technician cannot trigger a command",
    () => sandbox.triggerDeviceCommand(techLogin.token, "PJ-001", "power_on", null),
    "Forbidden");

expectThrows("anonymous cannot trigger a command",
    () => sandbox.triggerDeviceCommand("bogus", "PJ-001", "power_on", null),
    "Not authenticated");

const result = sandbox.triggerDeviceCommand(mgrLogin.token, "PJ-001", "power_on", null);
check("manager can trigger a command", !!result && !!result.payload);

// Payload construction
console.log("\nPayload construction");
const p = result.payload;
check("command included", p.command === "power_on", p.command);
check("device included", p.device === "PJ-001", p.device);
check("ip address pulled from the sheet", p.ip_address === "10.20.4.11", p.ip_address);
check("issuing user recorded", p.issued_by === "mgr1", p.issued_by);
check("timestamp present", typeof p.timestamp === "string" && p.timestamp.length > 0);
check("no value key when none supplied", !("value" in p));
check("payload serialises to valid JSON", (() => {
    try { JSON.parse(JSON.stringify(p)); return true; } catch (e) { return false; }
})());

const withValue = sandbox.triggerDeviceCommand(mgrLogin.token, "DIS-07", "set_input", "HDMI2");
check("value included when supplied", withValue.payload.value === "HDMI2");
check("empty value omitted",
    !("value" in sandbox.triggerDeviceCommand(mgrLogin.token, "PJ-001", "power_on", "").payload));

expectThrows("unknown device rejected",
    () => sandbox.triggerDeviceCommand(mgrLogin.token, "NOPE-99", "power_on", null),
    "Unknown device");

// Network dispatch
console.log("\nNetwork dispatch");
check("HTTP request was issued", lastFetch !== null);
check("request used POST", lastFetch.options.method === "post");
check("content type is JSON", lastFetch.options.contentType === "application/json");
check("body is the JSON payload",
    JSON.parse(lastFetch.options.payload).device === "PJ-001");
check("response code returned to caller", result.httpStatus === 200, String(result.httpStatus));

console.log("\n" + passed + " passed, " + failed + " failed\n");
process.exit(failed === 0 ? 0 : 1);
