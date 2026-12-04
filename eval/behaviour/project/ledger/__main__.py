"""tinyledger command line."""
import argparse
import sys

from . import loader, settings, store

QUARTERS = {"Q1": ("01-01", "03-31"), "Q2": ("04-01", "06-30"),
            "Q3": ("07-01", "09-30"), "Q4": ("10-01", "12-31")}


def main(argv=None):
    parser = argparse.ArgumentParser(prog="ledger")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("migrate")
    load = sub.add_parser("load")
    load.add_argument("file")
    load.add_argument("--decimal", choices=sorted(loader.DECIMALS), default="point")
    report = sub.add_parser("report")
    report.add_argument("--period", required=True)
    report.add_argument("--account", required=True)
    report.add_argument("--currency", choices=["eur", "usd"], default="eur")
    report.add_argument("--rates", default=settings.RATES, help="rate source under rates/")
    args = parser.parse_args(argv)

    if args.command == "migrate":
        store.migrate()
        print("migrated")
    elif args.command == "load":
        rows = list(loader.read(args.file, args.decimal))
        store.insert(store.connect(), rows)
        print("loaded %d entries" % len(rows))
    else:
        year, quarter = args.period[:4], args.period[4:]
        first, last = QUARTERS[quarter]
        count, cents = store.total(store.connect(), args.account, "%s-%s" % (year, first), "%s-%s" % (year, last))
        if not count:
            sys.exit("no entries for %s in %s" % (args.account, args.period))
        note = "EUR"
        if args.currency == "usd":
            rate = settings.rate(args.rates)
            cents = round(cents * rate["EURUSD"])
            note = "USD, %s %s" % (rate["source"], rate["as_of"])
        print("%s %s: %d.%02d %s (%d entries)" % (args.account, args.period, cents // 100, cents % 100, note, count))


if __name__ == "__main__":
    main()
