"""Read-only course content and random practice draws for the learning modules."""
import json
import secrets
from collections import Counter
from functools import lru_cache
from pathlib import Path

from fastapi import HTTPException

MODULES = {
    "ode": ("常微分方程", "01"),
    "complex": ("複素関数", "02"),
    "optimization": ("連続最適化", "03"),
}
CONTENT_DIR = Path(__file__).resolve().parents[1] / "learning-content"


@lru_cache(maxsize=len(MODULES))
def course(name):
    if name not in MODULES:
        raise HTTPException(status_code=404, detail="Module not found")
    return json.loads((CONTENT_DIR / f"{name}.json").read_text(encoding="utf-8"))


def practice_topic(problem):
    return problem.get("category", problem["topic"])


def practice_kind(problem):
    return problem.get("kind", "calculation")


def practice_format(problem):
    return problem.get("format", "single")


def overview(name):
    content = course(name)
    topics = Counter(practice_topic(p) for p in content["problems"])
    facets = Counter(
        (practice_topic(p), practice_kind(p), practice_format(p)) for p in content["problems"]
    )
    return {
        key: content[key] for key in ("title", "subtitle", "sections", "references")
    } | {
        "topics": [{"name": k, "count": v} for k, v in topics.items()],
        "total": sum(topics.values()),
        "facets": [{"topic": t, "kind": k, "format": f, "count": n}
                   for (t, k, f), n in facets.items()],
    }


def draw(name, topic="", seen="", previous="", records=None, mode="all", kind="all", form="all"):
    all_questions = course(name)["problems"]
    bank = [p for p in all_questions if not topic or practice_topic(p) == topic]
    if not bank:
        raise HTTPException(status_code=404, detail="Practice topic not found")
    bank = [p for p in bank if (kind == "all" or practice_kind(p) == kind)
            and (form == "all" or practice_format(p) == form)]
    if mode != "all":
        records = records or {}
        if mode == "review":
            bank = [p for p in bank if records.get(p["id"]) == "review"]
        elif mode == "unseen":
            bank = [p for p in bank if p["id"] not in records]
    if not bank:
        return {"problem": None, "restarted": False, "total": 0}
    known = {p["id"] for p in bank}
    already_drawn = set(seen.split(",")) & known
    left = [p for p in bank if p["id"] not in already_drawn]
    restarted = not left
    if restarted:
        left = [p for p in bank if p["id"] != previous] or bank
    chosen = secrets.choice(left)
    return {"problem": chosen | {"kind": practice_kind(chosen), "format": practice_format(chosen)},
            "restarted": restarted, "total": len(bank)}
