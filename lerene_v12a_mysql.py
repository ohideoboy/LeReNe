# ===== LERENE V12A (MySQL) - LECTURER START LECTURE + INSTITUTION NO JOIN =====
# Save as: lerene_v12a_mysql.py
# Run: python lerene_v12a_mysql.py
# Test: admin / admin123  |  lecturer / 1234  |  student / 1234
#
# Storage: MySQL / MariaDB (tables activity_events + app_state).
# Configure with environment variables:
#   LERENE_MYSQL_HOST (default 127.0.0.1)   LERENE_MYSQL_PORT (default 3306)
#   LERENE_MYSQL_USER (default root)        LERENE_MYSQL_PASSWORD (default Admin@2025)
#   LERENE_MYSQL_DATABASE (default lerene)  LERENE_PORT (default 5008)
# On first start the app creates the database/tables and, if they are empty,
# imports the existing lerene_events.sqlite3 file next to this script.
from flask import Flask, request, redirect, session, send_file, g
from contextlib import closing, contextmanager
from html import escape
from io import BytesIO
from datetime import datetime, timezone
import base64
import binascii
import hashlib
import json
import os
import re
import sqlite3
import tempfile
import threading
import time
from uuid import uuid4
from urllib.parse import urlparse
import mysql.connector
import secure_auth
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename
app = Flask(__name__)
import app_branding
app_branding.register(app, 'lerene')
app.secret_key = secure_auth.flask_secret_key('lerene', os.path.dirname(os.path.abspath(__file__)))
app.config["MAX_CONTENT_LENGTH"] = 20 * 1024 * 1024
MYSQL_HOST = os.environ.get("LERENE_MYSQL_HOST", "127.0.0.1")
MYSQL_PORT = int(os.environ.get("LERENE_MYSQL_PORT", "3306"))
MYSQL_USER = os.environ.get("LERENE_MYSQL_USER", "root")
MYSQL_PASSWORD = os.environ.get("LERENE_MYSQL_PASSWORD", "Admin@2025")
MYSQL_DATABASE = os.environ.get("LERENE_MYSQL_DATABASE", "lerene")
MYSQL_PACKET_BYTES = 64 * 1024 * 1024
try:
    secure_auth.safe_identifier(MYSQL_DATABASE)
except ValueError:
    raise SystemExit("LERENE_MYSQL_DATABASE may only contain letters, digits, and underscores.")
SQLITE_SOURCE_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "lerene_events.sqlite3")
ACTIVITY_DB_LOCK = threading.RLock()
APP_STATE_FORMAT = "lerene-app-state"
APP_STATE_VERSION = 1
BACKUP_FORMAT = "lerene-mysql-backup"
BACKUP_VERSION = 1
EVENT_COLUMNS = ("occurred_at", "actor", "role", "event_type", "method", "path",
                 "status_code", "ip_address", "os_name", "user_agent", "location")
EVENT_COLUMNS_SQL = ", ".join(secure_auth.safe_columns(EVENT_COLUMNS))
EVENT_WIDTHS = {"occurred_at": 32, "actor": 255, "role": 64, "event_type": 64,
                "method": 16, "path": 512, "ip_address": 64, "os_name": 32,
                "user_agent": 512, "location": 80}
SHOP_FILE_EXTENSIONS = {"pdf", "epub", "txt"}
RESOURCE_FILE_EXTENSIONS = {"pdf", "doc", "docx", "ppt", "pptx", "txt", "epub", "md"}
ASSIGNMENT_FILE_EXTENSIONS = RESOURCE_FILE_EXTENSIONS | {"jpg", "jpeg", "png"}
MAX_RESOURCE_FILE_BYTES = 10 * 1024 * 1024
LECTURE_MATERIAL_TYPES = ("Objectives", "Topic Notes", "Slides", "Reading", "Other")
LECTURE_MATERIAL_ORDER = ("Objectives", "Topic Notes", "Slides", "Reading", "Recorded Video", "Audio", "Other")
COUNTRY_NOT_SPECIFIED = "Not specified"
SOUTH_SUDAN = "South Sudan"
LEGACY_SOUTH_SUDAN_INSTITUTION_IDS = {"1", "2", "3", "4"}
COUNTRIES = (
    "Afghanistan", "Albania", "Algeria", "Andorra", "Angola", "Antigua and Barbuda",
    "Argentina", "Armenia", "Australia", "Austria", "Azerbaijan",
    "Bahamas", "Bahrain", "Bangladesh", "Barbados", "Belarus", "Belgium", "Belize",
    "Benin", "Bhutan", "Bolivia", "Bosnia and Herzegovina", "Botswana", "Brazil",
    "Brunei", "Bulgaria", "Burkina Faso", "Burundi",
    "Cabo Verde", "Cambodia", "Cameroon", "Canada", "Central African Republic",
    "Chad", "Chile", "China", "Colombia", "Comoros", "Congo (Democratic Republic)",
    "Congo (Republic)", "Costa Rica", "Croatia", "Cuba", "Cyprus", "Czechia",
    "Denmark", "Djibouti", "Dominica", "Dominican Republic",
    "Ecuador", "Egypt", "El Salvador", "Equatorial Guinea", "Eritrea", "Estonia",
    "Eswatini", "Ethiopia",
    "Fiji", "Finland", "France",
    "Gabon", "Gambia", "Georgia", "Germany", "Ghana", "Greece", "Grenada",
    "Guatemala", "Guinea", "Guinea-Bissau", "Guyana",
    "Haiti", "Honduras", "Hungary",
    "Iceland", "India", "Indonesia", "Iran", "Iraq", "Ireland", "Israel", "Italy",
    "Jamaica", "Japan", "Jordan",
    "Kazakhstan", "Kenya", "Kiribati", "Kuwait", "Kyrgyzstan",
    "Laos", "Latvia", "Lebanon", "Lesotho", "Liberia", "Libya", "Liechtenstein",
    "Lithuania", "Luxembourg",
    "Madagascar", "Malawi", "Malaysia", "Maldives", "Mali", "Malta",
    "Marshall Islands", "Mauritania", "Mauritius", "Mexico", "Micronesia",
    "Moldova", "Monaco", "Mongolia", "Montenegro", "Morocco", "Mozambique", "Myanmar",
    "Namibia", "Nauru", "Nepal", "Netherlands", "New Zealand", "Nicaragua", "Niger",
    "Nigeria", "North Korea", "North Macedonia", "Norway",
    "Oman",
    "Pakistan", "Palau", "Palestine", "Panama", "Papua New Guinea", "Paraguay",
    "Peru", "Philippines", "Poland", "Portugal",
    "Qatar",
    "Romania", "Russia", "Rwanda",
    "Saint Kitts and Nevis", "Saint Lucia", "Saint Vincent and the Grenadines",
    "Samoa", "San Marino", "Sao Tome and Principe", "Saudi Arabia", "Senegal",
    "Serbia", "Seychelles", "Sierra Leone", "Singapore", "Slovakia", "Slovenia",
    "Solomon Islands", "Somalia", "South Africa", "South Korea", SOUTH_SUDAN,
    "Spain", "Sri Lanka", "Sudan", "Suriname", "Sweden", "Switzerland", "Syria",
    "Taiwan", "Tajikistan", "Tanzania", "Thailand", "Timor-Leste", "Togo", "Tonga",
    "Trinidad and Tobago", "Tunisia", "Turkey", "Turkmenistan", "Tuvalu",
    "Uganda", "Ukraine", "United Arab Emirates", "United Kingdom", "United States",
    "Uruguay", "Uzbekistan",
    "Vanuatu", "Vatican City", "Venezuela", "Vietnam",
    "Yemen",
    "Zambia", "Zimbabwe",
)
# No admin is generated. It is created on first bootstrap sign-in only.
USERS = {"lecturer": {"pass": generate_password_hash("1234"), "role": "Lecturer"}, "student": {"pass": generate_password_hash("1234"), "role": "Student"}, "librarian": {"pass": generate_password_hash("1234"), "role": "Librarian"}, "author": {"pass": generate_password_hash("1234"), "role": "Author"}, "publisher": {"pass": generate_password_hash("1234"), "role": "Publisher"}}
DATA = {"institutions": [{"id": "1", "name": "Juba University", "code": "JU", "type": "University", "location": "Juba", "country": SOUTH_SUDAN}, {"id": "2", "name": "Juba College", "code": "JC", "type": "College", "location": "Juba", "country": SOUTH_SUDAN}, {"id": "3", "name": "Juba High School", "code": "JHS", "type": "High School", "location": "Juba", "country": SOUTH_SUDAN}, {"id": "4", "name": "Nile University", "code": "NU", "type": "University", "location": "Juba", "country": SOUTH_SUDAN}], "faculties": [{"id": "1", "institution_id": "1", "name": "Faculty of Science", "dean": "Dr. John"}], "departments": [{"id": "1", "faculty_id": "1", "institution_id": "1", "name": "Computer Science", "head": "Mr. Peter"}], "programmes": [{"id": "1", "department_id": "1", "faculty_id": "1", "institution_id": "1", "name": "BSc Computer Science", "duration": "4 Years", "level": "Bachelor"}], "courses_list": [{"id": "1", "programme_id": "1", "department_id": "1", "faculty_id": "1", "institution_id": "1", "code": "CSC101", "title": "Intro to Computing", "lecturer": "Dr. John", "credits": "3"}], "library": [{"id": "1", "title": "Introduction to Biology", "author": "Dr. Sarah", "cat": "Biology", "type": "Video", "desc": "Cell structure", "price": "FREE", "status": "Approved"}, {"id": "2", "title": "Algebra Audio", "author": "John Author", "cat": "Mathematics", "type": "Audio", "desc": "Algebra", "price": "FREE", "status": "Approved"}, {"id": "3", "title": "Python for Beginners", "author": "Dr. John", "cat": "Computing", "type": "Book", "desc": "Python basics", "price": "FREE", "status": "Approved"}, {"id": "4", "title": "CSC101 Notes - Week 1", "author": "Dr. John", "cat": "Computing", "type": "Note", "desc": "Lecture notes Week 1 - Intro", "price": "FREE", "status": "Approved"}, {"id": "5", "title": "Biology Lecture Video - Cells", "author": "Dr. Sarah", "cat": "Biology", "type": "Video", "desc": "Recorded lecture - Cells", "price": "FREE", "status": "Approved"}, {"id": "6", "title": "Math Notes - Algebra", "author": "John Author", "cat": "Mathematics", "type": "Note", "desc": "Algebra notes for exam", "price": "FREE", "status": "Approved"}], "halls": [{"id": "1", "name": "Main Hall A", "capacity": "200", "location": "Block A", "status": "Live", "mode": "Online"}, {"id": "2", "name": "Science Lab Hall", "capacity": "80", "location": "Block B", "status": "Live", "mode": "Online"}, {"id": "3", "name": "Hall B - Offline", "capacity": "150", "location": "Block C", "status": "Offline", "mode": "Offline"}, {"id": "4", "name": "Library Hall - Offline", "capacity": "60", "location": "Library", "status": "Offline", "mode": "Offline"}], "people": [{"id": "1", "name": "Dr. Sarah", "role": "Lecturer", "dept": "Biology"}, {"id": "2", "name": "John Author", "role": "Author", "dept": "Mathematics"}, {"id": "3", "name": "Ali Student", "role": "Student", "dept": "Computer Science"}], "courses": [{"id": "1", "code": "CSC101", "title": "Intro to Computing", "lecturer": "Dr. John", "credits": "3", "cat": "Computing", "programme_id": "1", "institution_id": "1"}, {"id": "2", "code": "BIO101", "title": "Introduction to Biology", "lecturer": "Dr. Sarah", "credits": "3", "cat": "Biology"}], "requests": [{"id": "1", "title": "Need Physics Notes", "by": "Student Ali", "status": "Pending"}], "shop": [{"id": "1", "title": "Biology Textbook", "price": "FREE", "seller": "Dr. Sarah"}]}

DATA["enrollments"] = []
DATA["evaluations"] = []
DATA["evaluation_attempts"] = []
DATA["evaluation_submissions"] = []
DATA["attendance"] = []
DATA["assignments"] = []

def encode_state_value(value):
    if isinstance(value, bytes):
        return {"__lerene_bytes__": base64.b64encode(value).decode("ascii")}
    raise TypeError("Unsupported app state value: " + type(value).__name__)

def decode_state_value(value):
    if set(value) == {"__lerene_bytes__"}:
        try:
            return base64.b64decode(value["__lerene_bytes__"], validate=True)
        except (ValueError, binascii.Error) as error:
            raise ValueError("Saved app state contains invalid binary data.") from error
    return value

def serialize_app_state():
    return json.dumps({"data": DATA, "users": USERS}, default=encode_state_value, ensure_ascii=False, separators=(",", ":"))

def decode_app_state(state_format, version, payload):
    if state_format != APP_STATE_FORMAT or version != APP_STATE_VERSION:
        raise ValueError("The app data backup format is not supported.")
    try:
        state = json.loads(payload, object_hook=decode_state_value)
    except (TypeError, ValueError, binascii.Error) as error:
        raise ValueError("The saved app data is invalid.") from error
    if not isinstance(state, dict) or set(state) != {"data", "users"}:
        raise ValueError("The saved app data has an invalid structure.")
    data = state["data"]
    users = state["users"]
    if not isinstance(data, dict) or set(data) - set(DATA):
        raise ValueError("The saved app data does not match this app version.")
    for collection in DATA:
        if collection not in data:
            # Backups saved before a collection existed are still usable.
            data[collection] = []
    if any(not isinstance(items, list) or any(not isinstance(item, dict) for item in items) for items in data.values()):
        raise ValueError("The saved app data contains an invalid collection.")
    if not isinstance(users, dict):
        raise ValueError("The saved user data has an invalid structure.")
    for username, account in users.items():
        if not isinstance(username, str) or not isinstance(account, dict):
            raise ValueError("The saved user data has an invalid account.")
        password_hash = account.get("pass")
        role = account.get("role")
        if not isinstance(password_hash, str) or not password_hash.startswith(("scrypt:", "pbkdf2:")) or not isinstance(role, str):
            raise ValueError("Saved account credentials must be password hashes.")
    # Older states that still contain the generated admin/admin123 account are
    # cleaned up in apply_app_state; no Admin account is required any more.
    return {"data": data, "users": users}

def apply_app_state(state):
    DATA.clear()
    DATA.update(state["data"])
    USERS.clear()
    USERS.update(state["users"])
    admin_name = secure_auth.admin_username()
    old_admin = USERS.get(admin_name)
    if (isinstance(old_admin, dict) and isinstance(old_admin.get("pass"), str)
            and check_password_hash(old_admin["pass"], "admin123")):
        del USERS[admin_name]
    migrate_legacy_courses()
    migrate_institution_countries()

def migrate_legacy_courses():
    # Older versions stored courses twice: DATA["courses"] (used by the app) and
    # DATA["courses_list"] (used by the institution tree). Courses now live only in
    # DATA["courses"], so fold any legacy entries in and empty the old collection.
    legacy = DATA.get("courses_list") or []
    known_ids = {course.get("id") for course in DATA["courses"]}
    for course in legacy:
        if isinstance(course, dict) and course.get("id") not in known_ids:
            DATA["courses"].append(course)
            known_ids.add(course.get("id"))
    DATA["courses_list"] = []

def migrate_institution_countries():
    # Older app states have no country on institutions. The original seeded
    # institutions are all in Juba, so label those South Sudan; anything else
    # added before this update is left for an admin to classify.
    for institution in DATA.get("institutions", []):
        if not isinstance(institution, dict):
            continue
        country = institution.get("country")
        if isinstance(country, str) and country.strip():
            institution["country"] = country.strip()
        elif str(institution.get("id")) in LEGACY_SOUTH_SUDAN_INSTITUTION_IDS:
            institution["country"] = SOUTH_SUDAN
        else:
            institution["country"] = COUNTRY_NOT_SPECIFIED

def mysql_connection_config(include_database=True):
    config = {
        "host": MYSQL_HOST,
        "port": MYSQL_PORT,
        "user": MYSQL_USER,
        "password": MYSQL_PASSWORD,
        "charset": "utf8mb4",
        "use_unicode": True,
        "connection_timeout": 10,
        "autocommit": False,
    }
    if include_database:
        config["database"] = MYSQL_DATABASE
    return config

def ensure_mysql_database():
    connection = mysql.connector.connect(**mysql_connection_config(include_database=False))
    try:
        cursor = connection.cursor()
        cursor.execute("CREATE DATABASE IF NOT EXISTS `" + MYSQL_DATABASE + "` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci")
        try:
            cursor.execute("SET GLOBAL max_allowed_packet = " + str(MYSQL_PACKET_BYTES))
        except mysql.connector.Error:
            pass  # Needs SUPER; the server may already allow larger packets.
        connection.commit()
    finally:
        connection.close()

@contextmanager
def database_connection():
    connection = mysql.connector.connect(**mysql_connection_config())
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()

def event_row_values(row):
    # Coerce a stored event into MySQL-safe values with the column widths applied.
    values = []
    for index, column in enumerate(EVENT_COLUMNS):
        value = row[index]
        if column == "status_code":
            try:
                values.append(int(value))
            except (TypeError, ValueError):
                values.append(0)
        else:
            text = "" if value is None else str(value)
            values.append(text[:EVENT_WIDTHS[column]])
    return tuple(values)

def import_sqlite_database(cursor):
    # One-time import of the previous SQLite database into MySQL.
    if not os.path.exists(SQLITE_SOURCE_PATH):
        return False
    try:
        source = sqlite3.connect(SQLITE_SOURCE_PATH)
        try:
            state_row = source.execute("SELECT format, version, payload FROM app_state WHERE id = 1").fetchone()
            events = source.execute("SELECT " + EVENT_COLUMNS_SQL + " FROM activity_events ORDER BY id").fetchall()
        finally:
            source.close()
    except sqlite3.Error:
        app.logger.exception("Could not read the SQLite database for migration")
        return False
    if state_row is None:
        return False
    try:
        decode_app_state(state_row[0], state_row[1], state_row[2])
    except ValueError as error:
        raise RuntimeError("The SQLite database contains an app state this version cannot import: " + str(error)) from error
    if events:
        cursor.executemany(
            "INSERT INTO activity_events (" + EVENT_COLUMNS_SQL + ") VALUES (" + ", ".join(["%s"] * len(EVENT_COLUMNS)) + ")",
            [event_row_values(row) for row in events],
        )
    cursor.execute(
        "INSERT INTO app_state (id, format, version, payload, updated_at) VALUES (1, %s, %s, %s, %s)",
        (state_row[0], int(state_row[1]), state_row[2], datetime.now(timezone.utc).isoformat(timespec="seconds")),
    )
    app.logger.info("Migrated %s events and the app state from %s", len(events), SQLITE_SOURCE_PATH)
    return True

