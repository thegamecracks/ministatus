import re
import sqlite3
import sys
from contextlib import closing
from typing import IO

import click

from ministatus import state
from ministatus.appdirs import DB_PATH
from ministatus.cli.commands.markers import mark_db
from ministatus.db import (
    DatabaseEncryptedError,
    EncryptionUnsupportedError,
    Secret,
    connect_sync,
    encrypt as db_encrypt,
)

ALREADY_DECRYPTED = click.style(
    "Database is already decrypted 😴",
    fg="yellow",
)
ALREADY_ENCRYPTED = click.style(
    "Database is already encrypted 😴",
    fg="yellow",
)
ENCRYPTION_NOT_SUPPORTED = click.style(
    "The current sqlite3 library does not support encryption 🙁",
    fg="red",
)
SUCCESSFUL_DECRYPTION = click.style(
    "Successfully decrypted!",
    fg="green",
)
SUCCESSFUL_ENCRYPTION = click.style(
    "Successfully encrypted!",
    fg="green",
)
WRONG_PASSWORD = click.style(
    "Database could not be decrypted. Wrong password?",
    fg="red",
)
IDENTIFIER_PATTERN = r'^CREATE(?:\s+[A-Z]+)+\s+("[^"]+?"|\S+)|^INSERT INTO ("[^"]+?"|\S+)'


# Don't use @mark_db() here, we need to handle decryption ourselves
@click.group()
def db() -> None:
    """Manage the application database."""


@db.command()
@click.argument("password", default=None, type=Secret)
def encrypt(password: Secret[str] | None) -> None:
    """Encrypt the database with a new password."""
    if state.DB_PASSWORD is not None:
        password = state.DB_PASSWORD
    elif password is None:
        password = click.prompt("Database Password", hide_input=True, type=Secret)
        assert isinstance(password, Secret)

    with closing(sqlite3.connect(DB_PATH)) as conn:
        try:
            db_encrypt(conn, password, rekey=True)
        except DatabaseEncryptedError:
            try:
                db_encrypt(conn, password)
                sys.exit(ALREADY_ENCRYPTED)
            except DatabaseEncryptedError:
                sys.exit(WRONG_PASSWORD)
        except EncryptionUnsupportedError:
            sys.exit(ENCRYPTION_NOT_SUPPORTED)

    click.echo(SUCCESSFUL_ENCRYPTION)


@db.command()
@click.argument("old", default=None, type=Secret)
@click.argument("new", default=None, type=Secret)
def reencrypt(old: Secret[str] | None, new: Secret[str] | None) -> None:
    """Re-encrypt the database with a new password."""
    with closing(sqlite3.connect(DB_PATH)) as conn:
        try:
            db_encrypt(conn, Secret(""))
            click.echo(ALREADY_DECRYPTED)
        except DatabaseEncryptedError:
            _decrypt_old(conn, old)
        except EncryptionUnsupportedError:
            sys.exit(ENCRYPTION_NOT_SUPPORTED)

        if new is None or not new.get_secret_value():
            new = click.prompt("New Password", hide_input=True, type=Secret)
            assert isinstance(new, Secret)

        db_encrypt(conn, new, rekey=True)
        click.echo(SUCCESSFUL_ENCRYPTION)


def _decrypt_old(conn: sqlite3.Connection, old: Secret[str] | None) -> None:
    if state.DB_PASSWORD is not None:
        old = state.DB_PASSWORD
    elif old is None or not old.get_secret_value():
        old = click.prompt("Old Password", hide_input=True, type=Secret)
        assert isinstance(old, Secret)

    try:
        db_encrypt(conn, old)
    except DatabaseEncryptedError:
        sys.exit(WRONG_PASSWORD)


@db.command()
@click.argument("password", default=None, type=Secret)
def decrypt(password: Secret[str] | None) -> None:
    """Decrypt the database with an old password."""
    if state.DB_PASSWORD is not None:
        password = state.DB_PASSWORD

    with closing(sqlite3.connect(DB_PATH)) as conn:
        try:
            conn.execute("SELECT * FROM sqlite_schema")
            sys.exit(ALREADY_DECRYPTED)
        except sqlite3.DatabaseError:
            pass

        if password is None:
            password = click.prompt("Database Password", hide_input=True, type=Secret)
            assert isinstance(password, Secret)

        try:
            db_encrypt(conn, password)
            db_encrypt(conn, Secret(""), rekey=True)
        except DatabaseEncryptedError:
            sys.exit(WRONG_PASSWORD)
        except EncryptionUnsupportedError:
            sys.exit(ENCRYPTION_NOT_SUPPORTED)

    click.echo(SUCCESSFUL_DECRYPTION)


@db.command()
@click.option("--inserts/--no-inserts", default=True, help="Output insert statements")
@click.option("--schema/--no-schema", default=True, help="Output database schema")
@click.option(
    "-i",
    "--include",
    help="Include only objects with the given prefix",
    multiple=True,
)
@click.option(
    "-e",
    "--exclude",
    help="Exclude objects with the given prefix",
    multiple=True,
)
@click.argument("dest", default="-", type=click.File("w", "utf-8"))
@mark_db()
def dump(  # noqa: C901
    inserts: bool,  # noqa: FBT001
    schema: bool,  # noqa: FBT001
    include: tuple[str, ...],
    exclude: tuple[str, ...],
    dest: IO[str],
) -> None:
    """Print an SQL source dump of the database."""

    def is_obj_included(obj: str) -> bool:
        # Try to find the identifier name used in the object.
        # This isn't perfect, but should be good enough for our schema.
        m = re.match(IDENTIFIER_PATTERN, obj)
        if m is None:
            return True  # Probably a statement like BEGIN TRANSACTION

        if not inserts and m[0].startswith("INSERT"):
            return False

        if not schema and m[0].startswith("CREATE"):
            return False

        name = m[2] or m[1]
        name = name.strip('"')

        if include and not any_pattern_matches(obj, name, include):
            return False

        if exclude and any_pattern_matches(obj, name, exclude):  # noqa: SIM103
            return False

        return True

    def any_pattern_matches(obj: str, name: str, patterns: tuple[str, ...]) -> bool:
        # Try to match the name directly, or an index/trigger referencing the name
        return any(name.startswith(p) or f"ON {p}" in obj for p in patterns)

    with connect_sync(transaction=False) as conn:
        if schema:
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            click.echo(f"PRAGMA user_version = {version};", file=dest)

        for obj in conn.iterdump():
            if is_obj_included(obj):
                click.echo(obj, file=dest)


@db.command()
def path() -> None:
    """Print the filepath to the database."""
    click.secho(DB_PATH, fg="cyan")
