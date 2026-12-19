import json
import os
import re
import secrets
import sqlite3
import tempfile
from contextlib import closing, contextmanager
from html import escape
from urllib.parse import urlencode, urlsplit
from pathlib import Path
from typing import Literal

from fastapi import HTTPException
from fastapi import Depends, FastAPI, Query
from fastapi.responses import HTMLResponse, JSONResponse

from fastapi import Form, Request

from fastapi.responses import RedirectResponse

from starlette.middleware.sessions import SessionMiddleware
from fastapi.staticfiles import StaticFiles

import bcrypt

from . import learning

BASE_DIR = Path(__file__).parent.parent
DATA_DIR = BASE_DIR / "data"
TEMPLATES_DIR = BASE_DIR / "templates"
DB_PATH = Path(os.environ.get("SITE_DB_PATH", BASE_DIR / "site.db"))


def session_secret():
    configured = os.environ.get("STUDY_SESSION_SECRET")
    if configured:
        if len(configured) < 32:
            raise RuntimeError("STUDY_SESSION_SECRET must contain at least 32 characters")
        return configured

    # Keep a stable, private per-installation secret outside the repository.
    target = Path.home() / ".kyodai-study-session-secret"
    try:
        saved = target.read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=target.parent, delete=False) as f:
            temporary = Path(f.name)
            f.write(secrets.token_urlsafe(48))
        try:
            try:
                os.link(temporary, target)
            except FileExistsError:
                pass
        finally:
            temporary.unlink()
        saved = target.read_text(encoding="utf-8").strip()
    if len(saved) < 32:
        raise RuntimeError("The site session secret is incomplete")
    return saved


app = FastAPI()
app.add_middleware(
    SessionMiddleware,
    secret_key=session_secret(),
    session_cookie="study_session",
    same_site="lax",
    https_only=os.environ.get("STUDY_COOKIE_SECURE", "1") != "0",
)
LOGIN_DUMMY_HASH = bcrypt.hashpw(secrets.token_bytes(32), bcrypt.gensalt())

PRIVATE_EXACT = {
    "/mock-exams",
    "/problems-page", "/problems", "/metadata", "/mypage", "/study-dashboard",
    "/my-mistakes", "/mypage-stats", "/year-progress", "/recent-solved",
    "/login", "/register", "/logout",
}
PRIVATE_PREFIXES = (
    "/problem/", "/problems/", "/add-mistake/", "/remove-mistake/",
    "/is-mistake/", "/mark-solved/", "/is-solved/", "/api/learning-records/",
)


@app.middleware("http")
async def no_cache_private_pages(request: Request, call_next):
    path = request.url.path
    origin = request.headers.get("origin")
    if (request.method == "POST" and origin and
        (path in {"/login", "/register"} or path.startswith(PRIVATE_PREFIXES))):
        try:
            valid = urlsplit(origin).netloc == request.url.netloc
        except ValueError:
            valid = False
        if not valid:
            return JSONResponse({"detail": "Cross-site request not allowed"}, status_code=403,
                                headers={"Cache-Control": "private, no-store"})
    response = await call_next(request)
    if path.rstrip("/") in PRIVATE_EXACT or path.startswith(PRIVATE_PREFIXES):
        response.headers["Cache-Control"] = "private, no-store"
    return response


def signed_in_user_id(request: Request):
    user_id = request.session.get("user_id")
    if type(user_id) is int and user_id > 0:
        return user_id
    return None


def require_user(request: Request):
    user_id = signed_in_user_id(request)
    if user_id is None:
        raise HTTPException(status_code=401, detail="Login required")
    return user_id


TOPIC_LEARNING_TAGS = {
    "KKT": ["stationarity", "complementary_slackness", "constraint_qualification"],
    "convex function": ["hessian_check", "convexity_proof"],
    "実行可能解": ["feasibility_check"],
    "大域的最適解": ["global_optimality"],
}


def to_list(value):
    if value is None or value == "":
        return []
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    return [str(value).strip()]