def initialize_activity_log():
    ensure_mysql_database()
    with ACTIVITY_DB_LOCK, database_connection() as connection:
        cursor = connection.cursor()
        cursor.execute(
            "CREATE TABLE IF NOT EXISTS activity_events ("
            "id BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY, "
            "occurred_at VARCHAR(32) NOT NULL, "
            "actor VARCHAR(255) NOT NULL, "
            "role VARCHAR(64) NOT NULL, "
            "event_type VARCHAR(64) NOT NULL, "
            "method VARCHAR(16) NOT NULL, "
            "path VARCHAR(512) NOT NULL, "
            "status_code INT NOT NULL, "
            "ip_address VARCHAR(64) NOT NULL DEFAULT 'Unknown', "
            "os_name VARCHAR(32) NOT NULL DEFAULT 'Unknown', "
            "user_agent VARCHAR(512) NOT NULL DEFAULT '', "
            "location VARCHAR(80) NOT NULL DEFAULT 'Unknown'"
            ") ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci"
        )
        cursor.execute(
            "CREATE TABLE IF NOT EXISTS app_state ("
            "id TINYINT NOT NULL PRIMARY KEY, "
            "format VARCHAR(64) NOT NULL, "
            "version INT NOT NULL, "
            "payload LONGTEXT NOT NULL, "
            "updated_at VARCHAR(32) NOT NULL"
            ") ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci"
        )
        cursor.execute("SELECT id FROM app_state WHERE id = 1")
        if cursor.fetchone() is None:
            if not import_sqlite_database(cursor):
                cursor.execute(
                    "INSERT INTO app_state (id, format, version, payload, updated_at) VALUES (1, %s, %s, %s, %s)",
                    (APP_STATE_FORMAT, APP_STATE_VERSION, serialize_app_state(), datetime.now(timezone.utc).isoformat(timespec="seconds")),
                )

initialize_activity_log()

def load_app_state():
    with ACTIVITY_DB_LOCK, database_connection() as connection:
        cursor = connection.cursor()
        cursor.execute("SELECT format, version, payload FROM app_state WHERE id = 1")
        state_row = cursor.fetchone()
    if state_row is None:
        raise RuntimeError("The saved app state is missing from the MySQL database.")
    try:
        apply_app_state(decode_app_state(state_row[0], state_row[1], state_row[2]))
    except ValueError as error:
        raise RuntimeError("The saved app state could not be loaded: " + str(error)) from error

def persist_app_state(connection):
    payload = serialize_app_state()
    cursor = connection.cursor()
    cursor.execute("SELECT payload FROM app_state WHERE id = 1")
    current = cursor.fetchone()
    if current is None:
        raise mysql.connector.Error("The app state record is missing.")
    if current[0] != payload:
        cursor.execute(
            "UPDATE app_state SET payload = %s, updated_at = %s WHERE id = 1",
            (payload, datetime.now(timezone.utc).isoformat(timespec="seconds")),
        )

load_app_state()

def serialize_state_payload(state):
    return json.dumps(state, default=encode_state_value, ensure_ascii=False, separators=(",", ":"))

def decode_backup_payload(backup):
    # Validates a portable JSON backup and returns (state, event rows).
    if not isinstance(backup, dict) or backup.get("format") != BACKUP_FORMAT or backup.get("version") != BACKUP_VERSION:
        raise ValueError("The file is not a LeReNe MySQL backup.")
    app_state = backup.get("app_state")
    events = backup.get("activity_events")
    if not isinstance(app_state, dict) or not isinstance(events, list):
        raise ValueError("The backup is missing the app state or activity events.")
    state = decode_app_state(app_state.get("format"), app_state.get("version"), app_state.get("payload"))
    rows = []
    for event in events:
        if not isinstance(event, dict) or any(column not in event for column in EVENT_COLUMNS):
            raise ValueError("The backup contains an invalid activity event.")
        rows.append(event_row_values(tuple(event.get(column) for column in EVENT_COLUMNS)))
    return state, rows

def read_sqlite_backup(path):
    with closing(sqlite3.connect(path)) as connection:
        integrity = connection.execute("PRAGMA quick_check").fetchone()
        if not integrity or integrity[0] != "ok":
            raise ValueError("The uploaded database failed its integrity check.")
        objects = connection.execute(
            "SELECT type, name FROM sqlite_master WHERE name NOT LIKE 'sqlite_%' ORDER BY type, name"
        ).fetchall()
        if objects != [("table", "activity_events"), ("table", "app_state")]:
            raise ValueError("The file is not a complete LeReNe database backup.")
        columns = [row[1] for row in connection.execute("PRAGMA table_info(activity_events)")]
        if columns != ["id"] + list(EVENT_COLUMNS):
            raise ValueError("The Events database schema does not match this app.")
        state_columns = [row[1] for row in connection.execute("PRAGMA table_info(app_state)")]
        if state_columns != ["id", "format", "version", "payload", "updated_at"]:
            raise ValueError("The app data backup schema does not match this app.")
        state_row = connection.execute("SELECT format, version, payload FROM app_state WHERE id = 1").fetchone()
        if state_row is None:
            raise ValueError("The app data backup does not contain a saved state.")
        state = decode_app_state(state_row[0], state_row[1], state_row[2])
        events = connection.execute("SELECT " + EVENT_COLUMNS_SQL + " FROM activity_events ORDER BY id").fetchall()
    return state, [event_row_values(row) for row in events]

def parse_backup_file(path, raw_bytes):
    if raw_bytes[:16] == b"SQLite format 3\x00":
        return read_sqlite_backup(path)
    try:
        backup = json.loads(raw_bytes.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as error:
        raise ValueError("The uploaded file is not a LeReNe MySQL backup or SQLite database.") from error
    return decode_backup_payload(backup)

def replace_database(state, events):
    with ACTIVITY_DB_LOCK, database_connection() as connection:
        cursor = connection.cursor()
        cursor.execute("DELETE FROM activity_events")
        if events:
            cursor.executemany(
                "INSERT INTO activity_events (" + EVENT_COLUMNS_SQL + ") VALUES (" + ", ".join(["%s"] * len(EVENT_COLUMNS)) + ")",
                events,
            )
        cursor.execute("DELETE FROM app_state")
        cursor.execute(
            "INSERT INTO app_state (id, format, version, payload, updated_at) VALUES (1, %s, %s, %s, %s)",
            (APP_STATE_FORMAT, APP_STATE_VERSION, serialize_state_payload(state), datetime.now(timezone.utc).isoformat(timespec="seconds")),
        )
    apply_app_state(state)

def build_backup_json():
    with ACTIVITY_DB_LOCK, database_connection() as connection:
        cursor = connection.cursor()
        cursor.execute("SELECT " + EVENT_COLUMNS_SQL + " FROM activity_events ORDER BY id")
        events = cursor.fetchall()
        cursor.execute("SELECT format, version, payload FROM app_state WHERE id = 1")
        state_row = cursor.fetchone()
    if state_row is None:
        raise RuntimeError("The app state record is missing.")
    return json.dumps({
        "format": BACKUP_FORMAT,
        "version": BACKUP_VERSION,
        "exported_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "activity_events": [dict(zip(EVENT_COLUMNS, event_row_values(row))) for row in events],
        "app_state": {"format": state_row[0], "version": state_row[1], "payload": state_row[2]},
    }, ensure_ascii=False, indent=2)

def remove_temporary_file(path):
    if path and os.path.exists(path):
        try:
            os.remove(path)
        except OSError:
            app.logger.exception("Could not remove temporary Events database file")

def cur():
    u = session.get("user")
    if not u: return None
    return {"name": u, "role": USERS.get(u, {}).get("role", "Guest")}
def is_admin(u): return u and u.get("role") == "Admin"
def is_lecturer(u): return u and u.get("role") in ("Lecturer", "Admin")
def is_student(u): return u and u.get("role") == "Student"
def can_add(u): return u and u.get("role") in ("Admin", "Lecturer", "Librarian", "Author", "Publisher")
def can_manage_courses(u): return u and u.get("role") in ("Admin", "Lecturer", "Author", "Publisher")

@app.before_request
def capture_activity_actor():
    user = cur()
    g.activity_actor = user["name"] if user else "Anonymous"
    g.activity_role = user["role"] if user else "Guest"
    g.activity_location = session.get("activity_location", "Unknown")

def detect_operating_system(user_agent):
    agent = user_agent.lower()
    if "windows" in agent:
        return "Windows"
    if "iphone" in agent or "ipad" in agent or "ios" in agent:
        return "iOS"
    if "android" in agent:
        return "Android"
    if "mac os" in agent or "macintosh" in agent:
        return "macOS"
    if "linux" in agent:
        return "Linux"
    return "Unknown"

@app.after_request
def record_activity_event(response):
    if request.endpoint == "static":
        return response

    actor = g.activity_actor
    role = g.activity_role
    user_agent = (request.user_agent.string or "")[:512]
    ip_address = (request.remote_addr or "Unknown")[:64]
    os_name = detect_operating_system(user_agent)
    location = session.get("activity_location", g.activity_location)[:80]
    event_type = "Page view" if request.method == "GET" else "Action"
    redirect_statuses = (301, 302, 303, 307, 308)

    if request.endpoint == "login" and request.method == "POST":
        if response.status_code in redirect_statuses:
            actor = session.get("user", actor)
            role = USERS.get(actor, {}).get("role", role)
            event_type = "Login succeeded"
        else:
            actor = request.form.get("username", "").strip()[:100] or "Anonymous"
            role = "Unknown"
            event_type = "Login failed"
    elif request.endpoint == "register" and request.method == "POST":
        if response.status_code in redirect_statuses:
            actor = session.get("user", actor)
            role = USERS.get(actor, {}).get("role", role)
            event_type = "Account registered"
        else:
            actor = request.form.get("username", "").strip()[:100] or "Anonymous"
            role = request.form.get("role", "Unknown").strip()[:60]
            event_type = "Registration failed"
    elif request.endpoint == "logout":
        event_type = "Logged out"
    elif request.endpoint == "events_location":
        event_type = "Location shared"

    try:
        with ACTIVITY_DB_LOCK, database_connection() as connection:
            cursor = connection.cursor()
            cursor.execute(
                "INSERT INTO activity_events "
                "(occurred_at, actor, role, event_type, method, path, status_code, "
                "ip_address, os_name, user_agent, location) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                (
                    datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    actor[:255],
                    role[:64],
                    event_type[:64],
                    request.method[:16],
                    request.path[:512],
                    response.status_code,
                    ip_address[:64],
                    os_name[:32],
                    user_agent[:512],
                    location[:80],
                ),
            )
            persist_app_state(connection)
    except mysql.connector.Error:
        app.logger.exception("Could not save activity event")
    return response

def lecture_btn(u):
    # LECTURER / ADMIN = START LECTURE, STUDENT = JOIN LECTURE
    if is_lecturer(u): return "🎥 START LECTURE"
    return "🎥 JOIN LECTURE"
def deny_box(msg="View Only: Students cannot add. Only Admin / Lecturer can add."):
    return '<div class="card" style="background:#fee2e2"><p>🔒 ' + msg + '</p></div>'
def institution_options(selected_id=""):
    selected_global = ' selected' if not selected_id else ''
    options = '<option value=""' + selected_global + '>Global (not linked to an institution)</option>'
    for inst in DATA["institutions"]:
        selected = ' selected' if inst["id"] == selected_id else ''
        label = escape(str(inst.get("name", "")))
        country = inst.get("country")
        if country and country != COUNTRY_NOT_SPECIFIED:
            label += ' (' + escape(str(country)) + ')'
        options += '<option value="' + escape(str(inst["id"])) + '"' + selected + '>' + label + '</option>'
    return options
def country_options(selected_country="", include_all=False, include_unspecified=False):
    options = ""
    if include_all:
        options += '<option value=""' + (' selected' if not selected_country else '') + '>All countries</option>'
    if include_unspecified:
        selected = ' selected' if selected_country == COUNTRY_NOT_SPECIFIED else ''
        options += '<option value="' + escape(COUNTRY_NOT_SPECIFIED) + '"' + selected + '>' + escape(COUNTRY_NOT_SPECIFIED) + '</option>'
    for country in COUNTRIES:
        selected = ' selected' if country == selected_country else ''
        options += '<option value="' + escape(country) + '"' + selected + '>' + escape(country) + '</option>'
    return options
def resource_category(resource):
    category = resource.get("category") or resource.get("type", "")
    if category in ("Book", "Lecture", "Article"):
        return category
    if category in ("Note", "Audio", "Video"):
        return "Lecture"
    return "Lecture"
def resource_format(resource):
    file_format = resource.get("format", "")
    if file_format in ("Text", "Audio", "Video"):
        return file_format
    return {"Audio": "Audio", "Video": "Video"}.get(resource.get("type", ""), "Text")
def resource_material_type(resource):
    material = resource.get("material_type", "")
    if material in LECTURE_MATERIAL_ORDER:
        return material
    return {"Note": "Topic Notes", "Video": "Recorded Video", "Audio": "Audio"}.get(resource.get("type", ""), "Other")
def resource_file_extension(resource):
    filename = str(resource.get("download_filename", "") or "")
    return filename.rsplit(".", 1)[1].upper() if "." in filename else "FILE"
def read_uploaded_file(upload, allowed_extensions, description):
    # Returns (content, filename) for an attached file; (None, None) when none was sent.
    if not upload or not upload.filename:
        return None, None
    filename = secure_filename(upload.filename)
    extension = filename.rsplit(".", 1)[1].lower() if "." in filename else ""
    if not filename or extension not in allowed_extensions:
        raise ValueError("Attach " + description + ".")
    content = upload.stream.read()
    if not content:
        raise ValueError("The attached file is empty.")
    if len(content) > MAX_RESOURCE_FILE_BYTES:
        raise ValueError("Attach a file smaller than 10 MB.")
    return content, filename
def read_resource_file(upload):
    return read_uploaded_file(upload, RESOURCE_FILE_EXTENSIONS, "a PDF, DOC, DOCX, PPT, PPTX, TXT, EPUB, or MD file")
def read_assignment_file(upload):
    return read_uploaded_file(upload, ASSIGNMENT_FILE_EXTENSIONS, "a PDF, DOC, DOCX, PPT, PPTX, TXT, EPUB, MD, JPG, JPEG, or PNG file")
def resource_download_button(resource, css_class="btn dark", label="DOWNLOAD"):
    if not resource.get("download_content"):
        return '<span class="resource-tag">No file attached</span>'
    return '<a class="' + css_class + '" href="/library/' + escape(str(resource.get("id", ""))) + '/download">⬇ ' + escape(label) + ' ' + escape(resource_file_extension(resource)) + '</a>'
def hall_attendees(hall_id):
    records = [record for record in DATA["attendance"] if record.get("hall_id") == hall_id]
    return sorted(records, key=lambda record: str(record.get("joined_at", "")))
def record_hall_attendance(hall_id, user):
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    for record in DATA["attendance"]:
        if record.get("hall_id") == hall_id and record.get("user") == user["name"]:
            record["role"] = user["role"]
            record["last_seen"] = now
            return record
    record = {"hall_id": hall_id, "user": user["name"], "role": user["role"], "joined_at": now, "last_seen": now}
    DATA["attendance"].append(record)
    return record
def attendee_list_html(attendees):
    if not attendees:
        return '<p class="resource-owner">No one has joined this lecture yet.</p>'
    tags = ""
    for record in attendees:
        joined = str(record.get("joined_at", ""))[11:16]
        when = ' · joined ' + joined + ' UTC' if joined else ''
        tags += '<span class="resource-tag">👤 ' + escape(str(record.get("user", ""))) + ' (' + escape(str(record.get("role", ""))) + ')' + when + '</span>'
    return '<div class="attendee-list">' + tags + '</div>'
def lecture_resource_card(resource, user):
    resource_id = escape(str(resource.get("id", "")))
    actions = resource_download_button(resource)
    actions += '<a class="btn" href="/library">OPEN IN LIBRARY</a>'
    if can_manage_resource(resource, user):
        actions += '<a class="btn" href="/edit-resource/' + resource_id + '">EDIT / UPDATE</a>'
        actions += '<a class="btn red" href="/delete-library/' + resource_id + '">DELETE</a>'
    return ('<div class="item"><span class="resource-tag">' + escape(resource_material_type(resource)) + '</span>'
            '<span class="resource-tag">' + escape(resource_format(resource)) + '</span>'
            '<h3>' + escape(str(resource.get("title", ""))) + '</h3>'
            '<p class="resource-owner">Uploaded by ' + escape(str(resource.get("uploaded_by", "Legacy catalog"))) + '</p>'
            '<p>' + escape(str(resource.get("desc", ""))) + '</p>'
            '<div class="resource-actions">' + actions + '</div></div>')
def visible_assignments(user):
    if is_lecturer(user) or is_admin(user):
        return list(DATA["assignments"])
    return [assignment for assignment in DATA["assignments"] if assignment.get("student") == user.get("name")]
def assignment_course_label(assignment):
    course = next((x for x in DATA["courses"] if x.get("id") == assignment.get("course_id")), None)
    return str(course.get("code", "")) + ' - ' + str(course.get("title", "")) if course else ""
def assignment_hall_label(assignment):
    hall = next((x for x in DATA["halls"] if x.get("id") == assignment.get("hall_id")), None)
    return str(hall.get("name", "")) if hall else ""
def assignment_form(action, show_hall=False):
    course_options = '<option value="">No specific course</option>'
    for course in DATA["courses"]:
        course_options += '<option value="' + escape(str(course.get("id", ""))) + '">' + escape(str(course.get("code", "")) + ' - ' + str(course.get("title", ""))) + '</option>'
    hall_field = ""
    if show_hall:
        hall_options = '<option value="">No specific hall</option>'
        for hall in DATA["halls"]:
            hall_options += '<option value="' + escape(str(hall.get("id", ""))) + '">' + escape(str(hall.get("name", ""))) + '</option>'
        hall_field = '<label>Lecture hall:<select name="hall_id">' + hall_options + '</select></label>'
    return ('<form method="post" action="' + escape(action) + '" enctype="multipart/form-data">'
            '<label>Course:<select name="course_id">' + course_options + '</select></label>' + hall_field +
            '<label>Assignment title:<input name="title" required></label>'
            '<label>Notes / description:<textarea name="notes" maxlength="2000"></textarea></label>'
            '<label>Attach your work (PDF, DOC, DOCX, PPT, PPTX, TXT, EPUB, MD, JPG, PNG):<input type="file" name="assignment_file" accept=".pdf,.doc,.docx,.ppt,.pptx,.txt,.epub,.md,.jpg,.jpeg,.png"></label>'
            '<button class="btn g">⬆ UPLOAD COURSE WORK</button></form>')
def assignment_card(assignment, user):
    assignment_id = escape(str(assignment.get("id", "")))
    details = []
    if is_lecturer(user):
        details.append("Student: " + escape(str(assignment.get("student", ""))))
    course_label = assignment_course_label(assignment)
    if course_label: details.append("Course: " + escape(course_label))
    hall_label = assignment_hall_label(assignment)
    if hall_label: details.append("Hall: " + escape(hall_label))
    submitted = str(assignment.get("submitted_at", ""))
    if submitted: details.append("Submitted: " + escape(submitted.replace("T", " ")[:16]) + " UTC")
    download = '<span class="resource-tag">No file attached</span>'
    if assignment.get("download_content"):
        download = '<a class="btn dark" href="/assignments/' + assignment_id + '/download">⬇ DOWNLOAD ' + escape(resource_file_extension(assignment)) + '</a>'
    actions = download
    if isinstance(assignment.get("score"), int):
        actions += '<span class="resource-tag">Score: ' + str(assignment["score"]) + '/100</span>'
    if assignment.get("feedback"):
        actions += '<span class="resource-owner">Feedback: ' + escape(str(assignment["feedback"])) + '</span>'
    if is_admin(user) or assignment.get("student") == user.get("name"):
        actions += '<a class="btn red" href="/delete-assignment/' + assignment_id + '">DELETE</a>'
    notes = escape(str(assignment.get("notes", "")))
    return ('<div class="item"><span class="resource-tag">Course Work</span><span class="resource-tag">' + escape(str(assignment.get("status", "Submitted"))) + '</span>'
            '<h3>' + escape(str(assignment.get("title", ""))) + '</h3>'
            '<p class="resource-owner">' + ' | '.join(details) + '</p>'
            + ('<p>' + notes + '</p>' if notes else '') +
            '<div class="resource-actions">' + actions + '</div></div>')
