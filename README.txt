LeReNe - complete copy (20261118-1340)

Contents
  lerene_v12a.py              original SQLite version (port 5007)
  lerene_v12a_mysql.py        MySQL version (port 5008)
  migrate_sqlite_to_mysql.py  SQLite -> MySQL migration tool
  run_mysql.bat               launcher for the MySQL version
  MYSQL_SETUP.md              connection/migration/backup notes
  lerene_events.sqlite3       SQLite database (164 events + app state)
  lerene_mysql_dump.sql       full MySQL dump (schema + data)
  lerene-data-backup.json     app data backup (events + state, restorable in the app)

Institutions
  Admins choose a country when adding an institution on /institutions.
  Institution cards show the country, and the page has a country filter.
  Existing Juba institutions are migrated to South Sudan automatically; other
  older institutions are labelled "Not specified" until an admin reviews them.

Run the MySQL version
  1. Start MySQL (UniServerZ controller) on port 3306.
  2. Edit run_mysql.bat if your root password is not Admin@2025.
  3. Double-click run_mysql.bat, open http://localhost:5008
  Accounts: admin/admin123, lecturer/1234, student/1234, librarian/1234,
            author/1234, publisher/1234

Restore the MySQL dump
  C:\Users\odil\Downloads\UniServerZ\core\mysql\bin\mysql.exe -u root -p < lerene_mysql_dump.sql

Restore the app data
  Log in as admin, open /events, use "Restore Database" with
  lerene-data-backup.json (or with lerene_events.sqlite3).

Note: MYSQL_SETUP.md explains the max_allowed_packet=64M change needed for
larger file uploads to persist.
