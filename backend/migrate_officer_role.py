# -*- coding: utf-8 -*-
"""Add the extension officer role and the advice review columns.

    python migrate_officer_role.py --check      # report only
    python migrate_officer_role.py --apply      # make the change
    python migrate_officer_role.py --rollback   # undo it
    python migrate_officer_role.py --promote 0991234567   # make a user an officer

What it changes
---------------
1. farmers.role          ENUM gains the value 'OFFICER'
2. advice_responses      gains reviewed_by, review_verdict, review_note,
                         reviewed_at

Both are additive. No existing row is altered, no column is dropped and no
data is read or rewritten, so every farmer, question and weather record is
untouched. The rollback drops only the four new columns and returns the
role enum to its previous two values; it refuses to run while any account
still holds the OFFICER role, because dropping the value would leave that
account with a role that does not exist.

Take a database backup first: python backup_database.py
"""
from __future__ import annotations

import argparse

ROLE_WITH_OFFICER = "ENUM('FARMER','OFFICER','ADMIN')"
ROLE_WITHOUT = "ENUM('FARMER','ADMIN')"

NEW_COLUMNS = {
    "reviewed_by": "INT NULL",
    "review_verdict": "VARCHAR(20) NULL",
    "review_note": "TEXT NULL",
    "reviewed_at": "DATETIME NULL",
}


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Add the officer role and advice review columns.")
    group = ap.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true", help="report, change nothing")
    group.add_argument("--apply", action="store_true", help="make the change")
    group.add_argument("--rollback", action="store_true", help="undo the change")
    group.add_argument("--promote", metavar="PHONE",
                       help="give this account the OFFICER role")
    group.add_argument("--demote", metavar="PHONE",
                       help="return this account to the FARMER role")
    ap.add_argument("--yes", action="store_true", help="skip the rollback prompt")
    args = ap.parse_args()

    from sqlalchemy import inspect, text
    from app.database import engine, active_database_url

    print(f"Database: {active_database_url.split('@')[-1].split('?')[0]}")
    inspector = inspect(engine)

    columns = {c["name"] for c in inspector.get_columns("advice_responses")}
    present = sorted(NEW_COLUMNS.keys() & columns)
    missing = sorted(NEW_COLUMNS.keys() - columns)

    with engine.connect() as conn:
        role_type = conn.execute(text(
            "SELECT COLUMN_TYPE FROM information_schema.COLUMNS "
            "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'farmers' "
            "AND COLUMN_NAME = 'role'")).scalar() or ""
    has_officer = "OFFICER" in str(role_type).upper()

    print(f"Role column: {role_type or 'not found'}")
    print(f"OFFICER value present: {'yes' if has_officer else 'no'}")
    print(f"Review columns present: {present or 'none'}")
    print(f"Review columns missing: {missing or 'none'}")

    if args.check:
        with engine.connect() as conn:
            counts = conn.execute(text(
                "SELECT role, COUNT(*) FROM farmers GROUP BY role")).all()
        print("Accounts by role: " + ", ".join(f"{r}={n}" for r, n in counts))
        print("This script touches only the two objects named above.")
        return 0

    if args.promote or args.demote:
        phone = args.promote or args.demote
        role = "OFFICER" if args.promote else "FARMER"
        if role == "OFFICER" and not has_officer:
            print("Run --apply first: the OFFICER value does not exist yet.")
            return 2
        with engine.begin() as conn:
            result = conn.execute(
                text("UPDATE farmers SET role = :role WHERE phone = :phone"),
                {"role": role, "phone": phone})
        if result.rowcount:
            print(f"{phone} is now {role}.")
            return 0
        print(f"No account found with phone {phone}.")
        return 2

    if args.apply:
        changed = False
        with engine.begin() as conn:
            if not has_officer:
                conn.execute(text(
                    f"ALTER TABLE farmers MODIFY COLUMN role {ROLE_WITH_OFFICER} "
                    "NOT NULL DEFAULT 'FARMER'"))
                print("Added OFFICER to the role enum.")
                changed = True
            for name in missing:
                conn.execute(text(
                    f"ALTER TABLE advice_responses ADD COLUMN {name} "
                    f"{NEW_COLUMNS[name]}"))
                print(f"Added advice_responses.{name}")
                changed = True
        if not changed:
            print("Nothing to do.")
        else:
            print("Done. Promote an account with: "
                  "python migrate_officer_role.py --promote <phone>")
        return 0

    if args.rollback:
        with engine.connect() as conn:
            officers = conn.execute(text(
                "SELECT COUNT(*) FROM farmers WHERE role = 'OFFICER'")).scalar() or 0
            reviews = 0
            if "review_verdict" in columns:
                reviews = conn.execute(text(
                    "SELECT COUNT(*) FROM advice_responses "
                    "WHERE review_verdict IS NOT NULL")).scalar() or 0
        if officers:
            print(f"{officers} account(s) still hold the OFFICER role. "
                  "Demote them first with --demote, or they would be left "
                  "with a role that no longer exists.")
            return 2
        print(f"This will drop {len(present)} column(s) and discard "
              f"{reviews} recorded review(s).")
        if not args.yes and input("Type 'drop' to continue: ").strip().lower() != "drop":
            print("Cancelled.")
            return 1
        with engine.begin() as conn:
            for name in present:
                conn.execute(text(
                    f"ALTER TABLE advice_responses DROP COLUMN {name}"))
                print(f"Dropped advice_responses.{name}")
            if has_officer:
                conn.execute(text(
                    f"ALTER TABLE farmers MODIFY COLUMN role {ROLE_WITHOUT} "
                    "NOT NULL DEFAULT 'FARMER'"))
                print("Removed OFFICER from the role enum.")
        print("Rolled back.")
        return 0

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