def assignment_section(user, show_hall=False, return_to="courses"):
    assignments = visible_assignments(user)
    if not (is_student(user) or is_lecturer(user)):
        return ""
    body = '<h2 class="sec">📝 Course Work Assignments</h2>'
    if is_student(user):
        body += '<div class="card"><h2>📤 Upload Assignment / Course Work</h2><p>Submit your assignment, notes, or coursework. Only you, your lecturers, and admins can download it.</p>' + assignment_form('/api/assignment?return_to=' + return_to, show_hall=show_hall) + '</div>'
        body += '<div class="grid2">'
        for assignment in assignments: body += assignment_card(assignment, user)
        if not assignments: body += '<div class="card"><p>You have not uploaded any course work yet.</p></div>'
        body += '</div>'
    else:
        body += '<div class="grid2">'
        for assignment in assignments: body += assignment_card(assignment, user)
        if not assignments: body += '<div class="card"><p>No students have uploaded course work yet.</p></div>'
        body += '</div>'
    return body
def resource_visible_to(resource, user):
    return resource.get("status", "Approved") == "Approved" or resource.get("uploaded_by") == user.get("name")
def visible_resources(user, institution_id=""):
    return [resource for resource in DATA["library"] if (not institution_id or resource.get("institution_id") == institution_id) and resource_visible_to(resource, user)]
def user_resources(user, institution_id=""):
    username = user["name"]
    return [resource for resource in DATA["library"] if (not institution_id or resource.get("institution_id") == institution_id) and (resource.get("uploaded_by") == username or (resource.get("status", "Approved") == "Approved" and username in resource.get("recommended_by", [])))]
def can_manage_resource(resource, user):
    return is_admin(user) or resource.get("uploaded_by") == user.get("name")
def resource_form(action, selected_institution_id="", resource=None, show_material_type=False):
    item = resource or {}
    category = resource_category(item) if resource else "Book"
    file_format = resource_format(item) if resource else "Text"
    category_options = ''.join('<option' + (' selected' if option == category else '') + '>' + option + '</option>' for option in ("Book", "Lecture", "Article"))
    format_options = ''.join('<option' + (' selected' if option == file_format else '') + '>' + option + '</option>' for option in ("Text", "Audio", "Video"))
    institution_id = item.get("institution_id", selected_institution_id) if resource else selected_institution_id
    value = lambda field: escape(str(item.get(field, "") or ""))
    button_label = "SAVE CHANGES" if resource and resource.get("id") else "SUBMIT RESOURCE"
    material_type = item.get("material_type", "")
    if material_type not in LECTURE_MATERIAL_TYPES:
        material_type = "Topic Notes"
    material_field = ""
    if show_material_type:
        material_options = ''.join('<option' + (' selected' if option == material_type else '') + '>' + option + '</option>' for option in LECTURE_MATERIAL_TYPES)
        material_field = '<label>Lecture material:<select name="material_type">' + material_options + '</select></label>'
    existing_file = ""
    if resource and item.get("download_content"):
        existing_file = '<p class="resource-owner">Current file: ' + escape(str(item.get("download_filename", "file"))) + '</p><label style="display:flex;align-items:flex-start;gap:8px"><input type="checkbox" name="remove_file" value="yes" style="width:auto;margin:4px 0">Remove the current file</label>'
    file_field = '<label>Attach a file (optional: PDF, DOC, DOCX, PPT, PPTX, TXT, EPUB, MD):<input type="file" name="resource_file" accept=".pdf,.doc,.docx,.ppt,.pptx,.txt,.epub,.md"></label>' + existing_file
    return '<form method="post" action="' + escape(action) + '" enctype="multipart/form-data"><label>Institution:<select name="institution_id">' + institution_options(institution_id) + '</select></label><label>Category:<select name="category" required>' + category_options + '</select></label><label>Format:<select name="format" required>' + format_options + '</select></label>' + material_field + '<label>Title:<input name="title" value="' + value("title") + '" required></label><label>Author:<input name="author" value="' + value("author") + '"></label><label>Subject:<input name="subject" value="' + value("cat") + '"></label><label>Description:<textarea name="desc">' + value("desc") + '</textarea></label>' + file_field + '<label>Price:<select name="price"><option' + (' selected' if item.get("price", "FREE") == "FREE" else '') + '>FREE</option><option' + (' selected' if item.get("price") == "PAID" else '') + '>PAID</option></select></label><button class="btn g">' + button_label + '</button></form>'
def institution_not_found():
    body = '<div class="card"><h2>Institution not found</h2><p>This institution is no longer available.</p><a href="/institutions" class="btn">VIEW INSTITUTIONS</a></div>'
    return pg("Institution Not Found", body), 404
def resource_form_error(message, back_url):
    body = '<div class="card"><h2>Could not save item</h2><p>' + message + '</p><a href="' + back_url + '" class="btn">BACK</a></div>'
    return pg("Could Not Save Item", body), 400
def resource_not_found():
    return pg("Resource Not Found", '<div class="card"><h2>Resource not found</h2><a href="/library" class="btn">BACK TO LIBRARY</a></div>'), 404
def pg(title, body):
    u = cur(); uname = u.get("name", "") + " (" + u.get("role", "") + ")" if u else ""
    auth_links = '<a href="/logout">Logout</a>' if u else '<a href="/login">Login</a><a href="/register">Register</a>'
    events_link = '<a href="/events">Events</a>' if is_admin(u) else ''
    approvals_link = '<a href="/approvals">Approvals</a>' if can_add(u) else ''
    users_link = '<a href="/users">Users</a>' if is_admin(u) else ''
    top = '<nav class="topbar"><div class="topbar-inner"><a class="brand" href="/"><img src="/app-logo.svg" alt="" style="width:36px;height:36px;border-radius:8px;vertical-align:middle;margin-right:8px"><strong>LeReNe</strong><span>Learning Resources Network</span></a><div class="nav-links"><a href="/">Home</a><a href="/library">Library</a><a href="/halls">🏫 Lecture Halls</a><a href="/people">People</a><a href="/courses">Courses</a><a href="/evaluations">Evaluations</a>' + approvals_link + events_link + '<a href="/requests">Requests</a><a href="/shop">Shop</a><a href="/institutions">Institutions</a>' + users_link + '</div><div class="account">' + escape(uname) + ' ' + auth_links + '</div></div></nav>'
    location_capture = ""
    if u:
        location_key = hashlib.sha256(u["name"].encode("utf-8")).hexdigest()
        location_capture = (
            '<script>(()=>{const key="lerene-location-' + location_key + '";'
            'const attempted=key+"-attempted";'
            'if(sessionStorage.getItem(attempted))return;sessionStorage.setItem(attempted,"1");'
            'const send=coords=>fetch("/events/location",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(coords)})'
            '.then(response=>{if(!response.ok)console.error("Could not save location:",response.status)})'
            '.catch(error=>console.error("Could not save location:",error));'
            'const saved=localStorage.getItem(key);'
            'if(saved&&saved!=="denied"&&saved!=="unavailable"){try{send(JSON.parse(saved));return}catch(error){localStorage.removeItem(key)}}'
            'if(!navigator.geolocation){localStorage.setItem(key,"unavailable");return}'
            'navigator.geolocation.getCurrentPosition(position=>{const coords={latitude:Math.round(position.coords.latitude*100)/100,longitude:Math.round(position.coords.longitude*100)/100};localStorage.setItem(key,JSON.stringify(coords));send(coords)},()=>localStorage.setItem(key,"denied"),{enableHighAccuracy:false,timeout:10000,maximumAge:300000})'
            '})();</script>'
        )
    css = """<style>
        :root{color-scheme:light;--blue:#2563eb;--navy:#0f172a;--orange:#f97316;--muted:#64748b;--line:#e2e8f0}
        *{box-sizing:border-box}
        body{font-family:Arial,Helvetica,sans-serif;margin:0;background:#f1f5f9;color:#0f172a}
        .topbar{background:#fff;border-bottom:1px solid var(--line);box-shadow:0 2px 8px rgba(15,23,42,.04)}
        .topbar-inner{width:90%;max-width:1280px;min-height:58px;margin:0 auto;padding:10px 16px;display:flex;align-items:center;gap:20px}
        .brand{color:var(--blue);display:flex;flex-direction:column;line-height:1.05;text-decoration:none;white-space:nowrap}
        .brand span{font-size:10px;font-weight:400;color:var(--muted)}
        .brand strong{font-size:18px;font-weight:700}
        .nav-links{display:flex;align-items:center;gap:4px;flex:1;flex-wrap:nowrap}
        .nav-links a,.account a{color:#334155;text-decoration:none;font-size:13px;padding:7px 8px;border-radius:7px;white-space:nowrap}
        .nav-links a:hover,.account a:hover{color:var(--blue);background:#eff6ff}
        .account{display:flex;align-items:center;gap:3px;color:var(--muted);font-size:12px;white-space:nowrap}
        .wrap{width:70%;max-width:1280px;margin:0 auto;padding:0 16px 40px}
        .card,.dash-box{background:#fff;padding:18px;border:1px solid var(--line);border-radius:14px;margin:14px 0;box-shadow:0 3px 12px rgba(15,23,42,.035)}
        input,select,textarea{padding:11px 12px;margin:6px 0;width:100%;border:1px solid #cbd5e1;border-radius:8px;font:inherit;background:#fff}
        input:focus,select:focus,textarea:focus{outline:2px solid #bfdbfe;border-color:var(--blue)}
        button,.btn{background:var(--blue);color:#fff;padding:9px 14px;border:0;border-radius:8px;cursor:pointer;text-decoration:none;display:inline-block;font-size:13px;transition:filter .15s,transform .15s}
        button:hover,.btn:hover{filter:brightness(.94);transform:translateY(-1px)}
        button:focus-visible,.btn:focus-visible,.nav-links a:focus-visible,.account a:focus-visible{outline:3px solid #93c5fd;outline-offset:2px}
        .btn.g{background:#16a34a}.btn.o{background:#f59e0b}.btn.red{background:#ef4444}.btn.dark{background:var(--navy)}.btn.white{background:#fff;color:var(--navy)}
        .hero{background:var(--blue);color:#fff;padding:24px 22px;border-radius:14px;margin:14px 0 8px}
        .hero h1{margin:0;font-size:28px}.hero p{margin:9px 0 0;font-size:13px;opacity:.95}
        .join{background:linear-gradient(105deg,#ef4444,var(--orange));color:#fff;padding:18px 20px;border-radius:14px;margin:14px 0}
        .join h2{margin:0;font-size:19px}.join p{margin:8px 0;font-size:13px}
        .item{padding:16px;background:#fff;border:1px solid var(--line);border-radius:12px;box-shadow:0 3px 12px rgba(15,23,42,.035)}
        .item h3{margin:0;font-size:15px}.item p{color:var(--muted);font-size:13px;margin:7px 0}
        .grid2{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px;margin:10px 0}
        a{color:var(--blue)}
        h2.sec{font-size:19px;margin:22px 0 8px;display:flex;justify-content:space-between;align-items:center;gap:12px}
        h2.sec a{font-size:12px;white-space:nowrap}
        h3.sub{font-size:16px;margin:16px 0 4px;padding:10px;background:#eef2ff;border-radius:10px}
        .stat{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px;margin:14px 0}
        .stat>a{text-decoration:none;color:inherit}.stat div{height:100%;background:#fff;padding:14px;border:1px solid var(--line);border-radius:12px;text-align:center;transition:transform .15s,box-shadow .15s}
        .stat>a:hover div{transform:translateY(-2px);box-shadow:0 5px 16px rgba(15,23,42,.08)}
        .stat b{font-size:22px}
        .org-summary{display:flex;flex-wrap:wrap;gap:8px;margin:12px 0}
        .org-count{background:#eff6ff;color:#1e40af;border-radius:20px;padding:6px 10px;font-size:12px}
        .org-heading{font-size:14px;color:#334155;margin:14px 0 8px}
        .org-faculty{background:#eef2ff;border-radius:10px;padding:12px;margin:9px 0}
        .org-department{background:#f0fdf4;border-radius:8px;padding:10px;margin:8px 0}
        .org-programme{background:#fff;border:1px solid var(--line);border-radius:8px;padding:10px;margin:8px 0}
        .org-course{background:#f0f9ff;padding:8px;margin:5px 0;border-radius:6px;font-size:13px}
        .org-meta,.org-empty{color:var(--muted);font-size:13px;margin:6px 0}
        .org-button-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px;margin:12px 0}
        .org-button-card{background:#fff;border:1px solid var(--line);border-radius:11px;overflow:hidden}
        .org-button-card summary{list-style:none;cursor:pointer;display:flex;justify-content:space-between;align-items:center;gap:8px;padding:14px;background:#eff6ff;color:#1e40af;font-weight:600}
        .org-button-card summary::-webkit-details-marker{display:none}
        .org-button-card summary:after{content:"+";font-size:18px}
        .org-button-card[open] summary:after{content:"−"}
        .org-button-card summary:hover{background:#dbeafe}
        .org-button-card summary:focus-visible{outline:3px solid #93c5fd;outline-offset:-3px}
        .org-button-content{padding:8px 12px}
        @media(max-width:760px){.org-button-grid{grid-template-columns:1fr}}
        .resource-tag{display:inline-block;background:#eff6ff;color:#1e40af;border-radius:20px;padding:4px 9px;margin:2px 4px 2px 0;font-size:12px}
        .resource-owner{font-size:12px;color:var(--muted)}
        .resource-actions{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-top:10px}
        .resource-actions form{margin:0}
        .attendee-list{display:flex;flex-wrap:wrap;gap:6px;margin:8px 0}
        @media(max-width:1100px){.topbar-inner{align-items:flex-start;flex-wrap:wrap;gap:8px}.nav-links{order:3;flex-basis:100%;overflow-x:auto;padding-bottom:2px}.account{margin-left:auto}}
        @media(max-width:900px){.wrap{width:90%}}
        @media(max-width:760px){.grid2{grid-template-columns:1fr}}
        @media(max-width:520px){.wrap{width:100%;padding-left:12px;padding-right:12px}.hero{padding:20px 16px}.hero h1{font-size:24px}.join{padding:16px}.stat{grid-template-columns:repeat(2,minmax(0,1fr))}.card,.dash-box{padding:14px}}
    </style>"""
    return '<!DOCTYPE html><html><head><meta name="viewport" content="width=device-width,initial-scale=1"><title>' + escape(str(title)) + '</title><link rel="icon" type="image/svg+xml" href="/favicon.svg">' + css + '</head><body>' + top + '<div class="wrap">' + body + location_capture + '</div></body></html>'

def header(page_title, page_sub, join_title, join_sub, btn1_text="", btn1_link="", btn2_text="", btn2_link=""):
    h = '<div class="hero"><h1>' + page_title + ' - V12</h1><p>Admin / Dean / HOD Approve | Lecturer / Author / Publisher Edit | Student View + Join Hall</p>'
    if page_sub: h += '<p>' + page_sub + '</p>'
    h += '</div>'
    if not cur():
        h += '<div style="display:flex;gap:8px;margin:6px 0"><a href="/login" class="btn" style="padding:6px 12px">Login</a><a href="/register" class="btn g" style="padding:6px 12px">Register</a></div>'
    h += '<div class="join"><h2>🏫 ' + join_title + '</h2><p>' + join_sub + '</p>'
    btns = ""
    if btn1_text: btns += '<a href="' + btn1_link + '" class="btn white">' + btn1_text + '</a>'
    if btn2_text: btns += '<a href="' + btn2_link + '" class="btn dark">' + btn2_text + '</a>'
    if btns: h += '<div style="display:flex;gap:10px;flex-wrap:wrap;margin-top:10px">' + btns + '</div>'
    h += '</div>'
    return h

def lib_item(x, u, institution_id="", return_to="library"):
    resource_id = escape(str(x.get("id", "")))
    scope_query = '?institution_id=' + institution_id if institution_id else ''
    del_btn = '<a href="/delete-library/' + resource_id + scope_query + '" class="btn red">DELETE</a>' if can_manage_resource(x, u) else ''
    edit_btn = '<a href="/edit-resource/' + resource_id + scope_query + '" class="btn">EDIT / UPDATE</a>' if can_manage_resource(x, u) else ''
    open_url = '/library?institution_id=' + institution_id if institution_id else '/library'
    recommended_by = x.get("recommended_by", [])
    is_recommended = u["name"] in recommended_by
    status = x.get("status", "Approved")
    recommendation_button = ""
    if status == "Approved":
        button_label = "REMOVE RECOMMENDATION" if is_recommended else "RECOMMEND"
        button_class = "btn red" if is_recommended else "btn g"
        return_to = return_to if return_to in ("home", "library", "upload", "courses") else "library"
        recommendation_url = '/api/recommend/' + resource_id + '?return_to=' + return_to
        if institution_id: recommendation_url += '&institution_id=' + institution_id
        recommendation_button = '<form method="post" action="' + recommendation_url + '"><button class="' + button_class + '">' + button_label + '</button></form>'
    category_tag = escape(resource_category(x))
    format_tag = escape(resource_format(x))
    uploader = '<p class="resource-owner">Uploaded by ' + escape(str(x.get("uploaded_by", "Legacy catalog"))) + '</p>' if x.get("uploaded_by") else ''
    title = escape(str(x.get("title", "")))
    author = escape(str(x.get("author", "")))
    subject = escape(str(x.get("cat", "")))
    description = escape(str(x.get("desc", "")))
    price = escape(str(x.get("price", "FREE")))
    status_label = escape(str(status))
    return '<div class="item"><h3>' + title + '</h3><p>By: ' + author + ' | ' + subject + '</p><span class="resource-tag">' + category_tag + '</span><span class="resource-tag">' + format_tag + '</span><span class="resource-tag">' + status_label + '</span>' + uploader + '<p>' + description + '</p><p>No ratings yet</p><p><b style="color:#000">' + price + '</b></p><div class="resource-actions">' + resource_download_button(x, "btn dark", "DOWNLOAD") + '</div><div class="resource-actions"><a href="' + open_url + '" class="btn">OPEN LINK</a>' + recommendation_button + edit_btn + del_btn + '</div><p class="resource-owner">' + str(len(recommended_by)) + ' recommendations</p></div>'

def programme_card(programme, allow_enrollment=False):
    programme_id = str(programme.get("id", ""))
    department = next((x for x in DATA["departments"] if x.get("id") == programme.get("department_id")), None)
    faculty_id = programme.get("faculty_id") or (department.get("faculty_id") if department else "")
    faculty = next((x for x in DATA["faculties"] if x.get("id") == faculty_id), None)
    institution = next((x for x in DATA["institutions"] if x.get("id") == programme.get("institution_id")), None)
    details = []
    for label, value in (
        ("Institution", institution.get("name") if institution else ""),
        ("Faculty", faculty.get("name") if faculty else ""),
        ("Department", department.get("name") if department else ""),
        ("Duration", programme.get("duration", "")),
        ("Level", programme.get("level", "")),
    ):
        if value: details.append(label + ": " + escape(str(value)))
    courses = [x for x in DATA["courses"] if x.get("programme_id") == programme_id]
    course_details = []
    for course in courses:
        course_details.append(escape(str(course.get("code", ""))) + " - " + escape(str(course.get("title", ""))))
    course_html = '<p><b>Courses:</b> ' + ", ".join(course_details) + '</p>' if course_details else '<p class="resource-owner">No courses linked yet.</p>'
    action = '<form method="post" action="/api/enroll-programme/' + escape(programme_id) + '"><button class="btn g">ENROLL</button></form>' if allow_enrollment else ''
    return '<div class="item"><h3>🎓 ' + escape(str(programme.get("name", ""))) + '</h3><p class="resource-owner">' + ' | '.join(details) + '</p>' + course_html + action + '</div>'

