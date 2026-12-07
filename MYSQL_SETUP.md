# LeReNe — MySQL version

`lerene_v12a.py` (SQLite) is unchanged and still runs on port 5007.
`lerene_v12a_mysql.py` is the same app with MySQL/MariaDB storage, running on port 5008.

## Server

UniServerZ MySQL (MySQL 8.2.0) at `127.0.0.1:3306`, database `lerene`.

| Setting | Value |
| --- | --- |
| Host / port | `127.0.0.1` / `3306` |
| User | `root` |
| Password | `Admin@2025` (from `UniServerZ\htpasswd\mysql\passwd.txt`) |
| Database | `lerene` |

`core\mysql\my.ini` had `max_allowed_packet = 1M`, too small for the base64 file
content stored in the app state. It is now `64M`; the original is saved as
`core\mysql\my.ini.bak-lerene`. Restart MySQL from the UniServer controller for
the ini change to apply on boot (the app also raises the limit at runtime).

## Run

```bat
run_mysql.bat
```

or set the environment variables yourself:

```bat
set LERENE_MYSQL_HOST=127.0.0.1
set LERENE_MYSQL_PORT=3306
set LERENE_MYSQL_USER=root
set LERENE_MYSQL_PASSWORD=Admin@2025
set LERENE_MYSQL_DATABASE=lerene
set LERENE_PORT=5008
python lerene_v12a_mysql.py
```

All `LERENE_MYSQL_*` variables are optional (defaults: `127.0.0.1`, `3306`,
`root`, empty password, `lerene`). The app creates the database and both tables
on first start, and if `app_state` is empty it imports the neighbouring
`lerene_events.sqlite3` automatically.

## Migration

```bat
python migrate_sqlite_to_mysql.py
python migrate_sqlite_to_mysql.py --replace
```

Copies `activity_events` and the single `app_state` row from
`lerene_events.sqlite3` into MySQL, creating the schema first. Without
`--replace` it refuses to overwrite an already-populated database. It accepts
the same connection flags (`--host --port --user --password --database`) and
`LERENE_MYSQL_*` variables, then verifies row counts and reports the migrated
state size.

## Tables

- `activity_events` — one row per request (`id`, timestamp, actor, role, event
  type, method, path, status, IP, OS, user agent, location).
- `app_state` — single row (`id = 1`) holding the JSON app state: users,
  courses, library, halls, people, enrollments, evaluations, attendance,
  assignments, etc. Binary file content is base64-encoded inside the JSON and
  stored in a `LONGTEXT` column.

## Backup and restore

`/events` → **Download backup** produces a JSON file (`lerene-mysql-backup` v1)
containing the full event log plus the app state. **Restore** accepts either
that JSON file or a legacy `lerene_events.sqlite3`, and replaces the current
MySQL rows.
