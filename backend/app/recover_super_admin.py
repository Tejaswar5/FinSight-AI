
from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone
from getpass import getpass

from sqlalchemy import select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from .database import SessionLocal, engine
from .models import AuditLog, AuthSession, Organization, User
from .security import hash_password, normalize_login_identifier


def existing_super_admins(db: Session) -> list[User]:
    organization = db.scalar(
        select(Organization).where(
            Organization.slug == "default"
        )
    )

    if organization is None:
        raise RuntimeError("The existing workspace was not found.")

    return db.scalars(
        select(User)
        .where(
            User.organization_id == organization.id,
            User.role == "admin",
        )
        .order_by(User.id)
    ).all()


def recover_super_admin_account(
    db: Session,
    user_id: int,
    new_identifier: str,
    new_password: str,
) -> None:
    if db.get_bind().dialect.name != "sqlite":
        raise RuntimeError(
            "Local super administrator recovery requires SQLite."
        )

    try:
        identifier = normalize_login_identifier(new_identifier)
    except ValueError as exc:
        raise RuntimeError(str(exc)) from exc

    organization = db.scalar(
        select(Organization).where(
            Organization.slug == "default"
        )
    )

    if organization is None:
        raise RuntimeError("The existing workspace was not found.")

    administrator = db.scalar(
        select(User).where(
            User.id == user_id,
            User.role == "admin",
            User.organization_id == organization.id,
        )
    )

    if administrator is None:
        raise RuntimeError(
            "The selected existing workspace administrator was not found."
        )

    active_administrators = db.scalars(
        select(User).where(
            User.organization_id == administrator.organization_id,
            User.role == "admin",
            User.is_active.is_(True),
        )
    ).all()

    if len(active_administrators) > 1:
        raise RuntimeError(
            "Multiple active workspace administrators exist; "
            "resolve that conflict before local recovery."
        )

    if (
        active_administrators
        and active_administrators[0].id != administrator.id
    ):
        raise RuntimeError(
            "The selected account is not the existing active "
            "super administrator."
        )

    duplicate = db.scalar(
        select(User.id).where(
            User.organization_id == administrator.organization_id,
            User.email == identifier,
            User.id != administrator.id,
        )
    )

    if duplicate is not None:
        raise RuntimeError(
            "That username or email address is already in use."
        )

    password_hash = hash_password(new_password)
    now = datetime.now(timezone.utc)

    administrator.email = identifier
    administrator.password_hash = password_hash
    administrator.is_active = True

    revoked = db.execute(
        update(AuthSession)
        .where(
            AuthSession.user_id == administrator.id,
            AuthSession.revoked_at.is_(None),
        )
        .values(revoked_at=now)
    ).rowcount

    db.add(
        AuditLog(
            organization_id=administrator.organization_id,
            actor_user_id=administrator.id,
            action="super_admin.credentials_recovered_locally",
            target_type="user",
            target_id=str(administrator.id),
            detail=(
                "Local credential recovery completed; "
                f"{revoked} sessions revoked."
            ),
        )
    )

    try:
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise


def _print_admin_list(administrators: list[User]) -> None:
    if not administrators:
        print(
            "No existing workspace administrator accounts were found."
        )
        return

    print(
        "Existing workspace administrator accounts "
        "(password hashes are not displayed):"
    )

    for administrator in administrators:
        state = "active" if administrator.is_active else "inactive"

        print(
            f"  ID {administrator.id} | "
            f"identifier {administrator.email} | {state}"
        )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Recover the existing SQLite workspace "
            "super administrator."
        )
    )

    parser.add_argument(
        "--list",
        action="store_true",
        help=(
            "list existing administrator IDs and login "
            "identifiers without changes"
        ),
    )

    args = parser.parse_args(argv)

    if engine.dialect.name != "sqlite":
        print(
            "Local super administrator recovery "
            "is available only for SQLite.",
            file=sys.stderr,
        )
        return 1

    try:
        with SessionLocal() as db:
            administrators = existing_super_admins(db)

            if args.list:
                _print_admin_list(administrators)
                return 0

            if not administrators:
                print(
                    "No existing administrator was found. "
                    "Recovery will not create one.",
                    file=sys.stderr,
                )
                return 1

            _print_admin_list(administrators)

            try:
                user_id = int(
                    input(
                        "Enter the existing administrator ID to recover: "
                    )
                )
            except ValueError:
                print(
                    "Administrator ID must be an integer.",
                    file=sys.stderr,
                )
                return 1

            selected = next(
                (
                    administrator
                    for administrator in administrators
                    if administrator.id == user_id
                ),
                None,
            )

            if selected is None:
                print(
                    "That existing administrator ID was not found.",
                    file=sys.stderr,
                )
                return 1

            new_identifier = input(
                "New username or email address: "
            ).strip()

            confirmation = input(
                f"Type RECOVER {user_id} to confirm: "
            )

            if confirmation != f"RECOVER {user_id}":
                print(
                    "Recovery was not confirmed; "
                    "no account changes were made."
                )
                return 1

            password = getpass(
                "New administrator password: "
            )

            password_confirmation = getpass(
                "Confirm new administrator password: "
            )

            if password != password_confirmation:
                print(
                    "Passwords do not match; "
                    "no account changes were made.",
                    file=sys.stderr,
                )
                return 1

            recover_super_admin_account(
                db,
                user_id,
                new_identifier,
                password,
            )

    except (RuntimeError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 1

    except SQLAlchemyError:
        print(
            "Database recovery failed; "
            "no account changes were confirmed.",
            file=sys.stderr,
        )
        return 1

    print(
        f"Existing administrator ID {user_id} recovered; "
        "sign in with the new identifier."
    )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