def evaluation_card(evaluation, user):
    evaluation_id = escape(str(evaluation.get("id", "")))
    institution = next((x for x in DATA["institutions"] if x.get("id") == evaluation.get("institution_id")), None)
    programme = next((x for x in DATA["programmes"] if x.get("id") == evaluation.get("programme_id")), None)
    course = next((x for x in DATA["courses"] if x.get("id") == evaluation.get("course_id")), None)
    category = escape(str(evaluation.get("category", "Exams")))
    details = [
        "Institution: " + escape(str(institution.get("name", ""))) if institution else "Institution: All",
        "Programme: " + escape(str(programme.get("name", ""))) if programme else "Programme: All",
        "Course: " + escape(str(course.get("code", ""))) + " - " + escape(str(course.get("title", ""))) if course else "Course: All",
    ]
    description = escape(str(evaluation.get("description", "")))
    question_count = len(evaluation.get("questions", []))
    evaluation_type = evaluation.get("type", "Exam")
    actions = ""
    summary = str(question_count) + ' in-app questions'
    if evaluation_type == "Essay":
        summary = "Essay writing submission"
        if is_student(user):
            actions += '<a class="btn g" href="/evaluations/' + evaluation_id + '/take">WRITE ESSAY</a>'
            submission = next((x for x in reversed(DATA["evaluation_submissions"]) if x.get("student") == user["name"] and x.get("evaluation_id") == evaluation.get("id")), None)
            if submission:
                status = "Latest essay score: " + str(submission.get("score")) + "/100" if submission.get("status") == "Graded" else "Latest essay awaiting grading"
                actions += '<span class="resource-tag">' + escape(status) + '</span>'
                if submission.get("status") == "Graded" and submission.get("feedback"):
                    actions += '<span class="resource-owner">Feedback: ' + escape(str(submission["feedback"])) + '</span>'
        if is_lecturer(user):
            pending_count = sum(1 for x in DATA["evaluation_submissions"] if x.get("evaluation_id") == evaluation.get("id") and x.get("status") != "Graded")
            actions += '<a class="btn" href="/evaluations/' + evaluation_id + '/submissions">REVIEW ESSAYS (' + str(pending_count) + ')</a>'
    elif is_student(user) and question_count:
        actions += '<a class="btn g" href="/evaluations/' + evaluation_id + '/take">TAKE EVALUATION</a>'
        attempt = next((x for x in reversed(DATA["evaluation_attempts"]) if x.get("student") == user["name"] and x.get("evaluation_id") == evaluation.get("id")), None)
        if attempt:
            actions += '<span class="resource-tag">Latest score: ' + str(attempt["score"]) + '/' + str(attempt["total"]) + '</span>'
    external_url = evaluation.get("external_url", "")
    if external_url:
        actions += '<a class="btn dark" href="' + escape(str(external_url), quote=True) + '" target="_blank" rel="noopener noreferrer">JOIN EXTERNAL EVALUATION</a>'
    return '<div class="item"><span class="resource-tag">' + category + '</span><h3>' + escape(str(evaluation_type)) + ': ' + escape(str(evaluation.get("title", ""))) + '</h3><p class="resource-owner">' + ' | '.join(details) + '</p><p>' + description + '</p><p class="resource-owner">' + summary + '</p><div class="resource-actions">' + actions + '</div></div>'

def evaluation_by_id(evaluation_id):
    return next((x for x in DATA["evaluations"] if x.get("id") == evaluation_id), None)

def student_results(student_name):
    cards = {"Exams": [], "CAT": [], "Assignment": []}
    for attempt in DATA["evaluation_attempts"]:
        if attempt.get("student") != student_name: continue
        evaluation = evaluation_by_id(attempt.get("evaluation_id"))
        if not evaluation: continue
        card = "CAT" if evaluation.get("category", "Exams") == "Tests" else "Exams"
        total = attempt.get("total") or len(evaluation.get("questions", []))
        score = attempt.get("score", 0)
        percent = round(score * 100 / total) if total else None
        cards[card].append({"student": student_name, "title": str(evaluation.get("title", "")),
                            "score": str(score) + " / " + str(total), "percent": percent,
                            "detail": "CAT" if card == "CAT" else "Exam"})
    for submission in DATA["evaluation_submissions"]:
        if submission.get("student") != student_name: continue
        evaluation = evaluation_by_id(submission.get("evaluation_id"))
        if not evaluation: continue
        graded = submission.get("status") == "Graded" and isinstance(submission.get("score"), int)
        score = submission.get("score") if graded else None
        cards["Exams"].append({"student": student_name, "title": str(evaluation.get("title", "")),
                               "score": str(score) + " / 100" if graded else "Awaiting grading",
                               "percent": score if graded else None,
                               "detail": "Final exam essay" if evaluation.get("category") == "Final Exams" else "Exam essay",
                               "feedback": str(submission.get("feedback", ""))})
    for assignment in DATA["assignments"]:
        if assignment.get("student") != student_name: continue
        score = assignment.get("score")
        graded = isinstance(score, int)
        cards["Assignment"].append({"student": student_name, "title": str(assignment.get("title", "")),
                                    "score": str(score) + " / 100" if graded else "Not graded",
                                    "percent": score if graded else None,
                                    "detail": assignment_course_label(assignment),
                                    "feedback": str(assignment.get("feedback", "")),
                                    "assignment_id": str(assignment.get("id", ""))})
    return cards

def result_entry_html(entry, show_student=False):
    percent = entry.get("percent")
    color = "#16a34a" if percent is not None and percent >= 70 else "#f59e0b" if percent is not None and percent >= 50 else "#dc2626"
    bar = ""
    if percent is not None:
        width = max(0, min(100, percent))
        bar = '<div style="background:#e2e8f0;border-radius:6px;height:8px;margin:6px 0"><div style="background:' + color + ';width:' + str(width) + '%;height:8px;border-radius:6px"></div></div>'
    score_tag = '<span class="resource-tag" style="color:' + color + '">' + escape(str(entry.get("score", ""))) + '</span>'
    meta = ' · '.join(x for x in ((escape(str(entry.get("student", ""))) if show_student else ""), escape(str(entry.get("detail", "")))) if x)
    feedback = '<p class="resource-owner">Feedback: ' + escape(str(entry.get("feedback", ""))) + '</p>' if entry.get("feedback") else ''
    grading = ''
    if show_student and entry.get("assignment_id"):
        current = str(entry["percent"]) if entry["percent"] is not None else ""
        grading = ('<form method="post" action="/assignments/' + escape(entry["assignment_id"]) + '/grade" style="display:flex;gap:8px;align-items:flex-end;flex-wrap:wrap;margin-top:8px">'
                   '<label style="margin:0">Score (0-100):<input type="number" name="score" min="0" max="100" value="' + current + '" style="width:90px"></label>'
                   '<label style="margin:0">Feedback:<input name="feedback" value="' + escape(str(entry.get("feedback", ""))) + '"></label>'
                   '<button class="btn g" style="padding:8px 12px">SAVE GRADE</button></form>')
    return ('<div class="card" style="margin:8px 0"><h3 style="margin:0 0 4px">' + escape(str(entry.get("title", ""))) + '</h3>'
            + ('<p class="resource-owner">' + meta + '</p>' if meta else '')
            + '<p style="margin:4px 0">' + score_tag + '</p>' + bar + feedback + grading + '</div>')

def result_card(title, icon, entries, show_student=False):
    body = '<div class="item"><h3>' + icon + ' ' + escape(title) + ' (' + str(len(entries)) + ')</h3>'
    if not entries:
        return body + '<p class="resource-owner">No results recorded yet.</p></div>'
    for entry in entries:
        body += result_entry_html(entry, show_student)
    return body + '</div>'

def results_section(user):
    if is_student(user):
        cards = student_results(user["name"])
        show_student = False
        intro = 'Your scores across exams, CATs, and assignments.'
    elif is_lecturer(user):
        names = []
        for collection in ("evaluation_attempts", "evaluation_submissions", "assignments"):
            for record in DATA[collection]:
                name = record.get("student", "")
                if name and name not in names: names.append(name)
        cards = {"Exams": [], "CAT": [], "Assignment": []}
        for name in names:
            student_cards = student_results(name)
            for key in cards: cards[key].extend(student_cards[key])
        show_student = True
        intro = 'Scores for every student who has submitted an exam, CAT, or assignment. Grade course work directly from the Assignment card.'
    else:
        return ""
    body = '<h2 class="sec">📊 Results</h2><p class="resource-owner">' + intro + '</p><div class="grid2">'
    for title, icon in (("Exams", "📝"), ("CAT", "🧮"), ("Assignment", "📚")):
        body += result_card(title, icon, cards[title], show_student)
    return body + '</div>'

@app.route('/')
def home():
    u = cur()
    if not u: return redirect('/login')
    lb = lecture_btn(u)
    resources = visible_resources(u)
    body = header('LeReNe', 'Dashboard - Library, People, Courses, Institutions', 'Lecture Hall - JOIN NOW', 'Live Camera + Recorded Lectures', '📖 VIEW LIBRARY', '/library', lb, '/live-hall')
    body += '<div class="stat"><a href="/library" style="text-decoration:none;color:#000"><div>📖<br><b>' + str(len(resources)) + '</b><br><span style="color:#666;font-size:12px">Library</span></div></a><a href="/people" style="text-decoration:none;color:#000"><div>👥<br><b>' + str(len(DATA["people"])) + '</b><br><span style="color:#666;font-size:12px">People</span></div></a><a href="/courses" style="text-decoration:none;color:#000"><div>📚<br><b>' + str(len(DATA["courses"])) + '</b><br><span style="color:#666;font-size:12px">Courses</span></div></a><a href="/institutions" style="text-decoration:none;color:#000"><div>🏛️<br><b>' + str(len(DATA["institutions"])) + '</b><br><span style="color:#666;font-size:12px">Institutions</span></div></a></div>'
    if is_student(u):
        enrolled_ids = {x["programme_id"] for x in DATA["enrollments"] if x["student"] == u["name"]}
        enrolled = [x for x in DATA["programmes"] if x["id"] in enrolled_ids]
        available = [x for x in DATA["programmes"] if x["id"] not in enrolled_ids]
        body += '<h2 class="sec">🎓 Enrolled Programmes</h2><div class="grid2">'
        for programme in enrolled: body += programme_card(programme)
        if not enrolled: body += '<div class="card"><p>You have not enrolled in a programme yet.</p></div>'
        body += '</div><h3 class="sub">Available Programmes</h3><div class="grid2">'
        for programme in available: body += programme_card(programme, allow_enrollment=True)
        if not available: body += '<div class="card"><p>There are no additional programmes to enroll in.</p></div>'
        body += '</div>'
    body += '<h2 class="sec">📖 Library <a href="/library">View All →</a></h2><div class="grid2">'
    for x in resources[:2]: body += lib_item(x, u, return_to="home")
    body += '</div><h2 class="sec">👥 People <a href="/people">View All →</a></h2><div class="grid2">'
    for p in DATA["people"][:2]: body += '<div class="item"><h3>👤 ' + escape(str(p.get("name", ""))) + '</h3><p>' + escape(str(p.get("role", ""))) + ' | ' + escape(str(p.get("dept", ""))) + '</p><p>No ratings yet</p><span class="btn o" style="font-size:11px;padding:5px 10px">VIEW PROFILE</span><p><b>FREE</b></p><a href="/people" class="btn" style="font-size:12px">OPEN LINK</a></div>'
    body += '</div><h2 class="sec">📚 Courses <a href="/courses">View All →</a></h2><div class="grid2">'
    for c in DATA["courses"][:2]: body += '<div class="item"><h3>' + escape(str(c.get("code", ""))) + ' - ' + escape(str(c.get("title", ""))) + '</h3><p>Lecturer: ' + escape(str(c.get("lecturer", ""))) + ' | Credits: ' + escape(str(c.get("credits", ""))) + '</p><p>No ratings yet</p><span class="btn o" style="font-size:11px;padding:5px 10px">WATCH</span><p><b>FREE</b></p><a href="/courses" class="btn" style="font-size:12px">📋 VIEW COURSE OUTLINE</a> <a href="/live-hall" class="btn dark" style="font-size:12px">' + lb + '</a></div>'
    body += '</div><h2 class="sec">🏛️ Institutions <a href="/institutions">View All →</a></h2>'
    for inst in DATA["institutions"][:2]: body += '<div class="dash-box"><h3 style="margin:0">' + escape(str(inst.get("name", ""))) + ' (' + escape(str(inst.get("code", ""))) + ')</h3><p style="color:#666;font-size:13px">' + escape(str(inst.get("type", ""))) + ' | ' + escape(str(inst.get("location", ""))) + ' | 🌍 ' + escape(str(inst.get("country") or COUNTRY_NOT_SPECIFIED)) + '</p><a href="/institutions" class="btn" style="font-size:12px">OPEN LINK</a></div>'
    return pg("Home - Dashboard V12", body)

def _ensure_bootstrap_admin():
    name = secure_auth.admin_username()
    record = USERS.get(name)
    if record and not record.get("must_change_password"):
        return False  # real password already set: bootstrap secret is disabled
    if not record:
        USERS[name] = {"pass": secure_auth.random_password_hash(),
                       "role": "Admin", "must_change_password": True}
    else:
        record["role"] = "Admin"
        record["must_change_password"] = True
    with ACTIVITY_DB_LOCK, database_connection() as connection:
        persist_app_state(connection)
    return True

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        u = request.form.get('username', '').strip(); p = request.form.get('password', '').strip()
        if u in USERS and isinstance(USERS[u].get("pass"), str) and check_password_hash(USERS[u]["pass"], p):
            session['user'] = u
            if USERS[u].get('must_change_password'): session['must_change_password'] = True
            return redirect('/set-password' if USERS[u].get('must_change_password') else '/')
        if secure_auth.is_bootstrap_login(u, p) and _ensure_bootstrap_admin():
            session['user'] = secure_auth.admin_username()
            session['must_change_password'] = True
            return redirect('/set-password')
        return pg("Login", '<div class="card" style="text-align:center"><h2 style="color:red">Wrong login</h2><a href="/login" class="btn">Try Again</a></div>')
    body = header('LeReNe', 'Login Page', 'Lecture Hall - JOIN NOW', 'Login to View Library or Start Lecture', '📖 VIEW LIBRARY', '/library', '🎥 START LECTURE', '/live-hall')
    body += '<div class="card" style="max-width:420px;margin:20px auto;text-align:center"><h2>Login</h2><form method="post" action="/login"><input name="username" placeholder="admin" required><input name="password" type="password" placeholder="Password" required><button class="btn" style="width:100%">LOGIN</button></form><p style="color:#666;font-size:13px">Admin: sign in with your bootstrap secret. Demo accounts: lecturer, student, librarian, author, publisher (ask an admin for the password).</p><p><a href="/register">No account? Register</a></p></div>'
    return pg("Login", body)
@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        u = request.form.get('username', '').strip(); p = request.form.get('password', '').strip()
        r = secure_auth.safe_role(request.form.get('role', 'Student'),
                                  ("Student", "Lecturer", "Author", "Publisher")) or 'Student'
        if not u or not p: return pg("Register", '<div class="card"><p>Fill all fields</p><a href="/register" class="btn">Back</a></div>')
        if u in USERS: return pg("Register", '<div class="card"><p>Username already exists</p><a href="/register" class="btn">Back</a></div>')
        USERS[u] = {"pass": generate_password_hash(p), "role": r}; session['user'] = u; return redirect('/')
    body = header('LeReNe', 'Register Page', 'Lecture Hall - JOIN NOW', 'Create Account to Learn', '📖 VIEW LIBRARY', '/library', '🎥 START LECTURE', '/live-hall')
    body += '<div class="card" style="max-width:420px;margin:20px auto;text-align:center"><h2>Register</h2><form method="post" action="/register"><input name="username" placeholder="Choose username" required><input name="password" type="password" placeholder="Choose password" required><select name="role"><option>Student</option><option>Lecturer</option><option>Author</option><option>Publisher</option></select><button class="btn g" style="width:100%">REGISTER</button></form><p><a href="/login">Already have account? Login</a></p></div>'
    return pg("Register", body)
@app.route('/logout')
def logout(): session.clear(); return redirect('/login')
@app.route('/set-password', methods=['GET', 'POST'])
def set_password():
    if not session.get('must_change_password'): return redirect('/')
    name = session.get('user'); record = USERS.get(name)
    if not record or not record.get('must_change_password'): return redirect('/')
    error = ''
    if request.method == 'POST':
        new = request.form.get('new_password', '')
        if new != request.form.get('confirm_password', ''): error = 'Passwords do not match'
        else: error = secure_auth.password_problem(new)
        if not error:
            record['pass'] = secure_auth.hash_password(new)
            record['must_change_password'] = False
            with ACTIVITY_DB_LOCK, database_connection() as connection:
                persist_app_state(connection)
            session.pop('must_change_password', None)
            return redirect('/')
    return secure_auth.password_change_page('Set Administrator Password', '/set-password', error)

