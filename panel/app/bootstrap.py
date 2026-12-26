"""Bootstrap CLI: initialise the database, create/reset the admin user or issue a
single-use first-run setup token.

Usage (from the panel directory):
    python -m app.bootstrap [--data-dir DIR] [--username admin]
                            [--password PASS] [--reset-password]
    python -m app.bootstrap [--data-dir DIR] --issue-setup-token
                            [--setup-ttl SECONDS]

Output is machine readable for install-panel.sh:
    CREATED admin
    PASSWORD <generated-password>     (only when --password was not given)

    USERS_EXIST                       (--issue-setup-token when an admin exists)
    SETUP_TOKEN <token>
    SETUP_EXPIRES_AT <unix-ts>
    SETUP_URL <public-url-or-empty>
"""

from __future__ import annotations

import argparse
import secrets
import sys

from . import db, store
from .security import hash_password


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="nodeguard-bootstrap")
    parser.add_argument("--data-dir", default="")
    parser.add_argument("--username", default="admin")
    parser.add_argument("--password", default="")
    parser.add_argument("--reset-password", action="store_true")
    parser.add_argument("--issue-setup-token", action="store_true")
    parser.add_argument("--setup-ttl", type=int, default=store.SETUP_TOKEN_TTL)
    args = parser.parse_args(argv)

    if args.data_dir:
        db.set_data_dir(args.data_dir)
    db.init_db()

    if args.issue_setup_token:
        if store.count_users() > 0:
            print("USERS_EXIST")
            return 0
        if args.setup_ttl < 60 or args.setup_ttl > 3600:
            print("setup ttl must be between 60 and 3600 seconds", file=sys.stderr)
            return 2
        token, expires_at = store.issue_setup_token(args.setup_ttl)
        print(f"SETUP_TOKEN {token}")
        print(f"SETUP_EXPIRES_AT {expires_at}")
        print(f"SETUP_URL {store.get_setting('public_url', '').strip()}")
        return 0

    username = args.username.strip()
    if not username:
        print("username is empty", file=sys.stderr)
        return 2
    existing = store.get_user_by_username(username)
    if existing is not None and not args.reset_password:
        print(f"USER_EXISTS {username}")
        return 0

    password = args.password
    generated = False
    if not password:
        password = secrets.token_urlsafe(12)
        generated = True
    if len(password) < 8:
        print("password must be at least 8 characters", file=sys.stderr)
        return 2

    if existing is None:
        store.create_user(username, hash_password(password))
        print(f"CREATED {username}")
    else:
        store.update_user_password(int(existing["id"]), hash_password(password))
        print(f"RESET {username}")
    if generated:
        print(f"PASSWORD {password}")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
