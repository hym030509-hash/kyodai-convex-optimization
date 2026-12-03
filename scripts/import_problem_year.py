"""Add one year of exam problems without replacing the site's database."""
import argparse
import json
import re
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIELDS = ("id", "year", "problem", "type", "difficulty", "common_text",
          "problem_text", "solution_text", "latex_source")


def import_year(code, db_path):
    if not re.fullmatch(r"H\d{2}", code):
        raise ValueError("Specify a year code such as H23")
    problems = json.loads((ROOT / "data" / f"{code}.json").read_text(encoding="utf-8"))
    if not problems:
        raise ValueError("No problems to import")
    ids = [p["id"] for p in problems]
    if len(set(ids)) != len(ids) or not all(i.startswith(f"{code}-") for i in ids):
        raise ValueError("Duplicate or mismatched problem IDs")
    rows = [tuple(p[k] for k in FIELDS) for p in problems]
    with sqlite3.connect(Path(db_path).resolve().as_uri() + "?mode=rw", uri=True) as conn:
        columns = ", ".join(FIELDS)
        placeholders = ", ".join("?" for _ in FIELDS)
        updates = ", ".join(f"{k} = excluded.{k}" for k in FIELDS if k != "id")
        conn.executemany(
            f"INSERT INTO problems ({columns}) VALUES ({placeholders}) "
            f"ON CONFLICT(id) DO UPDATE SET {updates}", rows,
        )
        for table, column, field in [
            ("problem_topics", "topic", "topics"),
            ("problem_keywords", "keyword", "keywords"),
        ]:
            conn.executemany(f"DELETE FROM {table} WHERE problem_id = ?", [(i,) for i in ids])
            conn.executemany(
                f"INSERT INTO {table} (problem_id, {column}) VALUES (?, ?)",
                [(p["id"], value) for p in problems for value in dict.fromkeys(p[field])],
            )
    return len(rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("year", help="Year code, e.g. H23")
    parser.add_argument("--db", type=Path, default=ROOT / "site.db")
    args = parser.parse_args()
    print(f"Imported {import_year(args.year, args.db)} questions for {args.year}.")