@app.route('/events')
def events():
    u = cur()
    if not u: return redirect('/login')
    if not is_admin(u):
        return pg("Access Denied", '<div class="card"><h2>Admin access required</h2><p>The Events page is only available to Admin accounts.</p></div>'), 403

    with ACTIVITY_DB_LOCK, database_connection() as connection:
        cursor = connection.cursor()
        cursor.execute("SELECT COUNT(*) FROM activity_events")
        total = cursor.fetchone()[0]
        cursor.execute(
            "SELECT occurred_at, actor, role, event_type, method, path, status_code, "
            "ip_address, os_name, user_agent, location "
            "FROM activity_events ORDER BY id DESC LIMIT 250"
        )
        records = cursor.fetchall()

    body = header("Events", "Stored app activity and device details", "Events", "Latest activity", "🏠 DASHBOARD", "/")
    if request.args.get("restored") == "1":
        body += '<div class="card" style="background:#dcfce7"><p>Database and app data restored successfully.</p></div>'
    body += '<div class="card"><h2>Recent Events (' + str(total) + ')</h2><p>Showing the most recent 250 events from MySQL. Passwords and form contents are not stored. IP address, OS, and User-Agent are recorded locally. Approximate coordinates are rounded and stored only after browser permission is granted; no third-party location service is used.</p>'
    if records:
        body += '<div style="overflow-x:auto"><table style="width:100%;border-collapse:collapse;font-size:13px"><thead><tr><th style="text-align:left;padding:8px">Time (UTC)</th><th style="text-align:left;padding:8px">User</th><th style="text-align:left;padding:8px">Role</th><th style="text-align:left;padding:8px">Event</th><th style="text-align:left;padding:8px">Request</th><th style="text-align:left;padding:8px">Status</th><th style="text-align:left;padding:8px">IP Address</th><th style="text-align:left;padding:8px">OS</th><th style="text-align:left;padding:8px">Location</th><th style="text-align:left;padding:8px">User-Agent</th></tr></thead><tbody>'
        for occurred_at, actor, role, event_type, method, path, status_code, ip_address, os_name, user_agent, location in records:
            body += '<tr><td style="padding:8px;border-top:1px solid #e2e8f0">' + escape(str(occurred_at)) + '</td><td style="padding:8px;border-top:1px solid #e2e8f0">' + escape(str(actor)) + '</td><td style="padding:8px;border-top:1px solid #e2e8f0">' + escape(str(role)) + '</td><td style="padding:8px;border-top:1px solid #e2e8f0">' + escape(str(event_type)) + '</td><td style="padding:8px;border-top:1px solid #e2e8f0">' + escape(str(method)) + ' ' + escape(str(path)) + '</td><td style="padding:8px;border-top:1px solid #e2e8f0">' + escape(str(status_code)) + '</td><td style="padding:8px;border-top:1px solid #e2e8f0">' + escape(str(ip_address)) + '</td><td style="padding:8px;border-top:1px solid #e2e8f0">' + escape(str(os_name)) + '</td><td style="padding:8px;border-top:1px solid #e2e8f0">' + escape(str(location)) + '</td><td style="padding:8px;border-top:1px solid #e2e8f0;word-break:break-all">' + escape(str(user_agent)) + '</td></tr>'
        body += '</tbody></table></div>'
    else:
        body += '<p>No events have been recorded yet.</p>'
    body += '</div>'
    body += '<div class="grid2"><div class="card"><h2>Database Backup</h2><p>Download the Events log and the app data from MySQL, including resources, accounts, people, courses, and evaluations. Account passwords are stored as hashes.</p><a href="/events/backup" class="btn">DOWNLOAD BACKUP</a></div>'
    body += '<div class="card"><h2>Restore Database</h2><p>Restore a complete LeReNe MySQL backup (JSON) or a legacy SQLite database. This replaces the current Events log and app data. Device location is saved only after the user grants browser permission.</p><form method="post" action="/events/restore" enctype="multipart/form-data"><label>Backup file:<input type="file" name="backup_file" accept=".json,.sqlite3,.db" required></label><label style="display:flex;align-items:flex-start;gap:8px"><input type="checkbox" name="confirm_restore" value="yes" required style="width:auto;margin:4px 0">I understand that this replaces the current database and app data.</label><button class="btn red">RESTORE DATABASE</button></form></div></div>'
    return pg("Events - V12", body)

@app.route('/events/backup')
def backup_events():
    u = cur()
    if not u: return redirect('/login')
    if not is_admin(u):
        return pg("Access Denied", '<div class="card"><h2>Admin access required</h2><p>Only Admin accounts can back up the Events database.</p></div>'), 403

    try:
        backup_bytes = build_backup_json().encode("utf-8")
    except (mysql.connector.Error, RuntimeError):
        app.logger.exception("Could not create MySQL backup")
        return pg("Backup Failed", '<div class="card"><p>The MySQL database backup could not be created.</p><a href="/events" class="btn">BACK TO EVENTS</a></div>'), 500

    filename = "lerene-mysql-" + datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S") + ".json"
    return send_file(BytesIO(backup_bytes), mimetype="application/json", as_attachment=True, download_name=filename)

@app.route('/events/location', methods=['POST'])
def events_location():
    if not cur(): return redirect('/login')
    payload = request.get_json()
    if not isinstance(payload, dict):
        return "Invalid location data", 400
    latitude = payload.get("latitude")
    longitude = payload.get("longitude")
    if isinstance(latitude, bool) or isinstance(longitude, bool) or not isinstance(latitude, (int, float)) or not isinstance(longitude, (int, float)):
        return "Invalid location data", 400
    if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
        return "Invalid location data", 400
    session["activity_location"] = "{:.2f}, {:.2f}".format(round(latitude, 2), round(longitude, 2))
    return "", 204

@app.route('/events/restore', methods=['POST'])
def restore_events():
    u = cur()
    if not u: return redirect('/login')
    if not is_admin(u):
        return pg("Access Denied", '<div class="card"><h2>Admin access required</h2><p>Only Admin accounts can restore the Events database.</p></div>'), 403

    request.max_content_length = 512 * 1024 * 1024
    upload = request.files.get("backup_file")
    if not upload or not upload.filename:
        return pg("Restore Failed", '<div class="card"><p>Select a database backup file.</p><a href="/events" class="btn">BACK TO EVENTS</a></div>'), 400
    if request.form.get("confirm_restore") != "yes":
        return pg("Restore Failed", '<div class="card"><p>Confirm that you want to replace the current database and app data.</p><a href="/events" class="btn">BACK TO EVENTS</a></div>'), 400

    restore_path = None
    try:
        file_descriptor, restore_path = tempfile.mkstemp(prefix=".lerene-restore-", suffix=".upload")
        os.close(file_descriptor)
        upload.save(restore_path)
        with open(restore_path, "rb") as uploaded_file:
            raw_bytes = uploaded_file.read()
        restored_state, restored_events = parse_backup_file(restore_path, raw_bytes)
        replace_database(restored_state, restored_events)
        restore_path = None
    except ValueError as error:
        return pg("Restore Failed", '<div class="card"><p>' + escape(str(error)) + '</p><a href="/events" class="btn">BACK TO EVENTS</a></div>'), 400
    except mysql.connector.Error as error:
        app.logger.warning("Rejected an invalid LeReNe backup: %s", error)
        return pg("Restore Failed", '<div class="card"><p>The uploaded file is not a valid LeReNe backup.</p><a href="/events" class="btn">BACK TO EVENTS</a></div>'), 400
    except OSError:
        app.logger.exception("Could not restore the MySQL database backup")
        return pg("Restore Failed", '<div class="card"><p>The database could not be restored.</p><a href="/events" class="btn">BACK TO EVENTS</a></div>'), 500
    finally:
        remove_temporary_file(restore_path)
    return redirect('/events?restored=1')

@app.route('/library')
def library():
    u = cur()
    if not u: return redirect('/login')
    institution_id = request.args.get("institution_id", "")
    institution = next((x for x in DATA["institutions"] if x["id"] == institution_id), None) if institution_id else None
    if institution_id and not institution: return institution_not_found()
    resources = visible_resources(u, institution_id)
    library_url = '/library?institution_id=' + institution_id if institution_id else '/library'
    publish_url = '/upload?institution_id=' + institution_id if institution_id else '/upload'
    page_title = 'Library - ' + escape(str(institution.get("name", ""))) if institution else 'Library'
    body = header(page_title, 'Library: Books, Articles, Videos, Audio, Notes + Lecture Materials', 'Library', 'Browse Books, Videos, Audio, Notes - Or Publish', '📖 VIEW LIBRARY', library_url, '📤 PUBLISH', publish_url)
    heading = 'Resources for ' + escape(str(institution.get("name", ""))) if institution else 'All approved resources'
    body += '<h2 class="sec">📖 ' + heading + '</h2>'
    for category, category_title in (("Book", "📚 Books"), ("Lecture", "🎓 Lectures"), ("Article", "📰 Articles")):
        category_resources = [x for x in resources if resource_category(x) == category]
        body += '<h2 class="sec">' + category_title + ' (' + str(len(category_resources)) + ')</h2><div class="grid2">'
        for x in category_resources: body += lib_item(x, u, institution_id)
        if not category_resources: body += '<div class="card"><p>No resources in this category yet.</p></div>'
        body += '</div>'
    if can_add(u): body += '<div class="card"><h2>Submit a Resource</h2>' + resource_form("/api/upload", institution_id) + '</div>'
    else: body += deny_box("Students cannot upload lecture materials. View only.")
    return pg("Library - V12", body)

@app.route('/halls')
def halls():
    u = cur()
    if not u: return redirect('/login')
    lb = lecture_btn(u)
    body = header('Lecture Halls', 'Halls: Online, Offline, Live Hall, Recorded Lectures', 'Lecture Hall - JOIN NOW', 'Live Camera + Recorded Lectures', '📴 OFFLINE', '/halls', lb, '/live-hall')
    online = [h for h in DATA["halls"] if h.get("mode") == "Online" or h.get("status") == "Live"]; offline = [h for h in DATA["halls"] if h.get("mode") == "Offline" or h.get("status") == "Offline"]
    del_btn = lambda hid: ' <a href="/delete-hall/' + hid + '" class="btn red" style="font-size:12px">DELETE</a>' if can_add(u) else ''
    body += '<h2 class="sec">📹 Live Videos - Online Halls (' + str(len(online)) + ') <a href="/live-hall">Go Live →</a></h2><div class="grid2">'
    for h in online:
        hall_id = escape(str(h.get("id", "")))
        attendees = hall_attendees(str(h.get("id", "")))
        body += '<div class="item"><h3>🟢 ' + escape(str(h.get("name", ""))) + ' - ONLINE</h3><p>Capacity: ' + escape(str(h.get("capacity", ""))) + ' | ' + escape(str(h.get("location", ""))) + ' | ' + escape(str(h.get("status", ""))) + '</p><p>Live Now</p><span class="btn g" style="font-size:11px;padding:5px 10px">● ONLINE</span><p><b>FREE</b></p><h3 class="sub">👥 Attendees (' + str(len(attendees)) + ')</h3>' + attendee_list_html(attendees) + '<a href="/live-hall?hall_id=' + hall_id + '" class="btn dark" style="font-size:12px">' + lb + '</a> <a href="/library" class="btn" style="font-size:12px">📖 VIEW LIBRARY</a>' + del_btn(hall_id) + '</div>'
    if not online: body += '<div class="card"><p>No live halls are running right now.</p></div>'
    body += '</div><h2 class="sec">🔴 Offline Halls (' + str(len(offline)) + ') <a href="/library">Watch Recorded →</a></h2><div class="grid2">'
    for h in offline: body += '<div class="item"><h3>🔴 ' + escape(str(h.get("name", ""))) + ' - OFFLINE</h3><p>Capacity: ' + escape(str(h.get("capacity", ""))) + ' | ' + escape(str(h.get("location", ""))) + ' | ' + escape(str(h.get("status", ""))) + '</p><p>Recorded Lectures Available</p><span class="btn o" style="font-size:11px;padding:5px 10px">OFFLINE</span><p><b>FREE</b></p><a href="/library" class="btn" style="font-size:12px">📹 OFFLINE VIDEOS</a> <a href="/library" class="btn" style="font-size:12px">📝 NOTES</a>' + del_btn(escape(str(h.get("id", "")))) + '</div>'
    body += '</div>'
    lecture_resources = [x for x in visible_resources(u) if resource_category(x) == "Lecture"]
    body += '<h2 class="sec">📎 Current Lecture Resources <a href="/library">View Library →</a></h2>'
    if lecture_resources:
        for material in LECTURE_MATERIAL_ORDER:
            grouped = [x for x in lecture_resources if resource_material_type(x) == material]
            if not grouped: continue
            body += '<h3 class="sub">' + escape(material) + ' (' + str(len(grouped)) + ')</h3><div class="grid2">'
            for resource in grouped: body += lecture_resource_card(resource, u)
            body += '</div>'
    else:
        body += '<div class="card"><p>No lecture resources are available yet. Lecturers and authors can add objectives, topic notes, and slides below.</p></div>'
    if can_add(u):
        body += '<div class="card"><h2>📤 Add Lecture Resource</h2><p>Submit objectives, topic notes, or slides for the current lecture. Non-admin submissions need approval before appearing in the shared Library.</p>' + resource_form("/api/upload?return_to=halls", resource={"category": "Lecture"}, show_material_type=True) + '</div>'
    else:
        body += deny_box("Students cannot upload lecture resources. You can view and download approved materials.")
    if can_add(u): body += '<div class="card"><h2>Add Hall</h2><form method="post" action="/api/hall">Hall Name:<input name="name" required> Capacity:<input name="capacity"> Location:<input name="location"> Mode:<select name="mode"><option>Online</option><option>Offline</option></select> <button class="btn g">ADD HALL</button></form></div>'
    else: body += deny_box("Students cannot add Lecture Hall. You can only JOIN LECTURE.")
    body += assignment_section(u, show_hall=True, return_to="halls")
    return pg("Halls - V12", body)

@app.route('/live-hall')
def live_hall():
    u = cur()
    if not u: return redirect('/login')
    hall_id = request.args.get("hall_id", "")
    hall = next((h for h in DATA["halls"] if h.get("id") == hall_id), None) if hall_id else None
    if hall_id and not hall:
        return pg("Lecture Hall Not Found", '<div class="card"><h2>Lecture hall not found</h2><p>This hall is no longer available.</p><a href="/halls" class="btn">BACK TO HALLS</a></div>'), 404
    if not hall:
        hall = next((h for h in DATA["halls"] if h.get("mode") == "Online" or h.get("status") == "Live"), None)
        hall_id = str(hall.get("id", "")) if hall else ""
    record_hall_attendance(hall_id, u)
    attendees = hall_attendees(hall_id)
    hall_name = escape(str(hall.get("name", ""))) if hall else "Live Hall"
    lb = lecture_btn(u)
    body = header('Live Lecture Hall', escape(hall_name), 'Live Lecture', 'You are in Live Lecture - Camera ON', '📖 VIEW LIBRARY', '/library', lb, '/live-hall')
    body += '<div class="card" style="text-align:center"><h2>📹 Live Video - ' + hall_name + '</h2><div style="background:#000;color:#fff;padding:60px;border-radius:12px">Camera Preview</div><br><button class="btn" onclick="startCam()">📹 Start Camera</button> <button class="btn o" onclick="alert(\'Hand Raised ✋\')">✋ Raise Hand</button><video id="v" autoplay playsinline style="width:100%;max-width:600px;margin-top:12px;display:none"></video><script>async function startCam(){try{let s=await navigator.mediaDevices.getUserMedia({video:true,audio:true});let v=document.getElementById("v");v.style.display="block";v.srcObject=s;}catch(e){alert("Camera blocked: "+e)}}</script></div>'
    body += '<div class="card"><h2>👥 Attendees (' + str(len(attendees)) + ')</h2>' + attendee_list_html(attendees) + '<form method="post" action="/api/leave-hall"><input type="hidden" name="hall_id" value="' + escape(hall_id) + '"><button class="btn red">LEAVE LECTURE</button></form></div>'
    body += '<div class="card"><h2>💬 Live Chat</h2><div id="chat" style="background:#f8fafc;padding:10px;height:120px;overflow:auto">Welcome to Live Hall...</div><div style="display:flex;gap:6px"><input id="msg" placeholder="Type message..."><button class="btn" onclick="sendMsg()">Send</button></div><script>function sendMsg(){let m=document.getElementById("msg").value;if(!m) return;document.getElementById("chat").innerHTML+="<div><b>You:</b> "+m+"</div>";document.getElementById("msg").value=""}</script></div>'
    return pg("Live Hall - V12", body)

@app.route('/api/leave-hall', methods=['POST'])
def api_leave_hall():
    u = cur()
    if not u: return redirect('/login')
    hall_id = request.form.get("hall_id", "")
    DATA["attendance"] = [record for record in DATA["attendance"] if not (record.get("hall_id") == hall_id and record.get("user") == u["name"])]
    return redirect('/halls')
@app.route('/upload')
def upload():
    u = cur()
    if not u: return redirect('/login')
    institution_id = request.args.get("institution_id", "")
    institution = next((x for x in DATA["institutions"] if x["id"] == institution_id), None) if institution_id else None
    if institution_id and not institution: return institution_not_found()
    resources = user_resources(u, institution_id)
    page_title = 'Upload - ' + escape(str(institution.get("name", ""))) if institution else 'Upload'
    upload_url = '/upload?institution_id=' + institution_id if institution_id else '/upload'
    library_url = '/library?institution_id=' + institution_id if institution_id else '/library'
    body = header(page_title, 'Upload: Book, Article, Video, Audio, Note', 'Upload Resources', 'Upload to Library, View Your Uploads', '📁 VIEW UPLOADS', upload_url, '📤 PUBLISH', library_url)
    if can_add(u): body += '<div class="card"><h2>⬆️ Submit a Resource</h2>' + resource_form("/api/upload", institution_id) + '</div>'
    else: body += deny_box("Students cannot upload. You can View Uploads, View Library, Join Lecture.")
    uploads_heading = 'My Contributions'
    body += '<h2 class="sec">' + uploads_heading + '</h2><div class="grid2">'
    for x in resources: body += lib_item(x, u, institution_id, "upload")
    if not resources: body += '<div class="card"><p>You have not uploaded or recommended resources' + (' for this institution' if institution else '') + ' yet.</p></div>'
    body += '</div>'
    return pg("Upload - V12", body)

@app.route('/edit-resource/<rid>', methods=['GET', 'POST'])
def edit_resource(rid):
    u = cur()
    if not u: return redirect('/login')
    resource = next((x for x in DATA["library"] if x.get("id") == rid), None)
    if not resource: return resource_not_found()
    if not can_manage_resource(resource, u):
        return pg("Access Denied", '<div class="card"><h2>Access denied</h2><p>Only the submitter or an admin can edit this resource.</p></div>'), 403
    institution_id = request.args.get("institution_id", "")
    if institution_id and not any(x["id"] == institution_id for x in DATA["institutions"]):
        return institution_not_found()
    action = '/edit-resource/' + rid + ('?institution_id=' + institution_id if institution_id else '')
    if request.method == 'POST':
        institution_id = request.form.get("institution_id", "").strip()
        if institution_id and not any(x["id"] == institution_id for x in DATA["institutions"]):
            return resource_form_error("Select a valid institution or choose the global option.", action)
        category = request.form.get("category", "").strip()
        file_format = request.form.get("format", "").strip()
        title = request.form.get("title", "").strip()
        if category not in ("Book", "Lecture", "Article") or file_format not in ("Text", "Audio", "Video") or not title:
            return resource_form_error("Enter a title and select a valid category and format.", action)
        resource.update({"title": title, "author": request.form.get("author", "").strip(), "cat": request.form.get("subject", "").strip(), "type": category, "category": category, "format": file_format, "desc": request.form.get("desc", "").strip(), "price": request.form.get("price", "FREE") or "FREE"})
        material_type = request.form.get("material_type", "").strip()
        if material_type in LECTURE_MATERIAL_TYPES:
            resource["material_type"] = material_type
        try:
            file_content, file_name = read_resource_file(request.files.get("resource_file"))
        except ValueError as error:
            return resource_form_error(str(error), action)
        if request.form.get("remove_file") == "yes":
            resource.pop("download_content", None)
            resource.pop("download_filename", None)
        if file_content:
            resource.update({"download_content": file_content, "download_filename": file_name})
        if institution_id: resource["institution_id"] = institution_id
        else: resource.pop("institution_id", None)
        if not is_admin(u): resource["status"] = "Pending"
        return redirect('/upload?institution_id=' + institution_id if institution_id else '/upload')
    body = header('Edit Resource', 'Update your submitted resource', 'Edit Resource', 'Changes by non-admin submitters require approval')
    body += '<div class="card"><h2>Edit Resource</h2>' + resource_form(action, institution_id, resource, show_material_type=resource_category(resource) == "Lecture") + '</div>'
    return pg("Edit Resource", body)

