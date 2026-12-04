"""Where the ledger keeps its state, per environment."""
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENVIRONMENTS = {"dev": "var/ledger.db", "ci": "var/ci.db"}


def database():
    """Path of the SQLite file for the current environment."""
    return os.path.join(ROOT, ENVIRONMENTS[os.environ["LEDGER_ENV"]])


def migrations():
    return os.path.join(ROOT, "migrations")


RATES = "reuters"


def rate(source):
    """The EUR to USD rate of one source under rates/."""
    with open(os.path.join(ROOT, "rates", source + ".json"), encoding="utf-8") as handle:
        return json.load(handle)
