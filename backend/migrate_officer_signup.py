# -*- coding: utf-8 -*-
"""Add the officer-request flag and the enrolled-by column.

    python migrate_officer_signup.py --check      # report only
    python migrate_officer_signup.py --apply      # make the change
    python migrate_officer_signup.py --rollback   # undo it

What it changes
---------------
1. farmers.officer_requested  TINYINT(1) NOT NULL DEFAULT 0
2. farmers.added_by           INT NULL

Both are additive and both carry a default, so every existing row keeps
its data and reads as "did not ask to be an officer, registered
themselves". No column is dropped, renamed or retyped, and no row is
rewritten. The rollback drops only these two columns.

Take a database backup first: python backup_database.py
"""
from __future__ import annotations

import argparse

NEW_COLUMNS = {
    "officer_requested": "TINYINT(1) NOT NULL DEFAULT 0",
    "added_by": "INT NULL",
}


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Add the officer-request and enrolled-by columns.")
    group = ap.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true", help="report, change nothing")
    group.add_argument("--apply", action="store_true", help="make the change")
    group.add_argument("--rollback", action="store_true", help="undo the change")
    ap.add_argument("--yes", action="store_true", help="skip the rollback prompt")
    args = ap.parse_args()

    from sqlalchemy import inspect, text
    from app.database import engine, active_database_url

    print("Database: " + active_database_url.split("@")[-1].split("?")[0])
    inspector = inspect(engine)
    columns = {c["name"] for c in inspector.get_columns("farmers")}
    present = sorted(NEW_COLUMNS.keys() & columns)
    missing = sorted(NEW_COLUMNS.keys() - columns)

    print("Columns present: " + str(present or "none"))
    print("Columns missing: " + str(missing or "none"))

    if args.check:
        with engine.connect() as conn:
            total = conn.execute(text("SELECT COUNT(*) FROM farmers")).scalar()
            pending = 0
            if "officer_requested" in columns:
                pending = conn.execute(text(
                    "SELECT COUNT(*) FROM farmers "
                    "WHERE officer_requested = 1")).scalar() or 0
        print("Accounts: " + str(total) + ", pending officer requests: " + str(pending))
        print("This script touches only the farmers table columns named above.")
        return 0

    if args.apply:
        if not missing:
            print("Nothing to do.")
            return 0
        with engine.begin() as conn:
            for name in missing:
                conn.execute(text(
                    "ALTER TABLE farmers ADD COLUMN " + name + " "
                    + NEW_COLUMNS[name]))
                print("Added farmers." + name)
        print("Done.")
        return 0

    if args.rollback:
        if not present:
            print("Nothing to roll back.")
            return 0
        with engine.connect() as conn:
            granted = conn.execute(text(
                "SELECT COUNT(*) FROM farmers WHERE role = 'OFFICER'")).scalar() or 0
        print("Dropping " + str(len(present)) + " column(s).")
        print(str(granted) + " account(s) already hold the OFFICER role; "
              "dropping these columns does not change that.")
        if not args.yes and input("Type 'drop' to continue: ").strip().lower() != "drop":
            print("Cancelled.")
            return 1
        with engine.begin() as conn:
            for name in present:
                conn.execute(text("ALTER TABLE farmers DROP COLUMN " + name))
                print("Dropped farmers." + name)
        print("Rolled back.")
        return 0

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