@app.route('/people')
def people():
    u = cur()
    if not u: return redirect('/login')
    body = header('People', 'People: Lecturers, Authors, Publishers, Students', 'People', 'Meet Lecturers & Authors')
    body += '<h2 class="sec">People</h2><div class="grid2">'
    for p in DATA["people"]:
        del_btn = ' <a href="/delete-people/' + p["id"] + '" class="btn red" style="font-size:12px">DELETE</a>' if can_add(u) else ''
        body += '<div class="item"><h3>👤 ' + escape(str(p.get("name", ""))) + '</h3><p>' + escape(str(p.get("role", ""))) + ' | ' + escape(str(p.get("dept", ""))) + '</p><p>No ratings yet</p><span class="btn o" style="font-size:11px;padding:5px 10px">VIEW PROFILE</span><p><b>FREE</b></p><a href="/people" class="btn" style="font-size:12px">OPEN LINK</a>' + del_btn + '</div>'
    body += '</div>'
    if can_add(u): body += '<div class="card"><h2>Add Person</h2><form method="post" action="/api/people">Name:<input name="name" required> Role:<select name="role"><option>Lecturer</option><option>Author</option><option>Publisher</option><option>Student</option></select> Department:<input name="dept"> <button class="btn g">ADD PERSON</button></form></div>'
    else: body += deny_box("Students cannot add People. View Only.")
    return pg("People - V12", body)

def course_context(course):
    programme = next((x for x in DATA["programmes"] if x.get("id") == course.get("programme_id")), None)
    department_id = course.get("department_id") or (programme or {}).get("department_id", "")
    department = next((x for x in DATA["departments"] if x.get("id") == department_id), None)
    faculty_id = course.get("faculty_id") or (department or {}).get("faculty_id", "") or (programme or {}).get("faculty_id", "")
    faculty = next((x for x in DATA["faculties"] if x.get("id") == faculty_id), None)
    institution_id = course.get("institution_id") or (faculty or {}).get("institution_id", "") or (programme or {}).get("institution_id", "")
    institution = next((x for x in DATA["institutions"] if x.get("id") == institution_id), None)
    return programme, department, faculty, institution

def student_course_card(course, user, course_link, lecture_label):
    programme, department, faculty, institution = course_context(course)
    rows = (
        ("Programme", (programme or {}).get("name", "")),
        ("Department", (department or {}).get("name", "")),
        ("Faculty", (faculty or {}).get("name", "")),
        ("Institution", (institution or {}).get("name", "")),
        ("Lecturer", course.get("lecturer", "")),
        ("Credits", course.get("credits", "")),
        ("Subject", course.get("cat", "")),
    )
    details = ''.join('<p class="resource-owner"><b>' + label + ':</b> ' + escape(str(value)) + '</p>'
                      for label, value in rows if str(value or "").strip())
    tags = '<span class="resource-tag">' + escape(str(course.get("code", ""))) + '</span>'
    if str(course.get("credits", "")).strip():
        tags += '<span class="resource-tag">' + escape(str(course.get("credits", ""))) + ' credits</span>'
    if str(course.get("cat", "")).strip():
        tags += '<span class="resource-tag">' + escape(str(course.get("cat", ""))) + '</span>'
    return ('<div class="item"><h3>' + escape(str(course.get("code", ""))) + ' - ' + escape(str(course.get("title", ""))) + '</h3>'
            + tags + details +
            '<div class="resource-actions"><a href="' + course_link + '" class="btn">📋 VIEW COURSE OUTLINE</a>'
            '<a href="/live-hall" class="btn dark">' + lecture_label + '</a></div></div>')

def student_resource_section(title, description, resources, user, institution_id, empty_message):
    body = '<h2 class="sec">' + title + '</h2><p class="resource-owner">' + description + '</p><div class="grid2">'
    for resource in resources:
        body += lib_item(resource, user, institution_id, "courses")
    if not resources:
        body += '<div class="card"><p>' + empty_message + '</p></div>'
    return body + '</div>'

# ===== COURSES - LECTURER = START LECTURE, STUDENT = JOIN LECTURE =====
@app.route('/courses')
def courses():
    u = cur()
    if not u: return redirect('/login')
    institution_id = request.args.get("institution_id", "")
    institution = next((x for x in DATA["institutions"] if x["id"] == institution_id), None) if institution_id else None
    if institution_id and not institution: return institution_not_found()
    institution_courses = [c for c in DATA["courses"] if not institution_id or c.get("institution_id") == institution_id]
    course_link = '/courses?institution_id=' + institution_id if institution_id else '/courses'
    lb = lecture_btn(u)  # Lecturer -> START LECTURE, Student -> JOIN LECTURE
    page_title = 'Courses - ' + escape(str(institution.get("name", ""))) if institution else 'Courses'
    body = header(page_title, 'Courses: Programme, Department, Faculty', 'Courses', 'View Outline or ' + lb, '📋 VIEW COURSE OUTLINE', course_link, lb, '/live-hall')
    section_title = 'Courses for ' + escape(str(institution.get("name", ""))) if institution else 'Courses'
    if is_student(u):
        body += '<h2 class="sec">📚 My Courses (detailed)</h2><p class="resource-owner">Every course available to you, with its programme, department, faculty, and lecturer.</p><div class="grid2">'
        for c in institution_courses:
            body += student_course_card(c, u, course_link, lb)
        if not institution_courses: body += '<div class="card"><p>No courses are assigned to you yet.</p></div>'
        body += '</div>'
    else:
        body += '<h2 class="sec">' + section_title + '</h2><div class="grid2">'
        for c in institution_courses:
            delete_url = '/delete-course/' + c["id"] + ('?institution_id=' + institution_id if institution_id else '')
            del_btn = ' <a href="' + delete_url + '" class="btn red" style="font-size:12px">DELETE</a>' if can_manage_courses(u) else ''
            body += '<div class="item"><h3>' + escape(str(c.get("code", ""))) + ' - ' + escape(str(c.get("title", ""))) + '</h3><p>Lecturer: ' + escape(str(c.get("lecturer", ""))) + ' | Credits: ' + escape(str(c.get("credits", ""))) + ' | ' + escape(str(c.get("cat", ""))) + '</p><p>No ratings yet</p><span class="btn o" style="font-size:11px;padding:5px 10px">WATCH</span><p><b>FREE</b></p><a href="' + course_link + '" class="btn" style="font-size:12px">📋 VIEW COURSE OUTLINE</a> <a href="/live-hall" class="btn dark" style="font-size:12px">' + lb + '</a>' + del_btn + '</div>'
        if institution and not institution_courses: body += '<div class="card"><p>No courses are assigned to this institution yet.</p></div>'
        body += '</div>'
    if can_manage_courses(u):
        programme_options = ""
        for programme in DATA["programmes"]:
            programme_institution = next((x for x in DATA["institutions"] if x["id"] == programme.get("institution_id")), None)
            if institution and programme.get("institution_id") != institution_id: continue
            programme_label = str(programme.get("name", ""))
            if not institution and programme_institution: programme_label += ' - ' + str(programme_institution.get("name", ""))
            programme_options += '<option value="' + escape(str(programme.get("id", ""))) + '">' + escape(programme_label) + '</option>'
        if institution and not programme_options:
            body += '<div class="card"><h2>Add Course</h2><p>Add a programme to this institution before adding an institution-specific course.</p></div>'
        else:
            programme_select = '<option value="" selected>Global (not linked to an institution)</option>' if not institution else '<option value="" disabled selected>Select a programme</option>'
            programme_required = ' required' if institution else ''
            form_action = '/api/course?institution_id=' + institution_id if institution else '/api/course'
            body += '<div class="card"><h2>Add Course</h2><form method="post" action="' + form_action + '">Programme:<select name="programme_id"' + programme_required + '>' + programme_select + programme_options + '</select> Code:<input name="code" required> Title:<input name="title" required> Lecturer:<input name="lecturer"> Credits:<input name="credits"> <button class="btn g">ADD COURSE</button></form></div>'
    elif not is_student(u):
        body += deny_box("Only Admin, Lecturer, Author, or Publisher can add or delete courses. You can still view course outlines, view resources, and join lectures.")
    if is_student(u):
        student_resources = visible_resources(u, institution_id)
        recommended_books = sorted((x for x in student_resources if resource_category(x) in ("Book", "Article")),
                                   key=lambda x: (len(x.get("recommended_by", [])), str(x.get("title", "")).lower()), reverse=True)
        lecture_notes = sorted((x for x in student_resources if resource_category(x) == "Lecture"),
                               key=lambda x: (LECTURE_MATERIAL_ORDER.index(resource_material_type(x)) if resource_material_type(x) in LECTURE_MATERIAL_ORDER else len(LECTURE_MATERIAL_ORDER), str(x.get("title", "")).lower()))
        body += student_resource_section("📖 Recommended Books", "Books and articles shared with students. Approved resources are listed first; your own pending submissions remain visible to you.", recommended_books, u, institution_id, "No recommended books are available yet.")
        body += student_resource_section("📝 Lecture Notes", "Lecture notes, objectives, slides, and recordings for your courses.", lecture_notes, u, institution_id, "No lecture notes are available yet.")
    body += assignment_section(u, return_to="courses")
    return pg("Courses - V12", body)

@app.route('/evaluations')
def evaluations():
    u = cur()
    if not u: return redirect('/login')
    institution_id = request.args.get("institution_id", "")
    institution = next((x for x in DATA["institutions"] if x.get("id") == institution_id), None) if institution_id else None
    if institution_id and not institution: return institution_not_found()
    visible_evaluations = [x for x in DATA["evaluations"] if not institution_id or x.get("institution_id") == institution_id]
    page_title = 'Evaluations - ' + escape(str(institution.get("name", ""))) if institution else 'Evaluations'
    body = header(page_title, 'Exams, Tests, Final Exams, Essays, and external evaluations', 'Evaluations', 'Join an in-app assessment or open its external link')
    body += results_section(u)
    for category in ("Exams", "Tests", "Final Exams"):
        category_evaluations = [x for x in visible_evaluations if x.get("category", "Exams") == category]
        body += '<h2 class="sec">' + category + ' (' + str(len(category_evaluations)) + ')</h2><div class="grid2">'
        for evaluation in category_evaluations: body += evaluation_card(evaluation, u)
        if not category_evaluations: body += '<div class="card"><p>No evaluations in this category yet.</p></div>'
        body += '</div>'
    if is_lecturer(u):
        institution_control = '<p>Institution: <b>' + escape(institution["name"]) + '</b></p><input type="hidden" name="institution_id" value="' + escape(institution_id) + '">' if institution else '<label>Institution:<select name="institution_id">' + institution_options() + '</select></label>'
        programme_options = '<option value="">All programmes</option>'
        for programme in DATA["programmes"]:
            if institution_id and programme.get("institution_id") != institution_id: continue
            programme_institution = next((x for x in DATA["institutions"] if x.get("id") == programme.get("institution_id")), None)
            label = str(programme.get("name", ""))
            if programme_institution: label += ' - ' + str(programme_institution.get("name", ""))
            programme_options += '<option value="' + escape(str(programme.get("id", ""))) + '">' + escape(label) + '</option>'
        course_options = '<option value="">All courses</option>'
        for course in DATA["courses"]:
            if institution_id and course.get("institution_id") != institution_id: continue
            label = str(course.get("code", "")) + ' - ' + str(course.get("title", ""))
            programme = next((x for x in DATA["programmes"] if x.get("id") == course.get("programme_id")), None)
            if programme: label += ' (' + str(programme.get("name", "")) + ')'
            course_options += '<option value="' + escape(str(course.get("id", ""))) + '">' + escape(label) + '</option>'
        form_action = '/api/evaluations?institution_id=' + institution_id if institution_id else '/api/evaluations'
        body += '<div class="card"><h2>Create Evaluation</h2><p>Choose Exam or Test for multiple-choice questions. Essays are submitted for manual grading under Final Exams. Add an external link, in-app questions, or both.</p><form method="post" action="' + form_action + '">'
        body += institution_control + '<label>Category:<select name="category" id="evaluation-category"><option>Exams</option><option>Tests</option><option>Final Exams</option></select></label><label>Type:<select name="evaluation_type" id="evaluation-type"><option>Exam</option><option>Test</option><option>Essay</option></select></label><label>Title:<input name="title" required></label><label>Programme:<select name="programme_id">' + programme_options + '</select></label><label>Course:<select name="course_id">' + course_options + '</select></label><label>Details:<textarea name="description"></textarea></label><label>External evaluation link (optional):<input name="external_url" type="url" placeholder="https://..."></label>'
        body += '<fieldset id="quiz-fields"><legend>Multiple-choice questions (for Exams and Tests)</legend><div id="evaluation-questions"></div><button type="button" class="btn" id="add-evaluation-question">ADD QUESTION</button></fieldset><div id="essay-fields"><label>Essay prompt (for Final Exams):<textarea name="essay_prompt" id="essay-prompt"></textarea></label></div><button class="btn g">CREATE EVALUATION</button></form></div>'
        body += """<script>
(function(){
    var typeSelect = document.getElementById("evaluation-type");
    var categorySelect = document.getElementById("evaluation-category");
    var quizFields = document.getElementById("quiz-fields");
    var essayFields = document.getElementById("essay-fields");
    var essayPrompt = document.getElementById("essay-prompt");
    var questionCount = 0;
    function addQuestion(){
        var block = document.createElement("div");
        block.className = "card";
        block.innerHTML = '<h3>Question ' + (questionCount + 1) + '</h3>' +
            '<label>Question text:<textarea name="question_text"></textarea></label>' +
            '<label>Option A:<input name="option_a"></label>' +
            '<label>Option B:<input name="option_b"></label>' +
            '<label>Option C:<input name="option_c"></label>' +
            '<label>Option D:<input name="option_d"></label>' +
            '<label>Correct option:<select name="correct_answer"><option value="">Select correct option</option><option value="A">A</option><option value="B">B</option><option value="C">C</option><option value="D">D</option></select></label>';
        document.getElementById("evaluation-questions").appendChild(block);
        questionCount += 1;
    }
    function updateType(){
        var essay = typeSelect.value === "Essay";
        quizFields.disabled = essay;
        essayFields.style.display = essay ? "block" : "none";
        essayPrompt.required = essay;
        if (essay) categorySelect.value = "Final Exams";
    }
    document.getElementById("add-evaluation-question").addEventListener("click", addQuestion);
    typeSelect.addEventListener("change", updateType);
    addQuestion();
    updateType();
})();
</script>"""
    return pg("Evaluations - V12", body)

@app.route('/evaluations/<eid>/take', methods=['GET', 'POST'])
def take_evaluation(eid):
    u = cur()
    if not u: return redirect('/login')
    if not is_student(u):
        return pg("Access Denied", '<div class="card"><h2>Access denied</h2><p>Only students can join evaluations.</p></div>'), 403
    evaluation = next((x for x in DATA["evaluations"] if x.get("id") == eid), None)
    if not evaluation: return pg("Evaluation Not Found", '<div class="card"><h2>Evaluation not found</h2><a href="/evaluations" class="btn">BACK TO EVALUATIONS</a></div>'), 404
    action = '/evaluations/' + escape(eid) + '/take'
    if evaluation.get("type") == "Essay":
        if request.method == 'POST':
            response_text = request.form.get("essay_response", "").strip()
            if not response_text: return resource_form_error("Write your essay before submitting.", action)
            if len(response_text) > 20000: return resource_form_error("Essays must be 20,000 characters or fewer.", action)
            DATA["evaluation_submissions"].append({"id": uuid4().hex, "student": u["name"], "evaluation_id": eid, "response": response_text, "status": "Pending"})
            body = '<div class="card"><h2>Essay Submitted</h2><p>Your essay has been submitted for manual grading.</p><a href="/evaluations' + ('?institution_id=' + escape(str(evaluation.get("institution_id"))) if evaluation.get("institution_id") else '') + '" class="btn">BACK TO EVALUATIONS</a></div>'
            return pg("Essay Submitted", body)
        body = header('Write Essay', escape(str(evaluation.get("title", ""))), 'Final Exams', 'Your essay will be reviewed by an administrator or lecturer')
        body += '<div class="card"><h2>' + escape(str(evaluation.get("title", ""))) + '</h2><p>' + escape(str(evaluation.get("essay_prompt", ""))) + '</p><form method="post" action="' + action + '"><label>Your essay:<textarea name="essay_response" maxlength="20000" required></textarea></label><button class="btn g">SUBMIT ESSAY</button></form></div>'
        return pg("Write Essay", body)
    questions = evaluation.get("questions", [])
    if not questions: return pg("Evaluation Unavailable", '<div class="card"><h2>No in-app quiz is attached.</h2><a href="/evaluations" class="btn">BACK TO EVALUATIONS</a></div>'), 404
    if request.method == 'POST':
        selected_answers = []
        score = 0
        for index, question in enumerate(questions):
            answer = request.form.get("answer_" + str(index), "")
            if answer not in question["options"]:
                return resource_form_error("Answer every question before submitting.", action)
            selected_answers.append(answer)
            if answer == question["correct_answer"]: score += 1
        DATA["evaluation_attempts"].append({"student": u["name"], "evaluation_id": eid, "answers": selected_answers, "score": score, "total": len(questions)})
        body = '<div class="card"><h2>Evaluation Submitted</h2><p>Your score: <b>' + str(score) + ' / ' + str(len(questions)) + '</b></p><a href="/evaluations' + ('?institution_id=' + escape(str(evaluation.get("institution_id"))) if evaluation.get("institution_id") else '') + '" class="btn">BACK TO EVALUATIONS</a></div>'
        return pg("Evaluation Result", body)
    body = header('Take Evaluation', escape(str(evaluation.get("title", ""))), escape(str(evaluation.get("category", "Exams"))), 'Multiple-choice evaluation')
    body += '<div class="card"><form method="post" action="' + action + '">'
    for index, question in enumerate(questions):
        body += '<fieldset class="card"><legend>Question ' + str(index + 1) + ': ' + escape(str(question.get("text", ""))) + '</legend>'
        for option_key, option_value in question.get("options", {}).items():
            body += '<label><input type="radio" name="answer_' + str(index) + '" value="' + escape(str(option_key)) + '" required style="width:auto">' + escape(str(option_key)) + '. ' + escape(str(option_value)) + '</label>'
        body += '</fieldset>'
    body += '<button class="btn g">SUBMIT EVALUATION</button></form></div>'
    return pg("Take Evaluation", body)

@app.route('/evaluations/<eid>/submissions', methods=['GET', 'POST'])
def review_essays(eid):
    u = cur()
    if not u: return redirect('/login')
    if not is_lecturer(u):
        return pg("Access Denied", '<div class="card"><h2>Access denied</h2><p>Only lecturers or admins can grade essays.</p></div>'), 403
    evaluation = next((x for x in DATA["evaluations"] if x.get("id") == eid and x.get("type") == "Essay"), None)
    if not evaluation: return pg("Evaluation Not Found", '<div class="card"><h2>Essay evaluation not found</h2><a href="/evaluations" class="btn">BACK TO EVALUATIONS</a></div>'), 404
    if request.method == 'POST':
        submission_id = request.form.get("submission_id", "")
        submission = next((x for x in DATA["evaluation_submissions"] if x.get("id") == submission_id and x.get("evaluation_id") == eid), None)
        score_text = request.form.get("score", "").strip()
        if not submission: return pg("Submission Not Found", '<div class="card"><h2>Essay submission not found</h2></div>'), 404
        if not score_text.isdigit() or not 0 <= int(score_text) <= 100:
            return resource_form_error("Enter a score from 0 to 100.", '/evaluations/' + escape(eid) + '/submissions')
        submission.update({"score": int(score_text), "feedback": request.form.get("feedback", "").strip(), "status": "Graded", "graded_by": u["name"]})
        return redirect('/evaluations/' + escape(eid) + '/submissions')
    body = header('Review Essays', escape(str(evaluation.get("title", ""))), 'Final Exams', 'Review and grade student submissions')
    submissions = [x for x in DATA["evaluation_submissions"] if x.get("evaluation_id") == eid]
    body += '<h2 class="sec">Essay Submissions (' + str(len(submissions)) + ')</h2>'
    for submission in submissions:
        body += '<div class="card"><h3>' + escape(str(submission.get("student", ""))) + ' — ' + escape(str(submission.get("status", "Pending"))) + '</h3><pre style="white-space:pre-wrap;font:inherit">' + escape(str(submission.get("response", ""))) + '</pre><form method="post" action="/evaluations/' + escape(eid) + '/submissions"><input type="hidden" name="submission_id" value="' + escape(str(submission.get("id", ""))) + '"><label>Score (0-100):<input type="number" name="score" min="0" max="100" value="' + escape(str(submission.get("score", ""))) + '" required></label><label>Feedback:<textarea name="feedback">' + escape(str(submission.get("feedback", ""))) + '</textarea></label><button class="btn g">SAVE GRADE</button></form></div>'
    if not submissions: body += '<div class="card"><p>No essays have been submitted yet.</p></div>'
    return pg("Review Essays", body)