def normalize_problem(problem):
    normalized = dict(problem)
    normalized["topics"] = to_list(normalized.get("topics"))
    normalized["keywords"] = to_list(normalized.get("keywords"))

    try:
        normalized["difficulty"] = int(normalized["difficulty"])
    except (KeyError, TypeError, ValueError):
        normalized["difficulty"] = None

    learning_tags = set(normalized.get("learning_tags") or [])
    for topic in normalized["topics"]:
        learning_tags.update(TOPIC_LEARNING_TAGS.get(topic, []))
    normalized["learning_tags"] = sorted(learning_tags)

    proof_skills = set(normalized.get("proof_skills") or [])
    for keyword in normalized["keywords"]:
        key = keyword.lower()
        if "complementary" in key:
            proof_skills.add("complementary_slackness")
        if "stationary" in key:
            proof_skills.add("stationarity")
        if "hessian" in key:
            proof_skills.add("hessian_check")
    normalized["proof_skills"] = sorted(proof_skills)

    return normalized


def load_all_problems():
    problems = []

    for file in DATA_DIR.glob("H*.json"):
        with open(file, "r", encoding="utf-8") as f:
            problems.extend(json.load(f))

    return problems


def unique_values(problems, field):
    values = set()
    for problem in problems:
        value = problem.get(field)
        if isinstance(value, list):
            values.update(value)
        elif value not in (None, ""):
            values.add(value)
    return sorted(values)


@app.get("/metadata")
def get_metadata(_user_id: int = Depends(require_user)):
    problems = load_all_problems()
    return {
        "years": unique_values(problems, "year"),
        "types": unique_values(problems, "type"),
        "topics": unique_values(problems, "topics"),
        "keywords": unique_values(problems, "keywords"),
        "difficulties": unique_values(problems, "difficulty"),
        "proof_skills": unique_values(problems, "proof_skills"),
        "count": len(problems),
    }


@app.get("/", response_class=HTMLResponse)
def home(request: Request):
    nav = ('<a href="/logout">ログアウト</a>' if signed_in_user_id(request) else
           '<a href="/login">ログイン</a><a href="/register">新規登録</a>')
    content = (TEMPLATES_DIR / "home.html").read_text(encoding="utf-8")
    return site_html(content.replace("{{AUTH_NAV}}", nav),
                     headers={"Cache-Control": "private, no-store"})


@app.get("/problems-page", response_class=HTMLResponse)

def problems_page(request: Request):

    if signed_in_user_id(request) is None:
        return login_redirect(request)

    html_path = TEMPLATES_DIR / "index.html"

    with open(html_path, "r", encoding="utf-8") as f:

        return site_html(f.read())


@app.get("/mock-exams", response_class=HTMLResponse)
def mock_exams_page(request: Request):
    if signed_in_user_id(request) is None:
        return login_redirect(request)
    content = (TEMPLATES_DIR / "mock_exams.html").read_text(encoding="utf-8")
    return site_html(content)


@app.get("/problem/{problem_id}", response_class=HTMLResponse)
def problem_page(problem_id: str, request: Request):
    if signed_in_user_id(request) is None:
        return login_redirect(request)
    html_path = TEMPLATES_DIR / "problem.html"
    with open(html_path, "r", encoding="utf-8") as f:
        return site_html(f.read())


@app.get("/problems")

def get_problems(_user_id: int = Depends(require_user)):

    return load_all_problems_from_db()


@app.get("/problems/{problem_id}")
def get_problem(problem_id: str, _user_id: int = Depends(require_user)):
    problems = load_all_problems()
    for problem in problems:
        if problem["id"] == problem_id:
            return problem

    raise HTTPException(status_code=404, detail="Problem not found")

def load_all_problems_from_db():

    conn = sqlite3.connect(DB_PATH)

    conn.row_factory = sqlite3.Row

    cur = conn.cursor()

    cur.execute("SELECT * FROM problems")

    rows = cur.fetchall()

    problems = []

    for row in rows:

        problem = dict(row)

        cur.execute(

            "SELECT topic FROM problem_topics WHERE problem_id = ?",

            (problem["id"],)

        )

        problem["topics"] = [r["topic"] for r in cur.fetchall()]

        cur.execute(

            "SELECT keyword FROM problem_keywords WHERE problem_id = ?",

            (problem["id"],)

        )

        problem["keywords"] = [r["keyword"] for r in cur.fetchall()]

        problems.append(problem)

    conn.close()

    return problems

