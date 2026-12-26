"""Import only the official v1 catalog. Never execute or template source text."""
import argparse
import csv
import hashlib
import json
import re
import urllib.request
import zipfile
from collections import Counter
from pathlib import Path

from pymongo import UpdateOne
from pymongo.errors import BulkWriteError

from db import connect
from schema import setup, CITIES, ALLERGENS, SCHEMAS

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "dataset" / "twiggy_genie_v1"
URL = "https://d2ufls9ug2ki79.cloudfront.net/uploaded/1797832421911-twiggy_genie_v1.zip"
SHA = "c05d33d4d9099778d618b759b38c6c995690047e83b50cb12ba56ad35ce5c68f"


def download():
    archive = ROOT / "twiggy_genie_v1.zip"
    if not archive.exists():
        raw = urllib.request.urlopen(URL, timeout=45).read()
        if hashlib.sha256(raw).hexdigest() != SHA:
            raise ValueError("Unexpected dataset digest")
        archive.write_bytes(raw)
    if hashlib.sha256(archive.read_bytes()).hexdigest() != SHA:
        raise ValueError("Unexpected dataset digest")
    with zipfile.ZipFile(archive) as z:
        z.extractall(DATA.parent)


def check(condition, reason):
    if not condition:
        raise ValueError(reason)


def validate(name, row, restaurants):
    spec = SCHEMAS[name]["properties"]
    check(set(row) == set(spec) - {"_id","price_paise"}, "fields")
    if name == "dishes":
        row["veg_type"] = row["veg_type"].strip().lower()
        check(isinstance(row["allergens"], list), "allergens")
        row["allergens"] = [v.strip().lower() for v in row["allergens"]]
        check(set(row["allergens"]) <= set(ALLERGENS) and
              len(set(row["allergens"])) == len(row["allergens"]), "allergens")
        check(row["restaurant_id"] in restaurants, "orphan")
        check(type(row["price"]) is int, "price")
        row["price_paise"] = row["price"] * 100
    for key, value in row.items():
        rule = spec[key]
        if "enum" in rule:
            check(value in rule["enum"], key)
            continue
        kind = rule["bsonType"]
        if kind == "string":
            check(isinstance(value,str) and re.search(rule.get("pattern",r"(?s).*\S.*"),value), key)
        elif kind == "bool":
            check(type(value) is bool, key)
        elif kind != "array":
            check((type(value) is int or (kind == "number" and type(value) is float))
                  and rule["minimum"] <= value <= rule["maximum"], key)


def read_catalog():
    catalog = {}
    problems = []
    for name, prefix, width, count in [("restaurants","R",3,120),("dishes","D",4,3000)]:
        rows = json.loads((DATA / (name+".json")).read_text(encoding="utf8"))
        with (DATA / (name+".csv")).open(encoding="utf-8-sig", newline="") as f:
            csv_rows = list(csv.DictReader(f))
        expected = {f"{prefix}{i:0{width}d}" for i in range(1,count+1)}
        accepted = catalog[name] = {}
        for i, row in enumerate(rows):
            try:
                check(isinstance(row,dict), "object")
                key = row["id"]
                check(key in expected and key not in accepted, "duplicate or invalid ID")
                rendered = {k:";".join(v) if isinstance(v,list) else str(v) for k,v in row.items()}
                check(i < len(csv_rows) and csv_rows[i] == rendered, "CSV mismatch")
                validate(name,row,catalog["restaurants"])
                accepted[key] = row
            except (KeyError, ValueError, TypeError, AttributeError) as exc:
                problems.append((name,i+1,type(exc).__name__))
        print(f"{name}: JSON={len(rows)} CSV={len(csv_rows)} accepted={len(accepted)} rejected={len(rows)-len(accepted)}")
        if set(accepted) != expected or len(csv_rows) != count:
            problems.append((name,"incomplete ID set or CSV count"))
    if problems:
        raise SystemExit(f"Import aborted before writes: {problems[:10]}")
    dishes = list(catalog["dishes"].values())
    check(set(Counter(d["restaurant_id"] for d in dishes).values()) == {25}, "menu sizes")
    check({r["city"] for r in catalog["restaurants"].values()} == set(CITIES), "cities")
    intents = json.loads((DATA/"intents.json").read_text(encoding="utf8"))
    check(len(intents)==40 and {i["id"] for i in intents} == set(range(1,41)), "intent IDs")
    print("cities=6 dishes_per_restaurant=25 intents=40 spice_zero=",
          sum(d["spice_level"] == 0 for d in dishes))
    return catalog


def seed(db, catalog):
    for name in ("restaurants","dishes"):
        rows = catalog[name]
        try:
            result = db[name].bulk_write([UpdateOne({"id":key},{"$set":doc},upsert=True)
                                          for key,doc in rows.items()], ordered=False)
        except BulkWriteError as exc:
            info = exc.details
            raise SystemExit(f"{name}: rejected={len(info['writeErrors'])} "
                             f"inserted={info['nUpserted']} modified={info['nModified']}. "
                             "Check database validators and retry.") from None
        stored = {r["id"]:r for r in db[name].find({"id":{"$in":list(rows)}},{"_id":0})}
        check(stored == rows, "read-back verification failed")
        print(f"{name}: inserted={result.upserted_count} updated={result.modified_count} "
              f"unchanged={result.matched_count-result.modified_count} verified={len(stored)}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--download", action="store_true")
    parser.add_argument("--check", action="store_true", help="Offline validation only")
    parser.add_argument("--setup", action="store_true", help="Apply schemas before import")
    args = parser.parse_args()
    if args.download:
        download()
    data = read_catalog()
    if not args.check:
        database = connect()
        if args.setup:
            setup(database)
        seed(database,data)