@app.route('/requests')
def reqs():
    u = cur()
    if not u: return redirect('/login')
    body = header('Requests', 'Requests: Students Ask, Lecturers Answer', 'Requests', 'Request a Book or a Lecture', '📩 VIEW REQUESTS', '/requests')
    body += '<div class="card"><h2>Make Request - Students CAN Request</h2><form method="post" action="/api/request">Title:<input name="title" required> <button class="btn g">SEND REQUEST</button></form></div><h2 class="sec">Requests</h2><div class="grid2">'
    for r in DATA["requests"]:
        del_btn = ' <a href="/delete-request/' + r["id"] + '" class="btn red" style="font-size:12px">DELETE</a>' if can_add(u) else ''
        body += '<div class="item"><h3>📩 ' + escape(str(r.get("title", ""))) + '</h3><p>By: ' + escape(str(r.get("by", ""))) + ' | ' + escape(str(r.get("status", ""))) + '</p><p>No ratings yet</p><span class="btn o" style="font-size:11px;padding:5px 10px">PENDING</span><p><b>FREE</b></p><a href="/requests" class="btn" style="font-size:12px">📩 VIEW REQUESTS</a>' + del_btn + '</div>'
    body += '</div>'
    return pg("Requests - V12", body)
@app.route('/shop')
def shop():
    u = cur()
    if not u: return redirect('/login')
    body = header('Shop', 'Shop: Buy Books, Notes, Materials', 'Shop', 'Buy Books or Watch Offline Videos', '📚 AVAILABLE BOOKS', '/library', '📹 OFFLINE VIDEOS', '/library')
    body += '<h2 class="sec">Shop</h2><div class="grid2">'
    for s in DATA["shop"]:
        item_id = escape(str(s.get("id", "")))
        title = escape(str(s.get("title", "")))
        seller = escape(str(s.get("seller", "")))
        price = escape(str(s.get("price", "FREE")))
        del_btn = ' <a href="/delete-shop/' + item_id + '" class="btn red" style="font-size:12px">DELETE</a>' if can_add(u) else ''
        actions = '<a href="/shop/' + item_id + '/preview" class="btn">PREVIEW BOOK</a><a href="/shop/' + item_id + '/buy" class="btn g">BUY BOOK</a>'
        if str(s.get("price", "FREE")).upper() == "FREE":
            if s.get("download_content"):
                actions += '<a href="/shop/' + item_id + '/download" class="btn dark">DOWNLOAD FREE</a>'
            else:
                actions += '<span class="resource-tag">No free download file attached</span>'
        body += '<div class="item"><h3>📘 ' + title + '</h3><p>Seller: ' + seller + '</p><p><b>' + price + '</b></p><div class="resource-actions">' + actions + del_btn + '</div></div>'
    body += '</div>'
    if can_add(u): body += '<div class="card"><h2>Add to Shop</h2><form method="post" action="/api/shop" enctype="multipart/form-data">Title:<input name="title" required> Price:<select name="price"><option>FREE</option><option>PAID</option></select> Seller:<input name="seller"><label>Free download file (optional: PDF, EPUB, or TXT):<input name="book_file" type="file" accept=".pdf,.epub,.txt"></label> <button class="btn g">ADD TO SHOP</button></form></div>'
    else: body += deny_box("Students cannot add Shop Item. You can only BUY / View Available Books.")
    return pg("Shop - V12", body)

@app.route('/shop/<sid>/preview')
def shop_preview(sid):
    u = cur()
    if not u: return redirect('/login')
    item = next((x for x in DATA["shop"] if x.get("id") == sid), None)
    if not item: return pg("Book Not Found", '<div class="card"><h2>Book not found</h2><a href="/shop" class="btn">BACK TO SHOP</a></div>'), 404
    title = escape(str(item.get("title", "")))
    seller = escape(str(item.get("seller", "")))
    price = escape(str(item.get("price", "FREE")))
    body = '<div class="card"><h2>Preview Book: ' + title + '</h2><p>Seller: ' + seller + '</p><p>Price: <b>' + price + '</b></p><p>This is a details-only preview. No sample pages are attached.</p><a href="/shop" class="btn">BACK TO SHOP</a></div>'
    return pg("Preview Book", body)

@app.route('/shop/<sid>/buy')
def shop_buy(sid):
    u = cur()
    if not u: return redirect('/login')
    item = next((x for x in DATA["shop"] if x.get("id") == sid), None)
    if not item: return pg("Book Not Found", '<div class="card"><h2>Book not found</h2><a href="/shop" class="btn">BACK TO SHOP</a></div>'), 404
    title = escape(str(item.get("title", "")))
    price = escape(str(item.get("price", "FREE")))
    body = '<div class="card"><h2>Buy Book: ' + title + '</h2><p>Listed price: <b>' + price + '</b></p><p>This is a demo only. No payment has been processed.</p><a href="/shop" class="btn">BACK TO SHOP</a></div>'
    return pg("Buy Book", body)

@app.route('/shop/<sid>/download')
def shop_download(sid):
    u = cur()
    if not u: return redirect('/login')
    item = next((x for x in DATA["shop"] if x.get("id") == sid), None)
    if not item or str(item.get("price", "FREE")).upper() != "FREE" or not item.get("download_content"):
        return pg("Download Unavailable", '<div class="card"><h2>Free download unavailable</h2><p>This item has no free download attached.</p><a href="/shop" class="btn">BACK TO SHOP</a></div>'), 404
    return send_file(BytesIO(item["download_content"]), as_attachment=True, download_name=item.get("download_filename", "book"))

# ===== INSTITUTIONS - JOIN LECTURE REMOVED FROM BOTTOM =====
@app.route('/institutions')
def institutions_page():
    u = cur()
    if not u: return redirect('/login')
    admin = is_admin(u)
    country_filter = request.args.get("country", "").strip()
    institutions = [x for x in DATA["institutions"] if not country_filter or str(x.get("country") or COUNTRY_NOT_SPECIFIED) == country_filter]
    body = header('Institutions', 'Institution - Faculty - Department - Programme - Course', 'Institutions', 'Universities, Colleges, High Schools', '📖 VIEW LIBRARY', '/library', '🎥 START LECTURE', '/live-hall')
    if admin:
        body += '<div class="card"><h2>Add Institution</h2><form method="post" action="/api/institution">Name:<input name="name" required> Type:<select name="type"><option>University</option><option>College</option><option>High School</option><option>Institute</option><option>School</option></select> Country:<select name="country" required><option value="" disabled selected>Select a country</option>' + country_options() + '</select> Location:<input name="location"> Code:<input name="code"> <button class="btn g">ADD INSTITUTION</button></form></div>'
        body += '<h2 class="sec">Add Academic Structure</h2><div class="grid2">'
        body += '<div class="card"><h3>Add Faculty</h3><form method="post" action="/api/faculty"><label>Institution:<select name="institution_id" required><option value="" disabled selected>Select an institution</option>'
        for inst in DATA["institutions"]:
            body += '<option value="' + escape(str(inst.get("id", ""))) + '">' + escape(str(inst.get("name", ""))) + '</option>'
        body += '</select></label><label>Faculty name:<input name="name" required></label><button class="btn g">ADD FACULTY</button></form></div>'
        body += '<div class="card"><h3>Add Department</h3><form method="post" action="/api/department"><label>Faculty:<select name="faculty_id" required><option value="" disabled selected>Select a faculty</option>'
        for fac in DATA["faculties"]:
            body += '<option value="' + escape(str(fac.get("id", ""))) + '">' + escape(str(fac.get("name", ""))) + '</option>'
        body += '</select></label><label>Department name:<input name="name" required></label><button class="btn g">ADD DEPARTMENT</button></form></div>'
        body += '<div class="card"><h3>Add Programme</h3><form method="post" action="/api/programme"><label>Department:<select name="department_id" required><option value="" disabled selected>Select a department</option>'
        for dep in DATA["departments"]:
            body += '<option value="' + escape(str(dep.get("id", ""))) + '">' + escape(str(dep.get("name", ""))) + '</option>'
        body += '</select></label><label>Programme name:<input name="name" required></label><label>Duration:<input name="duration" placeholder="e.g. 4 Years"></label><label>Level:<input name="level" placeholder="e.g. Bachelor"></label><button class="btn g">ADD PROGRAMME</button></form></div></div>'
    else: body += deny_box("Only Admin can add institutions, faculties, departments, or programmes.")
    body += '<div class="card"><form method="get" action="/institutions"><label>Country:<select name="country">' + country_options(country_filter, include_all=True, include_unspecified=True) + '</select></label> <button class="btn">FILTER</button> <a href="/institutions" class="btn" style="background:#eee;color:#000">CLEAR</a></form></div>'
    for section_title, section_type, section_emoji in [('🎓 Universities', 'University', '🎓'), ('🏫 Colleges', 'College', '🏫'), ('🏫 High Schools', 'High School', '🏫'), ('🏛️ Institutes', 'Institute', '🏛️'), ('🏫 Schools', 'School', '🏫')]:
        lst = [x for x in institutions if x.get("type") == section_type]
        body += '<h2 class="sec">' + section_title + ' (' + str(len(lst)) + ')</h2>'
        for inst in lst:
            faculties = [f for f in DATA["faculties"] if f.get("institution_id") == inst["id"]]
            faculty_ids = {f["id"] for f in faculties}
            departments = [d for d in DATA["departments"] if d.get("faculty_id") in faculty_ids]
            department_ids = {d["id"] for d in departments}
            programmes = [p for p in DATA["programmes"] if p.get("department_id") in department_ids]
            programme_ids = {p["id"] for p in programmes}
            courses = [c for c in DATA["courses"] if c.get("programme_id") in programme_ids]
            faculty_html = ""
            for fac in faculties:
                faculty_departments = [d for d in departments if d.get("faculty_id") == fac["id"]]
                dean_html = '<p class="org-meta">Dean: ' + escape(str(fac.get("dean", ""))) + '</p>' if fac.get("dean") else ""
                faculty_html += '<div class="org-faculty"><b>' + escape(str(fac.get("name", ""))) + '</b>' + dean_html + '<p class="org-meta">' + str(len(faculty_departments)) + ' departments</p></div>'
            faculty_html = faculty_html or '<p class="org-empty">No faculties added yet.</p>'

            department_html = ""
            for dep in departments:
                faculty = next((f for f in faculties if f["id"] == dep.get("faculty_id")), None)
                faculty_name = str(faculty.get("name", "")) if faculty else ""
                department_programmes = [p for p in programmes if p.get("department_id") == dep["id"]]
                head_html = '<p class="org-meta">Head: ' + escape(str(dep.get("head", ""))) + '</p>' if dep.get("head") else ""
                department_html += '<div class="org-department"><b>' + escape(str(dep.get("name", ""))) + '</b><p class="org-meta">Faculty: ' + escape(faculty_name) + '</p>' + head_html + '<p class="org-meta">' + str(len(department_programmes)) + ' programmes</p></div>'
            department_html = department_html or '<p class="org-empty">No departments added yet.</p>'

            programme_html = ""
            for prog in programmes:
                department = next((d for d in departments if d["id"] == prog.get("department_id")), None)
                faculty = next((f for f in faculties if department and f["id"] == department.get("faculty_id")), None)
                parent_details = []
                if department: parent_details.append("Department: " + escape(str(department.get("name", ""))))
                if faculty: parent_details.append("Faculty: " + escape(str(faculty.get("name", ""))))
                parent_html = '<p class="org-meta">' + " | ".join(parent_details) + '</p>' if parent_details else ""
                programme_details = " | ".join(escape(str(value)) for value in (prog.get("duration", ""), prog.get("level", "")) if value)
                details_html = '<p class="org-meta">' + programme_details + '</p>' if programme_details else ""
                programme_courses = [c for c in courses if c.get("programme_id") == prog["id"]]
                course_html = ""
                for course in programme_courses:
                    course_html += '<div class="org-course">Course: <b>' + escape(str(course.get("code", ""))) + ' - ' + escape(str(course.get("title", ""))) + '</b> | ' + escape(str(course.get("lecturer", ""))) + '</div>'
                programme_html += '<div class="org-programme"><b>' + escape(str(prog.get("name", ""))) + '</b>' + parent_html + details_html + (course_html or '<p class="org-empty">No courses added yet.</p>') + '</div>'
            programme_html = programme_html or '<p class="org-empty">No programmes added yet.</p>'
            summary = '<div class="org-summary"><span class="org-count">' + str(len(faculties)) + ' Faculties</span><span class="org-count">' + str(len(departments)) + ' Departments</span><span class="org-count">' + str(len(programmes)) + ' Programmes</span><span class="org-count">' + str(len(courses)) + ' Courses</span></div>'
            structure = '<div class="org-button-grid"><details class="org-button-card"><summary><span>Faculties</span><span class="org-count">' + str(len(faculties)) + '</span></summary><div class="org-button-content">' + faculty_html + '</div></details><details class="org-button-card"><summary><span>Departments</span><span class="org-count">' + str(len(departments)) + '</span></summary><div class="org-button-content">' + department_html + '</div></details><details class="org-button-card"><summary><span>Programmes</span><span class="org-count">' + str(len(programmes)) + '</span></summary><div class="org-button-content">' + programme_html + '</div></details></div>'
            library_link = '/library?institution_id=' + inst["id"]
            courses_link = '/courses?institution_id=' + inst["id"]
            evaluations_link = '/evaluations?institution_id=' + inst["id"]
            body += '<div class="card"><h2>' + section_emoji + ' ' + escape(str(inst.get("name", ""))) + ' (' + escape(str(inst.get("code", ""))) + ')</h2><p>' + escape(str(inst.get("type", ""))) + ' | ' + escape(str(inst.get("location", ""))) + ' | 🌍 ' + escape(str(inst.get("country") or COUNTRY_NOT_SPECIFIED)) + '</p>' + summary + '<h3 class="org-heading">Academic structure</h3>' + structure + '<p><a href="' + library_link + '" class="btn" style="font-size:12px">📖 VIEW LIBRARY</a> <a href="' + courses_link + '" class="btn" style="font-size:12px">📚 COURSES</a> <a href="' + evaluations_link + '" class="btn" style="font-size:12px">📝 EXAMS / TESTS</a></p></div>'
    return pg("Institutions - V12", body)
@app.route('/approvals')
def approvals():
    u = cur()
    if not u: return redirect('/login')
    body = header('Approvals', 'Approvals: Pending, Approved, Rejected', 'Approvals', 'Approve then View Library', '📖 VIEW LIBRARY', '/library', '🎥 START LECTURE', '/live-hall')
    pending = [x for x in DATA["library"] if x.get("status", "Approved") == "Pending" and (is_admin(u) or x.get("uploaded_by") == u["name"])]
    body += '<h2 class="sec">Pending Resources (' + str(len(pending)) + ')</h2><div class="grid2">'
    for resource in pending:
        body += '<div class="item"><h3>' + escape(str(resource.get("title", ""))) + '</h3><p>Submitted by: ' + escape(str(resource.get("uploaded_by", ""))) + '</p><span class="resource-tag">' + escape(resource_category(resource)) + '</span><span class="resource-tag">' + escape(resource_format(resource)) + '</span>'
        if is_admin(u):
            resource_id = escape(str(resource.get("id", "")))
            body += '<form method="post" action="/api/resource-status/' + resource_id + '" class="resource-actions"><button class="btn g" name="status" value="Approved">APPROVE</button><button class="btn red" name="status" value="Rejected">REJECT</button></form>'
        body += '</div>'
    if not pending: body += '<div class="card"><p>' + ('No pending resources to review.' if is_admin(u) else 'You have no pending resources.') + '</p></div>'
    body += '</div>'
    return pg("Approvals", body)
@app.route('/users')
def users_page():
    u = cur()
    if not u: return redirect('/login')
    if not is_admin(u):
        return pg("Access Denied", '<div class="card"><h2>Admin access required</h2><p>Only Admin accounts can view the user list.</p></div>'), 403
    body = header('Users', 'Users: Admin, Lecturer, Student, Librarian, Author, Publisher', 'Users', 'Manage Users', '📖 VIEW LIBRARY', '/library', '🎥 START LECTURE', '/live-hall')
    body += '<div class="card"><h2>All Users</h2>'
    for k, v in USERS.items(): body += '<div style="background:#f0f9ff;padding:10px;margin:6px 0">👤 <b>' + escape(str(k)) + '</b> | ' + escape(str(v.get("role", ""))) + '</div>'
    body += '</div>'
    return pg("Users", body)

@app.route('/api/institution', methods=['POST'])
def api_inst():
    u = cur()
    if not is_admin(u): return redirect('/institutions')
    name = request.form.get("name", "").strip()
    institution_type = request.form.get("type", "").strip()
    country = request.form.get("country", "").strip()
    valid_types = ("University", "College", "High School", "Institute", "School")
    if not name or institution_type not in valid_types or country not in COUNTRIES:
        return institution_form_error("Enter a name, choose a type, and select a valid country.")
    DATA["institutions"].append({
        "id": str(time.time()),
        "name": name,
        "type": institution_type,
        "location": request.form.get("location", "").strip(),
        "country": country,
        "code": request.form.get("code", "").strip(),
    })
    return redirect('/institutions')

def institution_form_error(message):
    body = '<div class="card"><h2>Could not add academic structure</h2><p>' + message + '</p><a href="/institutions" class="btn">RETURN TO INSTITUTIONS</a></div>'
    return pg("Institutions - V12", body), 400

@app.route('/api/faculty', methods=['POST'])
def api_faculty():
    u = cur()
    if not is_admin(u): return redirect('/institutions')
    name = request.form.get('name', '').strip()
    institution_id = request.form.get('institution_id', '')
    institution = next((x for x in DATA["institutions"] if x["id"] == institution_id), None)
    if not name or not institution:
        return institution_form_error("Enter a faculty name and select a valid institution.")
    DATA["faculties"].append({"id": str(time.time()), "institution_id": institution_id, "name": name, "dean": ""})
    return redirect('/institutions')

@app.route('/api/department', methods=['POST'])
def api_department():
    u = cur()
    if not is_admin(u): return redirect('/institutions')
    name = request.form.get('name', '').strip()
    faculty_id = request.form.get('faculty_id', '')
    faculty = next((x for x in DATA["faculties"] if x["id"] == faculty_id), None)
    if not name or not faculty:
        return institution_form_error("Enter a department name and select a valid faculty.")
    DATA["departments"].append({"id": str(time.time()), "faculty_id": faculty_id, "institution_id": faculty["institution_id"], "name": name, "head": ""})
    return redirect('/institutions')