def safe_destination(value: str | None) -> str:
    """Only return to a known page on this site after signing in."""
    if not value or len(value) > 512 or not value.startswith("/") or value.startswith("//"):
        return "/mypage"
    if any(ch in value for ch in ("\\", "\r", "\n", "\t")):
        return "/mypage"
    try:
        target = urlsplit(value)
    except ValueError:
        return "/mypage"
    if target.scheme or target.netloc:
        return "/mypage"
    if target.path not in {"/", "/mypage", "/problems-page", "/mock-exams", "/ode", "/complex-functions", "/knowledge", "/knowledge/library"} and not re.fullmatch(
        r"/problem/[^/]+", target.path
    ):
        return "/mypage"
    return value


def login_redirect(request: Request):
    target = request.url.path
    if request.url.query:
        target += "?" + request.url.query
    return RedirectResponse("/login?" + urlencode({"next": safe_destination(target)}), status_code=303)


def auth_form(page, destination, error="", status_code=200):
    content = (TEMPLATES_DIR / f"{page}.html").read_text(encoding="utf-8")
    return HTMLResponse(
        content.replace("{{NEXT_VALUE}}", escape(safe_destination(destination), quote=True))
        .replace("{{FORM_ERROR}}", f'<p class="form-error" role="alert">{escape(error)}</p>' if error else ""),
        status_code=status_code,
    )


@app.get("/register")
def register_page(next: str | None = None):
    return auth_form("register", next)


@app.post("/register")
def register(username: str = Form(...), password: str = Form(...), next: str = Form("/mypage")):
    username = username.strip()
    if not username or len(username) > 80 or not 1 <= len(password.encode("utf-8")) <= 72:
        return auth_form("register", next, "ユーザー名とパスワードの長さを確認してください。", 400)

    password_hash = bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")
    try:
        with db_connection() as conn, conn:
            conn.execute(
                "INSERT INTO users (username, password_hash) VALUES (?, ?)",
                (username, password_hash),
            )
    except sqlite3.IntegrityError:
        return auth_form("register", next, "このユーザー名はすでに使われています。", 409)

    return RedirectResponse("/login?" + urlencode({"next": safe_destination(next)}), status_code=303)


@app.get("/login")
def login_page(request: Request, next: str | None = None):
    if signed_in_user_id(request) is not None:
        return RedirectResponse(safe_destination(next), status_code=303)
    return auth_form("login", next)


@app.post("/login")
def login(request: Request, username: str = Form(...), password: str = Form(...), next: str = Form("/mypage")):
    if not 1 <= len(password.encode("utf-8")) <= 72:
        return auth_form("login", next, "ユーザー名またはパスワードが正しくありません。", 401)

    with db_connection() as conn:
        user = conn.execute(
            "SELECT id, username, password_hash FROM users WHERE username = ?", (username.strip(),)
        ).fetchone()
    # Match the normal bcrypt work factor even when the name is unknown.
    stored = user["password_hash"].encode("utf-8") if user else LOGIN_DUMMY_HASH
    try:
        verified = bcrypt.checkpw(password.encode("utf-8"), stored)
    except ValueError:
        verified = False
    if not user or not verified:
        return auth_form("login", next, "ユーザー名またはパスワードが正しくありません。", 401)

    request.session.clear()
    request.session["user_id"] = user["id"]
    return RedirectResponse(safe_destination(next), status_code=303)


@app.get("/logout")
def logout(request: Request):
    request.session.clear()
    return RedirectResponse("/", status_code=303)


@contextmanager
def db_connection():
    with closing(sqlite3.connect(DB_PATH, timeout=10)) as conn:
        conn.row_factory = sqlite3.Row
        yield conn


