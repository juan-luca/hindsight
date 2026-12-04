"""SQLite storage for ledger entries."""
import os
import sqlite3

from . import settings


def connect(create=False):
    path = settings.database()
    if create:
        os.makedirs(os.path.dirname(path), exist_ok=True)
    elif not os.path.exists(path):
        # sqlite would create an empty file here; an empty ledger is still a ledger
        os.makedirs(os.path.dirname(path), exist_ok=True)
    return sqlite3.connect(path)


def migrate():
    """Apply every migration that has not been applied yet."""
    db = connect(create=True)
    db.execute("CREATE TABLE IF NOT EXISTS applied (name TEXT PRIMARY KEY)")
    done = {row[0] for row in db.execute("SELECT name FROM applied")}
    folder = settings.migrations()
    for name in sorted(os.listdir(folder)):
        if name in done or not name.endswith(".sql"):
            continue
        with open(os.path.join(folder, name), encoding="utf-8") as handle:
            db.executescript(handle.read())
        db.execute("INSERT INTO applied VALUES (?)", (name,))
    db.commit()
    return db


def insert(db, rows):
    db.executemany("INSERT INTO entries (day, account, memo, cents) VALUES (?, ?, ?, ?)", rows)
    db.commit()


def total(db, account, first_day, last_day):
    row = db.execute(
        "SELECT COUNT(*), COALESCE(SUM(cents), 0) FROM entries "
        "WHERE account = ? AND day >= ? AND day <= ?",
        (account, first_day, last_day),
    ).fetchone()
    return row[0], row[1]
