"""Migrate the LeReNe SQLite database (lerene_events.sqlite3) into MySQL / MariaDB.

The app stores its data in two tables:
  activity_events : one row per recorded request
  app_state       : a single row holding the JSON app state (all courses, users,
                    resources, assignments, etc.)

Usage:
    python migrate_sqlite_to_mysql.py
    python migrate_sqlite_to_mysql.py --sqlite path\\to\\lerene_events.sqlite3 --replace
    python migrate_sqlite_to_mysql.py --host 127.0.0.1 --port 3306 --user root --password "" --database lerene

Connection settings can also come from the LERENE_MYSQL_* environment variables
used by lerene_v12a_mysql.py.
"""
import argparse
import json
import os
import sqlite3
import sys

import mysql.connector

APP_STATE_FORMAT = "lerene-app-state"
APP_STATE_VERSION = 1
EVENT_COLUMNS = ("occurred_at", "actor", "role", "event_type", "method", "path",
                 "status_code", "ip_address", "os_name", "user_agent", "location")
EVENT_WIDTHS = {"occurred_at": 32, "actor": 255, "role": 64, "event_type": 64,
                "method": 16, "path": 512, "ip_address": 64, "os_name": 32,
                "user_agent": 512, "location": 80}
CREATE_EVENTS = (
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
CREATE_STATE = (
    "CREATE TABLE IF NOT EXISTS app_state ("
    "id TINYINT NOT NULL PRIMARY KEY, "
    "format VARCHAR(64) NOT NULL, "
    "version INT NOT NULL, "
    "payload LONGTEXT NOT NULL, "
    "updated_at VARCHAR(32) NOT NULL"
    ") ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci"
)


def parse_args():
    parser = argparse.ArgumentParser(description="Migrate the LeReNe SQLite database to MySQL.")
    parser.add_argument("--sqlite", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "lerene_events.sqlite3"),
                        help="Path to lerene_events.sqlite3 (default: next to this script).")
    parser.add_argument("--host", default=os.environ.get("LERENE_MYSQL_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("LERENE_MYSQL_PORT", "3306")))
    parser.add_argument("--user", default=os.environ.get("LERENE_MYSQL_USER", "root"))
    parser.add_argument("--password", default=os.environ.get("LERENE_MYSQL_PASSWORD", "Admin@2025"))
    parser.add_argument("--database", default=os.environ.get("LERENE_MYSQL_DATABASE", "lerene"))
    parser.add_argument("--replace", action="store_true",
                        help="Replace existing rows in the MySQL database instead of aborting.")
    return parser.parse_args()


def connect(config, database=None):
    options = {
        "host": config["host"],
        "port": config["port"],
        "user": config["user"],
        "password": config["password"],
        "charset": "utf8mb4",
        "use_unicode": True,
        "connection_timeout": 10,
        "autocommit": False,
    }
    if database:
        options["database"] = database
    return mysql.connector.connect(**options)


def event_values(row):
    values = []
    for index, column in enumerate(EVENT_COLUMNS):
        value = row[index]
        if column == "status_code":
            try:
                values.append(int(value))
            except (TypeError, ValueError):
                values.append(0)
        else:
            values.append(("" if value is None else str(value))[:EVENT_WIDTHS[column]])
    return tuple(values)


def read_sqlite(path):
    if not os.path.exists(path):
        raise SystemExit("SQLite database not found: " + path)
    with sqlite3.connect(path) as connection:
        tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not {"activity_events", "app_state"} <= tables:
            raise SystemExit("The SQLite file does not contain the LeReNe tables.")
        state_row = connection.execute("SELECT format, version, payload FROM app_state WHERE id = 1").fetchone()
        if state_row is None:
            raise SystemExit("The SQLite database has no saved app state.")
        columns = [row[1] for row in connection.execute("PRAGMA table_info(activity_events)")]
        if columns != ["id"] + list(EVENT_COLUMNS):
            raise SystemExit("The SQLite activity_events schema does not match this app.")
        events = connection.execute(
            "SELECT " + ", ".join(EVENT_COLUMNS) + " FROM activity_events ORDER BY id"
        ).fetchall()
    if state_row[0] != APP_STATE_FORMAT or state_row[1] != APP_STATE_VERSION:
        raise SystemExit("The SQLite app state format/version is not supported.")
    try:
        state = json.loads(state_row[2])
    except ValueError as error:
        raise SystemExit("The SQLite app state payload is not valid JSON: " + str(error))
    if not isinstance(state, dict) or set(state) != {"data", "users"}:
        raise SystemExit("The SQLite app state payload has an invalid structure.")
    return state_row, [event_values(row) for row in events], state


def main():
    args = parse_args()
    state_row, events, state = read_sqlite(args.sqlite)
    print("SQLite:", args.sqlite)
    print("  events:", len(events), "| app state collections:", len(state["data"]), "| users:", len(state["users"]))

    server = connect(vars(args))
    try:
        cursor = server.cursor()
        cursor.execute("CREATE DATABASE IF NOT EXISTS `" + args.database + "` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci")
        try:
            cursor.execute("SET GLOBAL max_allowed_packet = 67108864")
        except mysql.connector.Error:
            pass
        server.commit()
    finally:
        server.close()

    target = connect(vars(args), database=args.database)
    try:
        cursor = target.cursor()
        cursor.execute(CREATE_EVENTS)
        cursor.execute(CREATE_STATE)
        cursor.execute("SELECT COUNT(*) FROM activity_events")
        existing_events = cursor.fetchone()[0]
        cursor.execute("SELECT COUNT(*) FROM app_state")
        existing_state = cursor.fetchone()[0]
        if (existing_events or existing_state) and not args.replace:
            raise SystemExit("The MySQL database already contains data. Re-run with --replace to overwrite it.")
        if args.replace:
            cursor.execute("DELETE FROM activity_events")
            cursor.execute("DELETE FROM app_state")
        for start in range(0, len(events), 500):
            cursor.executemany(
                "INSERT INTO activity_events (" + ", ".join(EVENT_COLUMNS) + ") VALUES (" + ", ".join(["%s"] * len(EVENT_COLUMNS)) + ")",
                events[start:start + 500],
            )
        cursor.execute(
            "INSERT INTO app_state (id, format, version, payload, updated_at) VALUES (1, %s, %s, %s, %s)",
            (state_row[0], int(state_row[1]), state_row[2], "migrated"),
        )
        target.commit()

        cursor.execute("SELECT COUNT(*) FROM activity_events")
        migrated_events = cursor.fetchone()[0]
        cursor.execute("SELECT format, version, LENGTH(payload) FROM app_state WHERE id = 1")
        migrated_state = cursor.fetchone()
        cursor.execute("SELECT COUNT(*) FROM app_state")
        migrated_state_rows = cursor.fetchone()[0]
    finally:
        target.close()

    print("MySQL:", args.user + "@" + args.host + ":" + str(args.port) + "/" + args.database)
    print("  events:", migrated_events, "| app_state rows:", migrated_state_rows,
          "| state:", migrated_state[0], "v" + str(migrated_state[1]), "| payload bytes:", migrated_state[2])
    if migrated_events != len(events) or migrated_state_rows != 1:
        raise SystemExit("Migration verification failed.")
    print("Migration complete.")


if __name__ == "__main__":
    try:
        main()
    except mysql.connector.Error as error:
        raise SystemExit("MySQL error: " + str(error))
    except KeyboardInterrupt:
        sys.exit(130)