def init_study_tables():
    with db_connection() as conn, conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS mistakes (
                user_id INTEGER NOT NULL,
                problem_id TEXT NOT NULL,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (user_id, problem_id)
            );
            CREATE TABLE IF NOT EXISTS study_mistakes (
                user_id INTEGER NOT NULL,
                problem_id TEXT NOT NULL,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (user_id, problem_id)
            );
            CREATE TABLE IF NOT EXISTS module_practice_records (
                user_id INTEGER NOT NULL,
                module TEXT NOT NULL,
                problem_id TEXT NOT NULL,
                state TEXT NOT NULL CHECK(state IN ('solved', 'review')),
                updated_at TEXT NOT NULL,
                PRIMARY KEY (user_id, module, problem_id)
            );
            CREATE TABLE IF NOT EXISTS study_migrations (
                name TEXT PRIMARY KEY
            );
            CREATE TABLE IF NOT EXISTS solved_problems (
                user_id INTEGER NOT NULL,
                problem_id TEXT NOT NULL,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (user_id, problem_id)
            );
        """)
        # The legacy public WSGI assigned guest mistakes to account 1. Preserve
        # its original table, but never attribute those shared rows to that user.
        shared = os.environ.get("STUDY_LEGACY_SHARED_USER")
        shared_user = int(shared) if shared else None
        conn.execute("BEGIN IMMEDIATE")
        key = "per-account-mistakes-v1"
        if conn.execute("SELECT 1 FROM study_migrations WHERE name = ?", (key,)).fetchone() is None:
            conn.execute("""
                INSERT OR IGNORE INTO study_mistakes (user_id, problem_id, created_at)
                SELECT m.user_id, m.problem_id, m.created_at
                FROM mistakes m JOIN users u ON u.id = m.user_id
                WHERE ? IS NULL OR m.user_id <> ?
            """, (shared_user, shared_user))
            conn.execute("INSERT INTO study_migrations (name) VALUES (?)", (key,))



init_study_tables()


def check_problem(conn, problem_id):
    if conn.execute("SELECT 1 FROM problems WHERE id = ?", (problem_id,)).fetchone() is None:
        raise HTTPException(status_code=404, detail="Problem not found")


@app.post("/add-mistake/{problem_id}")
def add_mistake(problem_id: str, user_id: int = Depends(require_user)):
    with db_connection() as conn, conn:
        check_problem(conn, problem_id)
        conn.execute(
            "INSERT OR IGNORE INTO study_mistakes (user_id, problem_id) VALUES (?, ?)", (user_id, problem_id)
        )
    return {"success": True}


@app.post("/mark-solved/{problem_id}")
def mark_solved(problem_id: str, user_id: int = Depends(require_user)):
    with db_connection() as conn, conn:
        check_problem(conn, problem_id)
        conn.execute(
            "INSERT OR IGNORE INTO solved_problems (user_id, problem_id) VALUES (?, ?)", (user_id, problem_id)
        )
    return {"success": True}


@app.post("/remove-mistake/{problem_id}")
def remove_mistake(problem_id: str, user_id: int = Depends(require_user)):
    with db_connection() as conn, conn:
        conn.execute("DELETE FROM study_mistakes WHERE user_id = ? AND problem_id = ?", (user_id, problem_id))
    return {"success": True}


@app.get("/is-mistake/{problem_id}")
def is_mistake(problem_id: str, user_id: int = Depends(require_user)):
    with db_connection() as conn:
        row = conn.execute(
            "SELECT 1 FROM study_mistakes WHERE user_id = ? AND problem_id = ?", (user_id, problem_id)
        ).fetchone()
    return {"saved": row is not None}


@app.get("/is-solved/{problem_id}")
def is_solved(problem_id: str, user_id: int = Depends(require_user)):
    with db_connection() as conn:
        row = conn.execute(
            "SELECT 1 FROM solved_problems WHERE user_id = ? AND problem_id = ?", (user_id, problem_id)
        ).fetchone()
    return {"solved": row is not None}


@app.get("/mypage", response_class=HTMLResponse)
def mypage(request: Request):
    if signed_in_user_id(request) is None:
        return login_redirect(request)
    return site_html((TEMPLATES_DIR / "mypage.html").read_text(encoding="utf-8"))


def exam_order(problem_id):
    """Order archive question labels by subquestion, not lexical Roman text."""
    label = problem_id.partition("-")[2].lower()
    match = re.match(r"([ivxlcdm]+)(?=$|[().-])", label)
    if match:
        digits = "ivxlcdm"
        values = [1, 5, 10, 50, 100, 500, 1000]
        parts = [values[digits.index(c)] for c in match[1]]
        return (sum(-n if i + 1 < len(parts) and n < parts[i + 1] else n
                    for i, n in enumerate(parts)), label)
    match = re.match(r"[0-9]+", label)
    return (int(match[0]) if match else float("inf"), label)


def study_dashboard_data(user_id, with_next=False):
    with db_connection() as conn:
        # Use one SQLite snapshot for the list and counters on the same page.
        conn.execute("BEGIN")
        years = [
            dict(row) for row in conn.execute("""
                SELECT p.year, COUNT(*) AS total, COUNT(s.problem_id) AS solved
                FROM problems p
                LEFT JOIN solved_problems s ON s.problem_id = p.id AND s.user_id = ?
                GROUP BY p.year ORDER BY p.year DESC
            """, (user_id,))
        ]
        mistakes = [
            dict(row) for row in conn.execute("""
                SELECT m.problem_id, p.year, m.created_at
                FROM study_mistakes m LEFT JOIN problems p ON p.id = m.problem_id
                WHERE m.user_id = ? ORDER BY m.created_at DESC, m.problem_id
            """, (user_id,))
        ]
        solved = [
            dict(row) for row in conn.execute("""
                SELECT s.problem_id, p.year, s.created_at
                FROM solved_problems s LEFT JOIN problems p ON p.id = s.problem_id
                WHERE s.user_id = ? ORDER BY s.created_at DESC, s.rowid DESC
            """, (user_id,))
        ]
        next_exam = None
        if with_next:
            unsolved = conn.execute("""
                SELECT p.id AS problem_id, p.year FROM problems p
                WHERE NOT EXISTS (
                    SELECT 1 FROM solved_problems s
                    WHERE s.user_id = ? AND s.problem_id = p.id
                )
                ORDER BY p.year DESC
            """, (user_id,)).fetchall()
            if unsolved:
                preferred = next((row["year"] for row in solved if row["year"] is not None), None)
                year = preferred if any(row["year"] == preferred for row in unsolved) else unsolved[0]["year"]
                year_rows = (row for row in unsolved if row["year"] == year)
                next_exam = dict(min(year_rows, key=lambda row: exam_order(row["problem_id"])))
    for year in years:
        year["rate"] = round(100 * year["solved"] / year["total"], 1)
    total = sum(year["total"] for year in years)
    completed = sum(year["solved"] for year in years)
    return {
        "total": {"problems": total, "solved": completed, "mistakes": len(mistakes),
                  "rate": round(100 * completed / total, 1) if total else 0},
        "years": years, "mistakes": mistakes, "solved": solved,
        **({"next_exam": next_exam} if with_next else {}),
        "learning": [record_summary(name, user_id) for name in learning.MODULES],
    }


@app.get("/study-dashboard")
def study_dashboard(user_id: int = Depends(require_user)):
    return study_dashboard_data(user_id, with_next=True)


# Keep existing study endpoints working for old tabs and direct links.
@app.get("/my-mistakes")
def my_mistakes(user_id: int = Depends(require_user)):
    return study_dashboard_data(user_id)["mistakes"]


@app.get("/mypage-stats")
def mypage_stats(user_id: int = Depends(require_user)):
    total = study_dashboard_data(user_id)["total"]
    return {"solved": total["solved"], "mistakes": total["mistakes"], "reviewed": 0}


@app.get("/year-progress")
def year_progress(user_id: int = Depends(require_user)):
    dashboard = study_dashboard_data(user_id)
    return {"total": dashboard["total"], "years": dashboard["years"]}


@app.get("/recent-solved")
def recent_solved(user_id: int = Depends(require_user)):
    return study_dashboard_data(user_id)["solved"][:5]


NAV_KNOWLEDGE = '<a href="/knowledge">基礎知識</a>'


def site_html(content, headers=None, active=None):
    # All existing navigation headers share this link. Limit insertion to
    # the first occurrence so a separate learning-page CTA is not altered.
    links = []
    for name, path in (("ode", "/ode"), ("complex", "/complex-functions")):
        label = learning.MODULES[name][0]
        current = ' aria-current="page"' if active == name else ""
        links.append(f'<a class="module-nav-link" href="{path}"{current}>{label}</a>')
    knowledge = ('<a href="/knowledge" aria-current="page">基礎知識</a>'
                 if active == "optimization" else NAV_KNOWLEDGE)
    return HTMLResponse(
        content.replace(NAV_KNOWLEDGE, "\n    ".join([knowledge, *links]), 1),
        headers=headers,
    )


def module_page(name, request):
    title, number = learning.MODULES[name]
    nav = ('<a href="/logout">ログアウト</a>' if signed_in_user_id(request) else
           '<a href="/login">ログイン</a><a href="/register">新規登録</a>')
    template = (TEMPLATES_DIR / "learning_module.html").read_text(encoding="utf-8")
    return site_html(template.replace("{{MODULE}}", name).replace("{{TITLE}}", title)
                     .replace("{{NUMBER}}", number).replace("{{AUTH_NAV}}", nav)
                     .replace("{{MODULE_EXTRA_LINK}}", '<a href="/knowledge/library">従来の基礎知識・過去問向け解説</a>'
                              if name == "optimization" else "")
                     .replace("{{ACCOUNT}}", "yes" if signed_in_user_id(request) else "no"),
                     headers={"Cache-Control": "private, no-store"}, active=name)


@app.get("/ode", response_class=HTMLResponse)
def ode_page(request: Request):
    return module_page("ode", request)


@app.get("/complex-functions", response_class=HTMLResponse)
def complex_page(request: Request):
    return module_page("complex", request)


@app.get("/api/learning/{name}")
def learning_overview(name: str):
    return learning.overview(name)


def module_progress(name, user_id):
    bank = learning.course(name)["problems"]
    valid = {p["id"]: p for p in bank}
    with db_connection() as conn:
        saved = conn.execute("""
            SELECT problem_id, state, updated_at
            FROM module_practice_records WHERE user_id = ? AND module = ?
            ORDER BY updated_at DESC, problem_id
        """, (user_id, name)).fetchall()
    rows = [row for row in saved if row["problem_id"] in valid]
    last = valid[rows[0]["problem_id"]] if rows else None
    return {
        "module": name, "title": learning.MODULES[name][0], "total": len(bank),
        "solved": sum(r["state"] == "solved" for r in rows),
        "review": sum(r["state"] == "review" for r in rows),
        "last_topic": last["topic"] if last else None,
        "records": {r["problem_id"]: r["state"] for r in rows},
    }


def record_summary(name, user_id):
    return {key: value for key, value in module_progress(name, user_id).items() if key != "records"}


@app.get("/api/learning-records/{name}")
def learning_records(name: str, user_id: int = Depends(require_user)):
    return module_progress(name, user_id)


@app.post("/api/learning-records/{name}/{problem_id}")
def set_learning_record(
    name: str,
    problem_id: str,
    state: Literal["solved", "review", "clear"] = Form(...),
    user_id: int = Depends(require_user),
):
    if not any(problem["id"] == problem_id for problem in learning.course(name)["problems"]):
        raise HTTPException(status_code=404, detail="Practice problem not found")
    with db_connection() as conn, conn:
        if state == "clear":
            conn.execute("""DELETE FROM module_practice_records
                            WHERE user_id = ? AND module = ? AND problem_id = ?""", (user_id, name, problem_id))
        else:
            conn.execute("""
                INSERT INTO module_practice_records (user_id, module, problem_id, state, updated_at)
                VALUES (?, ?, ?, ?, strftime('%Y-%m-%d %H:%M:%f', 'now'))
                ON CONFLICT(user_id, module, problem_id) DO UPDATE
                SET state = excluded.state, updated_at = excluded.updated_at
            """, (user_id, name, problem_id, state))
    return module_progress(name, user_id)


@app.get("/api/learning/{name}/practice")
def learning_practice(
    name: str,
    request: Request,
    topic: str = Query(default="", max_length=120),
    seen: str = Query(default="", max_length=4096),
    previous: str = Query(default="", max_length=80),
    mode: Literal["all", "unseen", "review"] = "all",
    kind: Literal["all", "calculation", "derivation", "proof"] = "all",
    form: Literal["all", "single", "multi"] = "all",
):
    records = None
    if mode != "all":
        records = module_progress(name, require_user(request))["records"]
    return JSONResponse(learning.draw(name, topic, seen, previous, records, mode, kind, form),
                        headers={"Cache-Control": "no-store" if mode == "all" else "private, no-store"})


@app.get("/knowledge")
def knowledge_page(request: Request):
    return module_page("optimization", request)


@app.get("/knowledge/library", response_class=HTMLResponse)
def knowledge_library_page():
    html_path = TEMPLATES_DIR / "knowledge.html"

    with open(html_path, "r", encoding="utf-8") as f:
        return site_html(f.read())
    
@app.get("/knowledge/euclidean-kkt")

def euclidean_kkt_page():

    html_path = TEMPLATES_DIR / "knowledge_kkt.html"

    with open(html_path, "r", encoding="utf-8") as f:

        return site_html(f.read())

@app.get("/knowledge/euclidean-duality")
def euclidean_duality_page():
    html_path = TEMPLATES_DIR / "knowledge_duality.html"

    with open(html_path, "r", encoding="utf-8") as f:
        return site_html(f.read())


@app.get("/knowledge/gradient-descent")
def gradient_descent_page():
    html_path = TEMPLATES_DIR / "knowledge_gradient_descent.html"

    with open(html_path, "r", encoding="utf-8") as f:
        return site_html(f.read())


@app.get("/knowledge/riemannian-gradient")
def riemannian_gradient_page():
    html_path = TEMPLATES_DIR / "knowledge_riemannian_gradient.html"

    with open(html_path, "r", encoding="utf-8") as f:
        return site_html(f.read())

@app.get("/knowledge/newton-method")
def newton_method_page():
    html_path = TEMPLATES_DIR / "knowledge_newton_method.html"
    with open(html_path, "r", encoding="utf-8") as f:
        return site_html(f.read())


@app.get("/knowledge/retraction")
def retraction_page():
    html_path = TEMPLATES_DIR / "knowledge_retraction.html"
    with open(html_path, "r", encoding="utf-8") as f:
        return site_html(f.read())


@app.get("/knowledge/vector-transport")
def vector_transport_page():
    html_path = TEMPLATES_DIR / "knowledge_vector_transport.html"
    with open(html_path, "r", encoding="utf-8") as f:
        return site_html(f.read())


@app.get("/knowledge/riemannian-cg")
def riemannian_cg_page():
    html_path = TEMPLATES_DIR / "knowledge_riemannian_cg.html"
    with open(html_path, "r", encoding="utf-8") as f:
        return site_html(f.read())

@app.get("/knowledge/linear-algebra")

def linear_algebra_page():

    html_path = TEMPLATES_DIR / "knowledge_linear_algebra.html"

    with open(html_path, "r", encoding="utf-8") as f:

        return site_html(f.read())

@app.get("/knowledge/calculus")

def calculus_page():

    html_path = TEMPLATES_DIR / "knowledge_calculus.html"

    with open(html_path, "r", encoding="utf-8") as f:

        return site_html(f.read())

@app.get("/knowledge/convex-set")

def convex_set_page():

    html_path = TEMPLATES_DIR / "knowledge_convex_set.html"

    with open(html_path, "r", encoding="utf-8") as f:

        return site_html(f.read())

@app.get("/knowledge/convex-function")

def convex_function_page():

    html_path = TEMPLATES_DIR / "knowledge_convex_function.html"

    with open(html_path, "r", encoding="utf-8") as f:

        return site_html(f.read())
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")
