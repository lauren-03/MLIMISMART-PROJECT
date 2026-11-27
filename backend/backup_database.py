# -*- coding: utf-8 -*-
"""Back up the database to a .sql file, without needing mysqldump.

    python backup_database.py
    python backup_database.py --out "C:/Users/Lauren/Documents/backup.sql"
    python backup_database.py --verify backup.sql

Why this exists: the MySQL 9 client cannot authenticate against TiDB
Cloud (the auth plugin was removed in MySQL 9), and the MariaDB client
sends statements TiDB rejects. This reads through the same connection the
application uses, so if the app can reach the database, so can the backup.

The output is ordinary SQL: CREATE TABLE statements followed by INSERTs,
restorable with any MySQL client or through the TiDB Cloud SQL editor.
The connection string is read from the environment and never printed.
"""
from __future__ import annotations

import argparse
import datetime
import pathlib
import sys

CHUNK = 2000


def quote(value) -> str:
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, (int, float)):
        return repr(value)
    if isinstance(value, datetime.datetime):
        return "'" + value.isoformat(sep=" ", timespec="seconds") + "'"
    if isinstance(value, datetime.date):      # a plain date has no time part
        return "'" + value.isoformat() + "'"
    if isinstance(value, datetime.timedelta):
        return "'" + str(value) + "'"
    if isinstance(value, (bytes, bytearray)):
        return "0x" + value.hex() if value else "''"
    text = str(value)
    for bad, good in (("\\", "\\\\"), ("'", "\\'"), ("\n", "\\n"),
                      ("\r", "\\r"), ("\x00", "\\0")):
        text = text.replace(bad, good)
    return "'" + text + "'"


def main() -> int:
    ap = argparse.ArgumentParser(description="Back up the database to a .sql file.")
    ap.add_argument("--out", help="output file (default: Documents/mlimismart-backup-<date>.sql)")
    ap.add_argument("--verify", help="check an existing backup file instead of writing one")
    ap.add_argument("--skip", nargs="*", default=[],
                    help="tables to leave out of the backup")
    args = ap.parse_args()

    if args.verify:
        path = pathlib.Path(args.verify)
        if not path.exists():
            print(f"{path} does not exist.")
            return 2
        size = path.stat().st_size
        tail = path.read_text(encoding="utf8", errors="replace")[-400:]
        inserts = 0
        with open(path, encoding="utf8", errors="replace") as fh:
            for line in fh:
                if line.startswith("INSERT INTO"):
                    inserts += 1
        print(f"File: {path}")
        print(f"Size: {size / 1048576:.2f} MB")
        print(f"INSERT statements: {inserts}")
        print(f"Complete: {'yes' if '-- Backup completed' in tail else 'NO - the file is truncated'}")
        return 0 if "-- Backup completed" in tail else 1

    from sqlalchemy import text
    from app.database import engine, active_database_url

    out = pathlib.Path(args.out) if args.out else (
        pathlib.Path.home() / "Documents"
        / f"mlimismart-backup-{datetime.date.today()}.sql")
    out.parent.mkdir(parents=True, exist_ok=True)

    # Host and database only. The password is never written or printed.
    where = active_database_url.split("@")[-1].split("?")[0]
    print(f"Backing up {where}")
    print(f"To {out}")

    rows_total = 0
    with engine.connect() as conn, open(out, "w", encoding="utf8", newline="\n") as fh:
        fh.write(f"-- MlimiSmart database backup\n-- Source: {where}\n")
        fh.write(f"-- Taken: {datetime.datetime.now().isoformat(timespec='seconds')}\n")
        fh.write("SET FOREIGN_KEY_CHECKS=0;\n\n")

        tables = [r[0] for r in conn.execute(text("SHOW TABLES"))]
        for table in tables:
            if table in args.skip:
                print(f"  {table}: skipped")
                continue
            create = list(conn.execute(text(f"SHOW CREATE TABLE `{table}`")))[0][1]
            fh.write(f"-- ---------- {table} ----------\n")
            fh.write(f"DROP TABLE IF EXISTS `{table}`;\n{create};\n")

            columns = [c[0] for c in conn.execute(text(f"SHOW COLUMNS FROM `{table}`"))]
            collist = ", ".join(f"`{c}`" for c in columns)
            count = 0
            result = conn.execution_options(stream_results=True, max_row_buffer=CHUNK) \
                .execute(text(f"SELECT {collist} FROM `{table}`"))
            while True:
                batch = result.fetchmany(CHUNK)
                if not batch:
                    break
                values = ",\n".join("(" + ", ".join(quote(v) for v in row) + ")"
                                    for row in batch)
                fh.write(f"INSERT INTO `{table}` ({collist}) VALUES\n{values};\n")
                count += len(batch)
            fh.write("\n")
            rows_total += count
            print(f"  {table}: {count} rows")

        fh.write("SET FOREIGN_KEY_CHECKS=1;\n")
        fh.write(f"-- Backup completed: {rows_total} rows in {len(tables)} tables\n")

    size = out.stat().st_size / 1048576
    print(f"\nDone. {rows_total} rows, {len(tables)} tables, {size:.2f} MB")
    print(f"Verify it with:  python backup_database.py --verify \"{out}\"")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
