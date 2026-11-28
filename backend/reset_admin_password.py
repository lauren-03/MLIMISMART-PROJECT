# -*- coding: utf-8 -*-
"""Set a new password for the administrator account.

    python reset_admin_password.py

The password is typed at the prompt and is never shown on screen, never
written to a file, and never passed on the command line, so it does not
reach the shell history. Only the hash is stored, which is the same
treatment every other account receives.

Use --phone to reset a different account, for example an extension
officer who has forgotten theirs:

    python reset_admin_password.py --phone 0990322997
"""
from __future__ import annotations

import argparse
import getpass
import sys


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Set a new password for an account, typed at a prompt.")
    ap.add_argument("--phone", default=None,
                    help="account to reset; the administrator by default")
    args = ap.parse_args()

    # Checked before anything else: getpass on Windows reads the console
    # directly, so a redirected or piped stdin blocks here rather than
    # failing, leaving the command apparently hung.
    if not sys.stdin.isatty():
        print("Run this directly in a terminal. The password has to be "
              "typed at a prompt so that it is never stored or echoed.")
        return 2

    from sqlalchemy import select, text
    from app.database import engine, active_database_url
    from app.models import Farmer, Role
    from app.security import hash_password, password_problems
    from sqlalchemy.orm import Session

    print("Database: " + active_database_url.split("@")[-1].split("?")[0])

    with Session(engine) as db:
        if args.phone:
            digits = "".join(c for c in args.phone if c.isdigit())
            account = db.scalar(select(Farmer).where(Farmer.phone == digits))
        else:
            account = db.scalar(select(Farmer).where(Farmer.role == Role.ADMIN))

        if not account:
            print("No such account was found.")
            return 2

        print("Account : " + account.name)
        print("Phone   : " + account.phone)
        print("Role    : " + str(getattr(account.role, "value", account.role)))
        print()

        try:
            first = getpass.getpass("New password (not shown as you type): ")
            again = getpass.getpass("Type it again to confirm: ")
        except (EOFError, KeyboardInterrupt):
            print("\nCancelled. Nothing was changed.")
            return 1

        if first != again:
            print("The two entries did not match. Nothing was changed.")
            return 1

        problems = password_problems(first, name=account.name,
                                     phone=account.phone)
        if problems:
            print("That password is too weak: " + problems[0])
            print("Nothing was changed.")
            return 1

        account.password_hash = hash_password(first)
        db.commit()

    print()
    print("Done. The password has been changed.")
    print("Sign in at https://mlimismart.onrender.com/login with the phone "
          "number above.")
    print("The password was not printed here and is not in your shell "
          "history. Write it down somewhere safe.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