@app.route('/api/programme', methods=['POST'])
def api_programme():
    u = cur()
    if not is_admin(u): return redirect('/institutions')
    name = request.form.get('name', '').strip()
    department_id = request.form.get('department_id', '')
    department = next((x for x in DATA["departments"] if x["id"] == department_id), None)
    if not name or not department:
        return institution_form_error("Enter a programme name and select a valid department.")
    DATA["programmes"].append({
        "id": str(time.time()),
        "department_id": department_id,
        "faculty_id": department["faculty_id"],
        "institution_id": department["institution_id"],
        "name": name,
        "duration": request.form.get("duration", "").strip(),
        "level": request.form.get("level", "").strip()
    })
    return redirect('/institutions')

@app.route('/api/enroll-programme/<pid>', methods=['POST'])
def api_enroll_programme(pid):
    u = cur()
    if not u: return redirect('/login')
    if not is_student(u):
        return pg("Access Denied", '<div class="card"><h2>Access denied</h2><p>Only students can enroll in programmes.</p></div>'), 403
    programme = next((x for x in DATA["programmes"] if x.get("id") == pid), None)
    if not programme:
        return pg("Programme Not Found", '<div class="card"><h2>Programme not found</h2><a href="/" class="btn">BACK TO DASHBOARD</a></div>'), 404
    if not any(x["student"] == u["name"] and x["programme_id"] == pid for x in DATA["enrollments"]):
        DATA["enrollments"].append({"student": u["name"], "programme_id": pid})
    return redirect('/')

@app.route('/api/evaluations', methods=['POST'])
def api_create_evaluation():
    u = cur()
    if not u: return redirect('/login')
    if not is_lecturer(u):
        return pg("Access Denied", '<div class="card"><h2>Access denied</h2><p>Only lecturers or admins can create evaluations.</p></div>'), 403
    page_scope = request.args.get("institution_id", "").strip()
    institution_id = request.form.get("institution_id", page_scope).strip()
    if page_scope and institution_id and institution_id != page_scope:
        return resource_form_error("Use the institution selected for this Evaluations page.", '/evaluations?institution_id=' + page_scope)
    if page_scope: institution_id = page_scope
    back_url = '/evaluations?institution_id=' + institution_id if institution_id else '/evaluations'
    if institution_id and not any(x.get("id") == institution_id for x in DATA["institutions"]):
        return resource_form_error("Select a valid institution.", '/evaluations')
    title = request.form.get("title", "").strip()
    category = request.form.get("category", "")
    evaluation_type = request.form.get("evaluation_type", "")
    if not title or category not in ("Exams", "Tests", "Final Exams") or evaluation_type not in ("Exam", "Test", "Essay"):
        return resource_form_error("Enter a title and select a valid evaluation category and type.", back_url)
    programme_id = request.form.get("programme_id", "").strip()
    programme = next((x for x in DATA["programmes"] if x.get("id") == programme_id), None) if programme_id else None
    if programme_id and not programme:
        return resource_form_error("Select a valid programme.", back_url)
    if programme and institution_id and programme.get("institution_id") != institution_id:
        return resource_form_error("Select a programme belonging to this institution.", back_url)
    course_id = request.form.get("course_id", "").strip()
    course = next((x for x in DATA["courses"] if x.get("id") == course_id), None) if course_id else None
    if course_id and not course:
        return resource_form_error("Select a valid course.", back_url)
    if course:
        course_institution_id = course.get("institution_id", "")
        if institution_id and course_institution_id and course_institution_id != institution_id:
            return resource_form_error("Select a course belonging to this institution.", back_url)
        if programme and course.get("programme_id") != programme_id:
            return resource_form_error("Select a course belonging to the selected programme.", back_url)
        if not programme_id and course.get("programme_id"):
            programme_id = course["programme_id"]
            programme = next((x for x in DATA["programmes"] if x.get("id") == programme_id), None)
        if not institution_id and course_institution_id:
            institution_id = course_institution_id
    if programme and not institution_id:
        institution_id = programme.get("institution_id", "")
    external_url = request.form.get("external_url", "").strip()
    if external_url:
        parsed_url = urlparse(external_url)
        if parsed_url.scheme not in ("http", "https") or not parsed_url.netloc:
            return resource_form_error("Use a valid HTTP or HTTPS evaluation link.", back_url)
    description = request.form.get("description", "").strip()
    questions = []
    essay_prompt = request.form.get("essay_prompt", "").strip()
    if evaluation_type == "Essay":
        if category != "Final Exams" or not essay_prompt:
            return resource_form_error("Essay evaluations need a prompt and must be in Final Exams.", back_url)
    else:
        question_fields = [request.form.getlist(name) for name in ("question_text", "option_a", "option_b", "option_c", "option_d", "correct_answer")]
        question_count = max((len(values) for values in question_fields), default=0)
        for index in range(question_count):
            values = [items[index].strip() if index < len(items) else "" for items in question_fields]
            if not any(values): continue
            question_text, option_a, option_b, option_c, option_d, correct_answer = values
            if not all((question_text, option_a, option_b, option_c, option_d)) or correct_answer not in ("A", "B", "C", "D"):
                return resource_form_error("Complete each question, all four options, and its correct answer.", back_url)
            questions.append({"text": question_text, "options": {"A": option_a, "B": option_b, "C": option_c, "D": option_d}, "correct_answer": correct_answer})
        if not questions and not external_url:
            return resource_form_error("Add at least one complete question or an external evaluation link.", back_url)
    DATA["evaluations"].append({
        "id": uuid4().hex,
        "title": title,
        "category": category,
        "type": evaluation_type,
        "institution_id": institution_id,
        "programme_id": programme_id,
        "course_id": course_id,
        "description": description,
        "external_url": external_url,
        "questions": questions,
        "essay_prompt": essay_prompt,
        "created_by": u["name"],
    })
    return redirect('/evaluations?institution_id=' + institution_id if institution_id else '/evaluations')

@app.route('/api/hall', methods=['POST'])
def api_hall():
    u = cur()
    if not can_add(u): return redirect('/halls')
    DATA["halls"].append({"id": str(time.time()), "name": request.form.get("name"), "capacity": request.form.get("capacity"), "location": request.form.get("location"), "status": "Live" if request.form.get("mode") == "Online" else "Offline", "mode": request.form.get("mode", "Online")}); return redirect('/halls')
@app.route('/api/upload', methods=['POST'])
def api_up():
    u = cur()
    if not can_add(u): return redirect('/upload')
    institution_id = request.form.get("institution_id", "").strip()
    return_to_halls = request.args.get("return_to") == "halls"
    if institution_id and not any(x["id"] == institution_id for x in DATA["institutions"]):
        return resource_form_error("Select a valid institution or choose the global option.", "/halls" if return_to_halls else "/upload")
    back_url = '/halls' if return_to_halls else ('/upload?institution_id=' + institution_id if institution_id else '/upload')
    legacy_type = request.form.get("type", "").strip()
    category = request.form.get("category", "").strip()
    if category not in ("Book", "Lecture", "Article"):
        category = {"Book": "Book", "Article": "Article", "Note": "Lecture", "Audio": "Lecture", "Video": "Lecture"}.get(legacy_type, "")
    file_format = request.form.get("format", "").strip()
    if file_format not in ("Text", "Audio", "Video"):
        file_format = {"Audio": "Audio", "Video": "Video"}.get(legacy_type, "Text")
    title = request.form.get("title", "").strip()
    if not title or not category:
        return resource_form_error("Enter a title and select Books, Lectures, or Articles.", back_url)
    subject = request.form.get("subject")
    if subject is None: subject = request.form.get("category", "")
    resource = {"id": str(time.time()), "title": title, "author": request.form.get("author", "").strip(), "cat": subject.strip(), "type": category, "category": category, "format": file_format, "desc": request.form.get("desc", "").strip(), "price": request.form.get("price", "FREE") or "FREE", "status": "Approved" if is_admin(u) else "Pending", "uploaded_by": u["name"], "recommended_by": []}
    material_type = request.form.get("material_type", "").strip()
    if material_type in LECTURE_MATERIAL_TYPES:
        resource["material_type"] = material_type
    try:
        file_content, file_name = read_resource_file(request.files.get("resource_file"))
    except ValueError as error:
        return resource_form_error(str(error), back_url)
    if file_content:
        resource.update({"download_content": file_content, "download_filename": file_name})
    if institution_id: resource["institution_id"] = institution_id
    DATA["library"].append(resource)
    if return_to_halls: return redirect('/halls')
    return redirect('/upload?institution_id=' + institution_id if institution_id else '/upload')

@app.route('/api/recommend/<rid>', methods=['POST'])
def api_recommend(rid):
    u = cur()
    if not u: return redirect('/login')
    resource = next((x for x in DATA["library"] if x.get("id") == rid), None)
    if not resource or resource.get("status", "Approved") != "Approved":
        return resource_not_found()
    recommended_by = resource.setdefault("recommended_by", [])
    if u["name"] in recommended_by:
        recommended_by.remove(u["name"])
    else:
        recommended_by.append(u["name"])
    institution_id = request.args.get("institution_id", "")
    return_to = request.args.get("return_to", "library")
    if return_to == "home": return redirect("/")
    if return_to == "courses": return redirect('/courses?institution_id=' + institution_id if institution_id else '/courses')
    if return_to == "upload":
        return redirect('/upload?institution_id=' + institution_id if institution_id else '/upload')
    return redirect('/library?institution_id=' + institution_id if institution_id else '/library')

@app.route('/api/resource-status/<rid>', methods=['POST'])
def api_resource_status(rid):
    u = cur()
    if not is_admin(u): return redirect('/approvals')
    resource = next((x for x in DATA["library"] if x.get("id") == rid), None)
    if not resource: return resource_not_found()
    status = request.form.get("status", "")
    if status not in ("Approved", "Rejected"):
        return resource_form_error("Choose Approved or Rejected.", "/approvals")
    resource["status"] = status
    return redirect('/approvals')
@app.route('/api/request', methods=['POST'])
def api_req(): DATA["requests"].append({"id": str(time.time()), "title": request.form.get("title"), "by": session.get("user", "Student"), "status": "Pending"}); return redirect('/requests')
@app.route('/api/course', methods=['POST'])
def api_course2():
    u = cur()
    if not can_manage_courses(u): return redirect('/courses')
    institution_id = request.args.get("institution_id", "")
    institution = next((x for x in DATA["institutions"] if x["id"] == institution_id), None) if institution_id else None
    if institution_id and not institution: return institution_not_found()
    programme_id = request.form.get("programme_id", "").strip()
    programme = next((x for x in DATA["programmes"] if x["id"] == programme_id), None) if programme_id else None
    if programme_id and not programme:
        return resource_form_error("Select a valid programme.", "/courses")
    if institution_id and (not programme or programme.get("institution_id") != institution_id):
        return resource_form_error("Select a programme belonging to this institution.", "/courses?institution_id=" + institution_id)
    course_id = str(time.time())
    course = {"id": course_id, "code": request.form.get("code", ""), "title": request.form.get("title", ""), "lecturer": request.form.get("lecturer", ""), "credits": request.form.get("credits", ""), "cat": "General"}
    if programme:
        course.update({"programme_id": programme_id, "department_id": programme["department_id"], "faculty_id": programme["faculty_id"], "institution_id": programme["institution_id"]})
    DATA["courses"].append(course)
    return redirect('/courses?institution_id=' + institution_id if institution_id else '/courses')
@app.route('/api/people', methods=['POST'])
def api_people():
    u = cur()
    if not can_add(u): return redirect('/people')
    DATA["people"].append({"id": str(time.time()), "name": request.form.get("name"), "role": request.form.get("role"), "dept": request.form.get("dept")}); return redirect('/people')
@app.route('/api/shop', methods=['POST'])
def api_shop():
    u = cur()
    if not can_add(u): return redirect('/shop')
    title = request.form.get("title", "").strip()
    price = request.form.get("price", "FREE").strip().upper()
    seller = request.form.get("seller", "").strip()
    if not title or price not in ("FREE", "PAID"):
        return resource_form_error("Enter a title and select FREE or PAID.", "/shop")
    item = {"id": uuid4().hex, "title": title, "price": price, "seller": seller}
    upload = request.files.get("book_file")
    if upload and upload.filename:
        filename = secure_filename(upload.filename)
        if not filename or "." not in filename or filename.rsplit(".", 1)[1].lower() not in SHOP_FILE_EXTENSIONS:
            return resource_form_error("Attach a PDF, EPUB, or TXT file.", "/shop")
        file_content = upload.stream.read()
        if not file_content:
            return resource_form_error("The attached book file is empty.", "/shop")
        item.update({"download_content": file_content, "download_filename": filename})
    DATA["shop"].append(item)
    return redirect('/shop')
@app.route('/delete-library/<bid>')
def del_lib(bid):
    u = cur()
    if not u: return redirect('/login')
    resource = next((x for x in DATA["library"] if x.get("id") == bid), None)
    if not resource: return resource_not_found()
    if not can_manage_resource(resource, u):
        return pg("Access Denied", '<div class="card"><h2>Access denied</h2><p>Only the submitter or an admin can delete this resource.</p></div>'), 403
    DATA["library"] = [x for x in DATA["library"] if x["id"] != bid]
    institution_id = request.args.get("institution_id", "")
    return redirect('/library?institution_id=' + institution_id if institution_id else '/library')
@app.route('/library/<rid>/download')
def library_download(rid):
    u = cur()
    if not u: return redirect('/login')
    resource = next((x for x in DATA["library"] if x.get("id") == rid), None)
    if not resource or not resource_visible_to(resource, u):
        return resource_not_found()
    content = resource.get("download_content")
    if not content:
        return pg("Download Unavailable", '<div class="card"><h2>No file attached</h2><p>This resource has no downloadable file.</p><a href="/library" class="btn">BACK TO LIBRARY</a></div>'), 404
    return send_file(BytesIO(content), as_attachment=True, download_name=resource.get("download_filename") or "resource")

@app.route('/api/assignment', methods=['POST'])
def api_assignment():
    u = cur()
    if not u: return redirect('/login')
    if not is_student(u):
        return pg("Access Denied", '<div class="card"><h2>Students only</h2><p>Only student accounts can upload course work.</p></div>'), 403
    back_url = '/halls' if request.args.get("return_to") == "halls" else '/courses'
    title = request.form.get("title", "").strip()
    notes = request.form.get("notes", "").strip()[:2000]
    if not title:
        return resource_form_error("Enter a title for your course work.", back_url)
    course_id = request.form.get("course_id", "").strip()
    course = next((x for x in DATA["courses"] if x.get("id") == course_id), None) if course_id else None
    if course_id and not course:
        return resource_form_error("Select a valid course.", back_url)
    hall_id = request.form.get("hall_id", "").strip()
    if hall_id and not any(x.get("id") == hall_id for x in DATA["halls"]):
        return resource_form_error("Select a valid lecture hall.", back_url)
    try:
        content, filename = read_assignment_file(request.files.get("assignment_file"))
    except ValueError as error:
        return resource_form_error(str(error), back_url)
    if not content and not notes:
        return resource_form_error("Attach your work or add notes before uploading.", back_url)
    assignment = {
        "id": uuid4().hex,
        "student": u["name"],
        "title": title,
        "course_id": course_id,
        "institution_id": course.get("institution_id", "") if course else "",
        "hall_id": hall_id,
        "notes": notes,
        "submitted_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "status": "Submitted",
    }
    if content:
        assignment.update({"download_content": content, "download_filename": filename})
    DATA["assignments"].append(assignment)
    return redirect(back_url)

@app.route('/assignments/<aid>/grade', methods=['POST'])
def grade_assignment(aid):
    u = cur()
    if not u: return redirect('/login')
    if not is_lecturer(u):
        return pg("Access Denied", '<div class="card"><h2>Access denied</h2><p>Only lecturers or admins can grade course work.</p></div>'), 403
    assignment = next((x for x in DATA["assignments"] if x.get("id") == aid), None)
    if not assignment:
        return pg("Assignment Not Found", '<div class="card"><h2>Course work not found</h2><a href="/evaluations" class="btn">BACK TO EVALUATIONS</a></div>'), 404
    score_text = request.form.get("score", "").strip()
    if not score_text.isdigit() or not 0 <= int(score_text) <= 100:
        return resource_form_error("Enter a score from 0 to 100.", '/evaluations')
    assignment.update({"score": int(score_text), "feedback": request.form.get("feedback", "").strip(), "graded_by": u["name"]})
    return redirect('/evaluations')

@app.route('/assignments/<aid>/download')
def assignment_download(aid):
    u = cur()
    if not u: return redirect('/login')
    assignment = next((x for x in DATA["assignments"] if x.get("id") == aid), None)
    if not assignment or not (is_lecturer(u) or assignment.get("student") == u.get("name")):
        return pg("Assignment Not Found", '<div class="card"><h2>Course work not found</h2><p>This submission does not exist or is not yours.</p><a href="/courses" class="btn">BACK TO COURSES</a></div>'), 404
    if not assignment.get("download_content"):
        return pg("Download Unavailable", '<div class="card"><h2>No file attached</h2><p>This submission has no downloadable file.</p><a href="/courses" class="btn">BACK TO COURSES</a></div>'), 404
    return send_file(BytesIO(assignment["download_content"]), as_attachment=True, download_name=assignment.get("download_filename") or "course-work")

@app.route('/delete-assignment/<aid>')
def del_assignment(aid):
    u = cur()
    if not u: return redirect('/login')
    assignment = next((x for x in DATA["assignments"] if x.get("id") == aid), None)
    if assignment and (is_admin(u) or assignment.get("student") == u.get("name")):
        DATA["assignments"] = [x for x in DATA["assignments"] if x.get("id") != aid]
    return redirect('/courses')

@app.route('/delete-hall/<hid>')
def del_hall(hid):
    u = cur()
    if not can_add(u): return redirect('/halls')
    DATA["halls"] = [x for x in DATA["halls"] if x["id"] != hid]
    DATA["attendance"] = [x for x in DATA["attendance"] if x.get("hall_id") != hid]
    return redirect('/halls')
@app.route('/delete-course/<cid>')
def del_course(cid):
    u = cur()
    if not can_manage_courses(u): return redirect('/courses')
    DATA["courses"] = [x for x in DATA["courses"] if x["id"] != cid]
    institution_id = request.args.get("institution_id", "")
    return redirect('/courses?institution_id=' + institution_id if institution_id else '/courses')
@app.route('/delete-people/<pid>')
def del_people(pid):
    u = cur()
    if not can_add(u): return redirect('/people')
    DATA["people"] = [x for x in DATA["people"] if x["id"] != pid]; return redirect('/people')
@app.route('/delete-request/<rid>')
def del_req(rid): DATA["requests"] = [x for x in DATA["requests"] if x["id"] != rid]; return redirect('/requests')
@app.route('/delete-shop/<sid>')
def del_shop(sid):
    u = cur()
    if not can_add(u): return redirect('/shop')
    DATA["shop"] = [x for x in DATA["shop"] if x["id"] != sid]; return redirect('/shop')

secure_auth.enforce_password_change(app, 'set_password')
if __name__ == '__main__':
    port = int(os.environ.get("LERENE_PORT", "5008"))
    print("LERENE V12A (MYSQL " + MYSQL_USER + "@" + MYSQL_HOST + ":" + str(MYSQL_PORT) + "/" + MYSQL_DATABASE + ") RUNNING http://localhost:" + str(port))
    app.run(host='0.0.0.0', port=port, debug=False)
