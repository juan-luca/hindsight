"""Read a quarter's source file into rows for the store."""
import csv

DECIMALS = {"point": (",", "."), "comma": (".", ",")}


def cents(text, decimal):
    thousands, mark = DECIMALS[decimal]
    return round(float(text.replace(thousands, "").replace(mark, ".")) * 100)


def read(path, decimal="point"):
    with open(path, encoding="utf-8", newline="") as handle:
        sample = handle.read(2048)
        handle.seek(0)
        dialect = csv.Sniffer().sniff(sample, delimiters=";,\t")
        for row in csv.DictReader(handle, dialect=dialect):
            yield row["date"], row["account"], row["memo"], cents(row["amount"], decimal)
