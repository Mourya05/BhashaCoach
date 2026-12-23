import os
import sqlite3
import uuid
from collections import OrderedDict
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

load_dotenv()

DB_PATH = Path("bhashacoach.db")

MAX_SKILL_LEVEL = 3
VALID_LANGUAGES = {"hinglish", "tenglish", "tanglish", "marathi", "english"}
VALID_GOALS = {"tenses", "interview_intro", "excel_basics"}
VALID_VOICE_GENDERS = {"female", "male"}
TOPIC_DEFAULT_TITLES = {
    "tenses": "Spoken English & Tenses",
    "interview_intro": "Interview Self-Intro",
    "excel_basics": "Excel Basics & VLOOKUP",
    "general": "New Chat",
}

_pg_pool: Any = None
_pg_pool_url: str | None = None

_SYNC_CACHE_MAX = 1000
_sync_cache: OrderedDict[str, tuple[str, str, str]] = OrderedDict()


def get_db_backend() -> str:
    db_url = (os.getenv("DATABASE_URL") or "").strip()
    force_sqlite = (os.getenv("BHASHACOACH_FORCE_SQLITE") or "").strip() == "1"
    if db_url and not force_sqlite:
        return "postgres"
    return "sqlite"


def _normalize_pg_url(raw_url: str) -> str:
    url = raw_url.strip()
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://") :]
    if "sslmode=" not in url:
        sep = "&" if "?" in url else "?"
        url = f"{url}{sep}sslmode=require"
    return url


def _get_pg_pool() -> Any:
    global _pg_pool, _pg_pool_url
    from psycopg.rows import dict_row  # pyrefly: ignore[missing-import]
    from psycopg_pool import ConnectionPool  # pyrefly: ignore[missing-import]

    raw_url = (os.getenv("DATABASE_URL") or "").strip()
    pg_url = _normalize_pg_url(raw_url)
    if _pg_pool is not None and _pg_pool_url == pg_url:
        return _pg_pool
    if _pg_pool is not None:
        try:
            _pg_pool.close()
        except Exception:
            pass
    _pg_pool = ConnectionPool(
        conninfo=pg_url,
        min_size=1,
        max_size=5,
        max_idle=45,
        max_lifetime=300,
        reconnect_timeout=15,
        kwargs={
            "row_factory": dict_row,
            "prepare_threshold": None,
            "connect_timeout": 10,
        },
    )
    _pg_pool_url = pg_url
    return _pg_pool


def close_db() -> None:
    global _pg_pool, _pg_pool_url
    if _pg_pool is not None:
        try:
            _pg_pool.close()
        except Exception:
            pass
        _pg_pool = None
        _pg_pool_url = None


def _adapt_sql(sql: str, backend: str) -> str:
    if backend == "postgres":
        return sql.replace("?", "%s")
    return sql


def _normalize_row(row: dict | sqlite3.Row | None) -> dict | None:
    if row is None:
        return None
    d = dict(row)
    for k, v in d.items():
        if isinstance(v, (datetime, date)):
            d[k] = v.isoformat()
    return d


@contextmanager
def _tx():
    backend = get_db_backend()
    if backend == "postgres":
        pool = _get_pg_pool()
        with pool.connection() as conn:
            with conn.transaction():
                yield conn, backend
    else:
        conn = sqlite3.connect(DB_PATH, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        try:
            with conn:
                yield conn, backend
        finally:
            conn.close()


def _run_with_pg_retry(fn):
    if get_db_backend() != "postgres":
        return fn()
    import psycopg  # pyrefly: ignore[missing-import]

    for attempt in range(2):
        try:
            return fn()
        except (psycopg.OperationalError, psycopg.InterfaceError):
            if attempt == 1:
                raise
            close_db()


def _execute(sql: str, params: tuple | list = ()) -> int:
    def _op():
        with _tx() as (conn, backend):
            cur = conn.execute(_adapt_sql(sql, backend), params)
            return cur.rowcount if cur.rowcount is not None else 0

    return _run_with_pg_retry(_op)


def _fetchone(sql: str, params: tuple | list = ()) -> dict | None:
    def _op():
        with _tx() as (conn, backend):
            row = conn.execute(_adapt_sql(sql, backend), params).fetchone()
            return _normalize_row(row)

    return _run_with_pg_retry(_op)


def _fetchall(sql: str, params: tuple | list = ()) -> list[dict]:
    def _op():
        with _tx() as (conn, backend):
            rows = conn.execute(_adapt_sql(sql, backend), params).fetchall()
            return [_normalize_row(r) for r in rows if r is not None]

    return _run_with_pg_retry(_op)


def ping_db() -> str:
    backend = get_db_backend()
    _fetchone("SELECT 1 AS ok")
    return backend


def _sanitize_user(row: dict) -> dict:
    d = dict(row)
    d.pop("pin_hash", None)
    d["xp"] = int(d.get("xp") or 0)
    d["skill_level"] = max(1, min(MAX_SKILL_LEVEL, int(d.get("skill_level") or 1)))
    d["streak_days"] = int(d.get("streak_days") or 1)
    d["total_cost_paise"] = float(d.get("total_cost_paise") or 0.0)
    d["language_pref"] = d.get("language_pref") or "hinglish"
    d["goal"] = d.get("goal") or "interview_intro"
    d["voice_gender"] = d.get("voice_gender") or "female"
    d["email"] = d.get("email") or ""
    d["name"] = d.get("name") or d.get("user_id") or "Learner"
    return d


def get_level_progress(xp: int) -> dict:
    xp = max(0, int(xp or 0))
    rank = (xp // 100) + 1
    xp_in_level = xp % 100
    return {
        "rank": rank,
        "xp": xp,
        "xp_in_level": xp_in_level,
        "xp_for_level": 100,
        "xp_to_next": 100 - xp_in_level,
        "progress_pct": xp_in_level,
    }


def init_db() -> None:
    backend = get_db_backend()
    if backend == "postgres":
        with _tx() as (conn, _):
            conn.execute("""
                CREATE TABLE IF NOT EXISTS users (
                    user_id TEXT PRIMARY KEY,
                    name TEXT DEFAULT 'Learner',
                    email TEXT DEFAULT '',
                    language_pref TEXT DEFAULT 'hinglish',
                    goal TEXT DEFAULT 'interview_intro',
                    voice_gender TEXT DEFAULT 'female',
                    skill_level INTEGER DEFAULT 1,
                    xp INTEGER DEFAULT 0,
                    streak_days INTEGER DEFAULT 1,
                    last_active TEXT,
                    total_cost_paise DOUBLE PRECISION DEFAULT 0.0
                );
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS chat_sessions (
                    id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
                    title TEXT NOT NULL,
                    topic TEXT DEFAULT 'general',
                    language_pref TEXT DEFAULT 'hinglish',
                    created_at TIMESTAMPTZ DEFAULT NOW(),
                    updated_at TIMESTAMPTZ DEFAULT NOW()
                );
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS mistakes (
                    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
                    user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
                    concept TEXT NOT NULL,
                    example_error TEXT,
                    resolved INTEGER DEFAULT 0,
                    created_at TIMESTAMPTZ DEFAULT NOW()
                );
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS messages (
                    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
                    user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
                    session_id TEXT REFERENCES chat_sessions(id) ON DELETE CASCADE,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    tool_used TEXT,
                    latency_ms INTEGER,
                    cost_paise DOUBLE PRECISION DEFAULT 0.0,
                    created_at TIMESTAMPTZ DEFAULT NOW()
                );
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS quiz_attempts (
                    id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
                    session_id TEXT,
                    topic TEXT NOT NULL,
                    level INTEGER NOT NULL,
                    questions_json TEXT NOT NULL,
                    user_answers_json TEXT,
                    score INTEGER,
                    total_questions INTEGER NOT NULL DEFAULT 3,
                    passed INTEGER DEFAULT 0,
                    status TEXT NOT NULL DEFAULT 'active',
                    promotion_consumed INTEGER NOT NULL DEFAULT 0,
                    created_at TIMESTAMPTZ DEFAULT NOW(),
                    graded_at TIMESTAMPTZ
                );
            """)

            pg_migrations = [
                "ALTER TABLE users ADD COLUMN IF NOT EXISTS email TEXT DEFAULT ''",
                "ALTER TABLE users ADD COLUMN IF NOT EXISTS language_pref TEXT DEFAULT 'hinglish'",
                "ALTER TABLE users ADD COLUMN IF NOT EXISTS goal TEXT DEFAULT 'interview_intro'",
                "ALTER TABLE users ADD COLUMN IF NOT EXISTS voice_gender TEXT DEFAULT 'female'",
                "ALTER TABLE users ADD COLUMN IF NOT EXISTS skill_level INTEGER DEFAULT 1",
                "ALTER TABLE users ADD COLUMN IF NOT EXISTS xp INTEGER DEFAULT 0",
                "ALTER TABLE users ADD COLUMN IF NOT EXISTS streak_days INTEGER DEFAULT 1",
                "ALTER TABLE users ADD COLUMN IF NOT EXISTS last_active TEXT",
                "ALTER TABLE users ADD COLUMN IF NOT EXISTS total_cost_paise DOUBLE PRECISION DEFAULT 0.0",
                "ALTER TABLE messages ADD COLUMN IF NOT EXISTS session_id TEXT REFERENCES chat_sessions(id) ON DELETE CASCADE",
            ]
            for stmt in pg_migrations:
                conn.execute(stmt)

            conn.execute("CREATE INDEX IF NOT EXISTS idx_messages_user_session ON messages(user_id, session_id, id);")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_sessions_user_updated ON chat_sessions(user_id, updated_at DESC);")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_mistakes_user_resolved ON mistakes(user_id, resolved, id DESC);")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_quiz_attempts_user_status ON quiz_attempts(user_id, status, created_at DESC);")

            # Lock down PostgREST access via RLS (backend connects as Postgres role)
            for tbl in ("users", "chat_sessions", "mistakes", "messages", "quiz_attempts"):
                try:
                    conn.execute(f"ALTER TABLE {tbl} ENABLE ROW LEVEL SECURITY;")
                except Exception:
                    pass
        return

    with _tx() as (conn, _):
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS users (
                user_id TEXT PRIMARY KEY,
                name TEXT DEFAULT 'Learner',
                email TEXT DEFAULT '',
                language_pref TEXT DEFAULT 'hinglish',
                goal TEXT DEFAULT 'interview_intro',
                voice_gender TEXT DEFAULT 'female',
                skill_level INTEGER DEFAULT 1,
                xp INTEGER DEFAULT 0,
                streak_days INTEGER DEFAULT 1,
                last_active TEXT,
                total_cost_paise REAL DEFAULT 0.0
            );

            CREATE TABLE IF NOT EXISTS chat_sessions (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                title TEXT NOT NULL,
                topic TEXT DEFAULT 'general',
                language_pref TEXT DEFAULT 'hinglish',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS mistakes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id TEXT NOT NULL,
                concept TEXT NOT NULL,
                example_error TEXT,
                resolved INTEGER DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id TEXT NOT NULL,
                session_id TEXT,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                tool_used TEXT,
                latency_ms INTEGER,
                cost_paise REAL DEFAULT 0.0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS quiz_attempts (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                session_id TEXT,
                topic TEXT NOT NULL,
                level INTEGER NOT NULL,
                questions_json TEXT NOT NULL,
                user_answers_json TEXT,
                score INTEGER,
                total_questions INTEGER NOT NULL DEFAULT 3,
                passed INTEGER DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'active',
                promotion_consumed INTEGER NOT NULL DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                graded_at TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE
            );
        """)

        existing_cols = {
            row["name"] for row in conn.execute("PRAGMA table_info(users)").fetchall()
        }
        migrations = [
            ("email", "TEXT DEFAULT ''"),
            ("language_pref", "TEXT DEFAULT 'hinglish'"),
            ("goal", "TEXT DEFAULT 'interview_intro'"),
            ("voice_gender", "TEXT DEFAULT 'female'"),
            ("skill_level", "INTEGER DEFAULT 1"),
            ("xp", "INTEGER DEFAULT 0"),
            ("streak_days", "INTEGER DEFAULT 1"),
            ("last_active", "TEXT"),
            ("total_cost_paise", "REAL DEFAULT 0.0"),
        ]
        for col_name, col_def in migrations:
            if col_name not in existing_cols:
                conn.execute(f"ALTER TABLE users ADD COLUMN {col_name} {col_def}")

        msg_cols = {
            row["name"] for row in conn.execute("PRAGMA table_info(messages)").fetchall()
        }
        if "session_id" not in msg_cols:
            conn.execute("ALTER TABLE messages ADD COLUMN session_id TEXT")

        conn.execute("CREATE INDEX IF NOT EXISTS idx_messages_user_session ON messages(user_id, session_id, id)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_sessions_user_updated ON chat_sessions(user_id, updated_at DESC)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_mistakes_user_resolved ON mistakes(user_id, resolved, id DESC)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_quiz_attempts_user_status ON quiz_attempts(user_id, status, created_at DESC)")


def _get_or_create_user_conn(conn: Any, backend: str, user_id: str) -> dict:
    today = date.today().isoformat()
    row = conn.execute(_adapt_sql("SELECT * FROM users WHERE user_id = ?", backend), (user_id,)).fetchone()
    if not row:
        if backend == "postgres":
            conn.execute(
                "INSERT INTO users (user_id, name, last_active) VALUES (%s, %s, %s) ON CONFLICT (user_id) DO NOTHING",
                (user_id, user_id, today),
            )
        else:
            conn.execute(
                "INSERT OR IGNORE INTO users (user_id, name, last_active) VALUES (?, ?, ?)",
                (user_id, user_id, today),
            )
        row = conn.execute(_adapt_sql("SELECT * FROM users WHERE user_id = ?", backend), (user_id,)).fetchone()
    return _sanitize_user(_normalize_row(row))


def get_or_create_user(user_id: str) -> dict:
    def _op():
        with _tx() as (conn, backend):
            return _get_or_create_user_conn(conn, backend, user_id)

    return _run_with_pg_retry(_op)


def sync_supabase_user(user_id: str, email: str = "", name: str = "", force: bool = False) -> dict | None:
    """Ensures a Supabase user exists in the database and updates their daily streak (cached per day)."""
    today = date.today()
    today_iso = today.isoformat()
    clean_email = (email or "").strip()
    clean_name = (name or "").strip()

    if not force:
        cached = _sync_cache.get(user_id)
        if cached == (today_iso, clean_name, clean_email):
            _sync_cache.move_to_end(user_id)
            return None

    display_name = clean_name or (clean_email.split("@")[0] if "@" in clean_email else "Learner")

    def _op():
        with _tx() as (conn, backend):
            row = _normalize_row(
                conn.execute(_adapt_sql("SELECT * FROM users WHERE user_id = ?", backend), (user_id,)).fetchone()
            )
            if not row:
                conn.execute(
                    _adapt_sql(
                        """
                        INSERT INTO users (user_id, name, email, language_pref, goal, voice_gender, skill_level, xp, streak_days, last_active)
                        VALUES (?, ?, ?, 'hinglish', 'interview_intro', 'female', 1, 0, 1, ?)
                        """,
                        backend,
                    ),
                    (user_id, display_name, clean_email, today_iso),
                )
                created = _normalize_row(
                    conn.execute(_adapt_sql("SELECT * FROM users WHERE user_id = ?", backend), (user_id,)).fetchone()
                )
                profile = _sanitize_user(created)
                profile["level_progress"] = get_level_progress(profile["xp"])
                return profile

            last_active_str = row.get("last_active")
            streak = int(row.get("streak_days") or 1)
            if last_active_str:
                try:
                    last_active_date = date.fromisoformat(str(last_active_str))
                    if last_active_date == today:
                        pass
                    elif last_active_date == today - timedelta(days=1):
                        streak += 1
                    else:
                        streak = 1
                except ValueError:
                    streak = 1
            else:
                streak = 1

            new_name = clean_name or row.get("name") or display_name
            new_email = clean_email or row.get("email") or ""
            conn.execute(
                _adapt_sql(
                    "UPDATE users SET name = ?, email = ?, streak_days = ?, last_active = ? WHERE user_id = ?",
                    backend,
                ),
                (new_name, new_email, streak, today_iso, user_id),
            )
            updated = _normalize_row(
                conn.execute(_adapt_sql("SELECT * FROM users WHERE user_id = ?", backend), (user_id,)).fetchone()
            )
            profile = _sanitize_user(updated)
            profile["level_progress"] = get_level_progress(profile["xp"])
            return profile

    profile = _run_with_pg_retry(_op)
    _sync_cache[user_id] = (today_iso, clean_name, clean_email)
    _sync_cache.move_to_end(user_id)
    if len(_sync_cache) > _SYNC_CACHE_MAX:
        _sync_cache.popitem(last=False)
    return profile


def update_preferences(
    user_id: str,
    language_pref: str | None = None,
    goal: str | None = None,
    voice_gender: str | None = None,
) -> dict:
    get_or_create_user(user_id)
    updates = []
    params: list = []

    if language_pref is not None:
        lang = language_pref.strip().lower()
        if lang not in VALID_LANGUAGES:
            raise ValueError(f"Unsupported language '{language_pref}'.")
        updates.append("language_pref = ?")
        params.append(lang)

    if goal is not None:
        g = goal.strip().lower()
        if g not in VALID_GOALS:
            raise ValueError(f"Unsupported goal '{goal}'.")
        updates.append("goal = ?")
        params.append(g)

    if voice_gender is not None:
        vg = voice_gender.strip().lower()
        if vg not in VALID_VOICE_GENDERS:
            raise ValueError(f"Unsupported voice gender '{voice_gender}'.")
        updates.append("voice_gender = ?")
        params.append(vg)

    if updates:
        params.append(user_id)
        _execute(
            f"UPDATE users SET {', '.join(updates)} WHERE user_id = ?",
            params,
        )
    row = _fetchone("SELECT * FROM users WHERE user_id = ?", (user_id,))
    profile = _sanitize_user(row)
    profile["level_progress"] = get_level_progress(profile["xp"])
    return profile


def add_xp(user_id: str, points: int) -> dict:
    get_or_create_user(user_id)
    pts = int(points)
    with _tx() as (conn, backend):
        if backend == "postgres":
            conn.execute(
                "UPDATE users SET xp = GREATEST(0, COALESCE(xp, 0) + %s) WHERE user_id = %s",
                (pts, user_id),
            )
        else:
            conn.execute(
                "UPDATE users SET xp = MAX(0, COALESCE(xp, 0) + ?) WHERE user_id = ?",
                (pts, user_id),
            )
        row = conn.execute(_adapt_sql("SELECT xp FROM users WHERE user_id = ?", backend), (user_id,)).fetchone()
        new_xp = int(row["xp"] or 0)
    return {"xp": new_xp, "xp_added": pts, "level_progress": get_level_progress(new_xp)}


def insert_mistake(user_id: str, concept: str, example_error: str) -> dict:
    get_or_create_user(user_id)
    _execute(
        "INSERT INTO mistakes (user_id, concept, example_error) VALUES (?, ?, ?)",
        (user_id, concept.strip(), example_error.strip()),
    )
    return {"status": "logged", "concept": concept, "example_error": example_error}


def set_user_skill_level(user_id: str, new_level: int) -> None:
    clamped = max(1, min(MAX_SKILL_LEVEL, int(new_level)))
    _execute(
        "UPDATE users SET skill_level = ? WHERE user_id = ?",
        (clamped, user_id),
    )


def add_user_cost_paise(user_id: str, cost_paise: float) -> None:
    if not cost_paise or cost_paise <= 0:
        return
    _execute(
        "UPDATE users SET total_cost_paise = COALESCE(total_cost_paise, 0.0) + ? WHERE user_id = ?",
        (float(cost_paise), user_id),
    )


def create_quiz_attempt(
    user_id: str,
    topic: str,
    level: int,
    questions_json: str,
    session_id: str | None = None,
) -> dict:
    quiz_id = uuid.uuid4().hex

    def _op():
        with _tx() as (conn, backend):
            _get_or_create_user_conn(conn, backend, user_id)
            if session_id:
                conn.execute(
                    _adapt_sql(
                        "UPDATE quiz_attempts SET status = 'superseded' "
                        "WHERE user_id = ? AND session_id = ? AND status = 'active'",
                        backend,
                    ),
                    (user_id, session_id),
                )
            else:
                conn.execute(
                    _adapt_sql(
                        "UPDATE quiz_attempts SET status = 'superseded' "
                        "WHERE user_id = ? AND status = 'active'",
                        backend,
                    ),
                    (user_id,),
                )
            conn.execute(
                _adapt_sql(
                    """
                    INSERT INTO quiz_attempts (id, user_id, session_id, topic, level, questions_json, total_questions, status)
                    VALUES (?, ?, ?, ?, ?, ?, 3, 'active')
                    """,
                    backend,
                ),
                (quiz_id, user_id, session_id, topic, int(level), questions_json),
            )
            row = conn.execute(
                _adapt_sql("SELECT * FROM quiz_attempts WHERE id = ?", backend),
                (quiz_id,),
            ).fetchone()
            return _normalize_row(row)

    return _run_with_pg_retry(_op)


def get_active_quiz_attempt(user_id: str, session_id: str | None = None) -> dict | None:
    if session_id:
        row = _fetchone(
            "SELECT * FROM quiz_attempts WHERE user_id = ? AND session_id = ? AND status = 'active' "
            "ORDER BY created_at DESC LIMIT 1",
            (user_id, session_id),
        )
        if row:
            return row
    return _fetchone(
        "SELECT * FROM quiz_attempts WHERE user_id = ? AND status = 'active' ORDER BY created_at DESC LIMIT 1",
        (user_id,),
    )


def grade_quiz_attempt(
    quiz_id: str,
    user_id: str,
    user_answers_json: str,
    score: int,
    passed: bool,
    xp_awarded: int,
    should_promote: bool,
) -> dict:
    def _op():
        with _tx() as (conn, backend):
            conn.execute(
                _adapt_sql(
                    """
                    UPDATE quiz_attempts
                    SET user_answers_json = ?,
                        score = ?,
                        passed = ?,
                        status = 'graded',
                        promotion_consumed = ?,
                        graded_at = CURRENT_TIMESTAMP
                    WHERE id = ? AND user_id = ?
                    """,
                    backend,
                ),
                (user_answers_json, int(score), 1 if passed else 0, 1 if should_promote else 0, quiz_id, user_id),
            )
            if should_promote:
                if backend == "postgres":
                    conn.execute(
                        "UPDATE users SET xp = GREATEST(0, COALESCE(xp, 0) + %s), "
                        "skill_level = LEAST(%s, COALESCE(skill_level, 1) + 1) WHERE user_id = %s",
                        (int(xp_awarded), MAX_SKILL_LEVEL, user_id),
                    )
                else:
                    conn.execute(
                        "UPDATE users SET xp = MAX(0, COALESCE(xp, 0) + ?), "
                        "skill_level = MIN(?, COALESCE(skill_level, 1) + 1) WHERE user_id = ?",
                        (int(xp_awarded), MAX_SKILL_LEVEL, user_id),
                    )
            else:
                if backend == "postgres":
                    conn.execute(
                        "UPDATE users SET xp = GREATEST(0, COALESCE(xp, 0) + %s) WHERE user_id = %s",
                        (int(xp_awarded), user_id),
                    )
                else:
                    conn.execute(
                        "UPDATE users SET xp = MAX(0, COALESCE(xp, 0) + ?) WHERE user_id = ?",
                        (int(xp_awarded), user_id),
                    )

            row = _normalize_row(
                conn.execute(
                    _adapt_sql("SELECT xp, skill_level FROM users WHERE user_id = ?", backend),
                    (user_id,),
                ).fetchone()
            )
            return {
                "new_xp": int((row or {}).get("xp") or 0),
                "new_level": max(1, min(MAX_SKILL_LEVEL, int((row or {}).get("skill_level") or 1))),
                "leveled_up": should_promote,
            }

    return _run_with_pg_retry(_op)


def get_unconsumed_passed_quiz(user_id: str, min_level: int) -> dict | None:
    return _fetchone(
        "SELECT * FROM quiz_attempts "
        "WHERE user_id = ? AND status = 'graded' AND passed = 1 AND promotion_consumed = 0 AND level >= ? "
        "ORDER BY graded_at DESC, created_at DESC LIMIT 1",
        (user_id, int(min_level)),
    )


def consume_quiz_promotion(quiz_id: str, user_id: str, new_level: int) -> int:
    clamped = max(1, min(MAX_SKILL_LEVEL, int(new_level)))

    def _op():
        with _tx() as (conn, backend):
            conn.execute(
                _adapt_sql("UPDATE quiz_attempts SET promotion_consumed = 1 WHERE id = ? AND user_id = ?", backend),
                (quiz_id, user_id),
            )
            conn.execute(
                _adapt_sql("UPDATE users SET skill_level = ? WHERE user_id = ?", backend),
                (clamped, user_id),
            )
            return clamped

    return _run_with_pg_retry(_op)


def record_chat_turn(
    user_id: str,
    session_id: str | None,
    user_message: str,
    reply_text: str,
    tools_called: list[str],
    latency_ms: int,
    cost_paise: float,
    xp_earned: int = 0,
    new_session_title: str | None = None,
) -> dict:
    """Persists user+assistant messages, updates cost & XP, and touches session in ONE connection."""
    tool_str = ",".join(tools_called) or None

    def _op():
        with _tx() as (conn, backend):
            conn.execute(
                _adapt_sql("INSERT INTO messages (user_id, session_id, role, content) VALUES (?, ?, 'user', ?)", backend),
                (user_id, session_id, user_message),
            )
            conn.execute(
                _adapt_sql(
                    "INSERT INTO messages (user_id, session_id, role, content, tool_used, latency_ms, cost_paise) "
                    "VALUES (?, ?, 'assistant', ?, ?, ?, ?)",
                    backend,
                ),
                (user_id, session_id, reply_text, tool_str, latency_ms, float(cost_paise)),
            )
            if backend == "postgres":
                conn.execute(
                    "UPDATE users SET total_cost_paise = COALESCE(total_cost_paise, 0.0) + %s, "
                    "xp = GREATEST(0, COALESCE(xp, 0) + %s) WHERE user_id = %s",
                    (float(cost_paise), int(xp_earned), user_id),
                )
            else:
                conn.execute(
                    "UPDATE users SET total_cost_paise = COALESCE(total_cost_paise, 0.0) + ?, "
                    "xp = MAX(0, COALESCE(xp, 0) + ?) WHERE user_id = ?",
                    (float(cost_paise), int(xp_earned), user_id),
                )

            if session_id:
                if new_session_title:
                    conn.execute(
                        _adapt_sql(
                            "UPDATE chat_sessions SET title = ?, updated_at = CURRENT_TIMESTAMP WHERE user_id = ? AND id = ?",
                            backend,
                        ),
                        (new_session_title.strip()[:60], user_id, session_id),
                    )
                else:
                    conn.execute(
                        _adapt_sql(
                            "UPDATE chat_sessions SET updated_at = CURRENT_TIMESTAMP WHERE user_id = ? AND id = ?",
                            backend,
                        ),
                        (user_id, session_id),
                    )

            user_row = _normalize_row(
                conn.execute(
                    _adapt_sql(
                        "SELECT xp, skill_level, streak_days, total_cost_paise FROM users WHERE user_id = ?",
                        backend,
                    ),
                    (user_id,),
                ).fetchone()
            )
            return {
                "xp": int((user_row or {}).get("xp") or 0),
                "skill_level": int((user_row or {}).get("skill_level") or 1),
                "streak_days": int((user_row or {}).get("streak_days") or 1),
                "total_cost_paise": float((user_row or {}).get("total_cost_paise") or 0.0),
            }

    return _run_with_pg_retry(_op)


def resolve_mistake(user_id: str, mistake_id: int) -> dict:
    get_or_create_user(user_id)
    row = _fetchone(
        "SELECT id, resolved FROM mistakes WHERE id = ? AND user_id = ?",
        (mistake_id, user_id),
    )
    if not row:
        raise LookupError("Mistake not found.")

    if int(row.get("resolved") or 0) == 1:
        user_row = _fetchone("SELECT xp FROM users WHERE user_id = ?", (user_id,))
        current_xp = int((user_row or {}).get("xp") or 0)
        return {
            "status": "already_resolved",
            "mistake_id": mistake_id,
            "xp_awarded": 0,
            "already_resolved": True,
            "xp": current_xp,
            "level_progress": get_level_progress(current_xp),
        }

    _execute(
        "UPDATE mistakes SET resolved = 1 WHERE id = ? AND user_id = ?",
        (mistake_id, user_id),
    )
    xp_info = add_xp(user_id, 20)
    return {
        "status": "resolved",
        "mistake_id": mistake_id,
        "xp_awarded": 20,
        "already_resolved": False,
        "xp": xp_info["xp"],
        "level_progress": xp_info["level_progress"],
    }


def clear_chat_history(user_id: str) -> dict:
    get_or_create_user(user_id)
    deleted = _execute("DELETE FROM messages WHERE user_id = ?", (user_id,))
    return {"status": "cleared", "deleted_messages": deleted}


def _migrate_legacy_messages_conn(conn: Any, backend: str, user_id: str, language_pref: str) -> None:
    orphan = conn.execute(
        _adapt_sql("SELECT 1 AS has_orphan FROM messages WHERE user_id = ? AND session_id IS NULL LIMIT 1", backend),
        (user_id,),
    ).fetchone()
    if not orphan:
        return
    legacy_id = uuid.uuid4().hex
    conn.execute(
        _adapt_sql(
            """
            INSERT INTO chat_sessions (id, user_id, title, topic, language_pref)
            VALUES (?, ?, 'Previous Chat', 'general', ?)
            """,
            backend,
        ),
        (legacy_id, user_id, language_pref or "hinglish"),
    )
    conn.execute(
        _adapt_sql("UPDATE messages SET session_id = ? WHERE user_id = ? AND session_id IS NULL", backend),
        (legacy_id, user_id),
    )


def create_session(
    user_id: str,
    topic: str = "general",
    language_pref: str | None = None,
    title: str | None = None,
) -> dict:
    def _op():
        with _tx() as (conn, backend):
            user = _get_or_create_user_conn(conn, backend, user_id)
            topic_key = (topic or "general").strip().lower()
            if topic_key not in TOPIC_DEFAULT_TITLES:
                topic_key = "general"
            lang = (language_pref or user.get("language_pref") or "hinglish").strip().lower()
            if lang not in VALID_LANGUAGES:
                lang = user.get("language_pref") or "hinglish"
            session_title = (title or "").strip() or TOPIC_DEFAULT_TITLES.get(topic_key, "New Chat")
            session_id = uuid.uuid4().hex

            conn.execute(
                _adapt_sql(
                    """
                    INSERT INTO chat_sessions (id, user_id, title, topic, language_pref)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    backend,
                ),
                (session_id, user_id, session_title[:60], topic_key, lang),
            )
            row = _normalize_row(
                conn.execute(_adapt_sql("SELECT * FROM chat_sessions WHERE id = ?", backend), (session_id,)).fetchone()
            )
            row["message_count"] = 0
            row["last_message_preview"] = ""
            return row

    return _run_with_pg_retry(_op)


def _list_sessions_conn(conn: Any, backend: str, user_id: str, language_pref: str, limit: int = 30) -> list[dict]:
    _migrate_legacy_messages_conn(conn, backend, user_id, language_pref)
    rows = conn.execute(
        _adapt_sql(
            """
            SELECT
                s.id,
                s.user_id,
                s.title,
                s.topic,
                s.language_pref,
                s.created_at,
                s.updated_at,
                (SELECT COUNT(*) FROM messages m WHERE m.session_id = s.id AND m.user_id = s.user_id) AS message_count,
                (SELECT m.content FROM messages m WHERE m.session_id = s.id AND m.user_id = s.user_id ORDER BY m.id DESC LIMIT 1) AS last_content
            FROM chat_sessions s
            WHERE s.user_id = ?
            ORDER BY s.updated_at DESC, s.created_at DESC, s.id DESC
            LIMIT ?
            """,
            backend,
        ),
        (user_id, limit),
    ).fetchall()

    sessions = []
    for raw in rows:
        d = _normalize_row(raw)
        raw_preview = (d.pop("last_content", None) or "").replace("\n", " ").strip()
        d["message_count"] = int(d.get("message_count") or 0)
        d["last_message_preview"] = (raw_preview[:70] + "...") if len(raw_preview) > 70 else raw_preview
        sessions.append(d)
    return sessions


def list_sessions(user_id: str, limit: int = 30) -> list[dict]:
    def _op():
        with _tx() as (conn, backend):
            user = _get_or_create_user_conn(conn, backend, user_id)
            return _list_sessions_conn(conn, backend, user_id, user.get("language_pref", "hinglish"), limit)

    return _run_with_pg_retry(_op)


def get_session(user_id: str, session_id: str) -> dict | None:
    if not session_id:
        return None
    return _fetchone(
        "SELECT * FROM chat_sessions WHERE user_id = ? AND id = ?",
        (user_id, session_id),
    )


def get_session_messages(user_id: str, session_id: str, limit: int = 100) -> list[dict]:
    rows = _fetchall(
        """
        SELECT id, role, content, tool_used, latency_ms, cost_paise, created_at
        FROM messages
        WHERE user_id = ? AND session_id = ?
        ORDER BY id ASC
        LIMIT ?
        """,
        (user_id, session_id, limit),
    )
    for r in rows:
        r["cost_paise"] = float(r.get("cost_paise") or 0.0)
    return rows


def update_session_meta(
    user_id: str,
    session_id: str,
    title: str | None = None,
    touch: bool = True,
) -> dict | None:
    updates = []
    params: list = []
    if title is not None:
        updates.append("title = ?")
        params.append(title.strip()[:60])
    if touch:
        updates.append("updated_at = CURRENT_TIMESTAMP")
    if not updates:
        return get_session(user_id, session_id)

    params.extend([user_id, session_id])
    _execute(
        f"UPDATE chat_sessions SET {', '.join(updates)} WHERE user_id = ? AND id = ?",
        params,
    )
    return get_session(user_id, session_id)


def delete_session(user_id: str, session_id: str) -> bool:
    existing = _fetchone(
        "SELECT id FROM chat_sessions WHERE user_id = ? AND id = ?",
        (user_id, session_id),
    )
    if not existing:
        return False
    _execute("DELETE FROM messages WHERE user_id = ? AND session_id = ?", (user_id, session_id))
    _execute("DELETE FROM chat_sessions WHERE user_id = ? AND id = ?", (user_id, session_id))
    return True


def delete_user(user_id: str) -> None:
    """Deletes a user and all cascaded rows (useful for test cleanup)."""
    _execute("DELETE FROM quiz_attempts WHERE user_id = ?", (user_id,))
    _execute("DELETE FROM messages WHERE user_id = ?", (user_id,))
    _execute("DELETE FROM mistakes WHERE user_id = ?", (user_id,))
    _execute("DELETE FROM chat_sessions WHERE user_id = ?", (user_id,))
    _execute("DELETE FROM users WHERE user_id = ?", (user_id,))


def get_agent_context(user_id: str, session_id: str | None = None, recent_turns: int = 6) -> dict:
    """Lightweight 1-connection context for run_turn (profile, top 5 mistakes, recent_history, session_title)."""
    def _op():
        with _tx() as (conn, backend):
            user = _get_or_create_user_conn(conn, backend, user_id)
            mistakes = [
                _normalize_row(r)
                for r in conn.execute(
                    _adapt_sql(
                        "SELECT id, concept, example_error FROM mistakes "
                        "WHERE user_id = ? AND resolved = 0 ORDER BY id DESC LIMIT 5",
                        backend,
                    ),
                    (user_id,),
                ).fetchall()
            ]
            if session_id:
                hist_rows = conn.execute(
                    _adapt_sql(
                        "SELECT role, content FROM messages "
                        "WHERE user_id = ? AND session_id = ? ORDER BY id DESC LIMIT ?",
                        backend,
                    ),
                    (user_id, session_id, recent_turns),
                ).fetchall()
                sess_row = conn.execute(
                    _adapt_sql("SELECT title FROM chat_sessions WHERE user_id = ? AND id = ?", backend),
                    (user_id, session_id),
                ).fetchone()
                sess_title = sess_row["title"] if sess_row else None
            else:
                hist_rows = conn.execute(
                    _adapt_sql(
                        "SELECT role, content FROM messages WHERE user_id = ? ORDER BY id DESC LIMIT ?",
                        backend,
                    ),
                    (user_id, recent_turns),
                ).fetchall()
                sess_title = None

            history = [_normalize_row(r) for r in reversed(hist_rows)]
            return {
                "profile": user,
                "unresolved_mistakes": mistakes,
                "recent_history": history,
                "session_title": sess_title,
            }

    return _run_with_pg_retry(_op)


def get_memory_snapshot(user_id: str, recent_turns: int = 10, session_id: str | None = None) -> dict:
    """Returns compressed user state + recent turns in a single connection."""
    def _op():
        with _tx() as (conn, backend):
            user = _get_or_create_user_conn(conn, backend, user_id)
            user["level_progress"] = get_level_progress(user["xp"])

            unresolved = [
                _normalize_row(r)
                for r in conn.execute(
                    _adapt_sql(
                        "SELECT id, concept, example_error, created_at FROM mistakes "
                        "WHERE user_id = ? AND resolved = 0 ORDER BY id DESC LIMIT 20",
                        backend,
                    ),
                    (user_id,),
                ).fetchall()
            ]
            resolved = [
                _normalize_row(r)
                for r in conn.execute(
                    _adapt_sql(
                        "SELECT id, concept, example_error, created_at FROM mistakes "
                        "WHERE user_id = ? AND resolved = 1 ORDER BY id DESC LIMIT 20",
                        backend,
                    ),
                    (user_id,),
                ).fetchall()
            ]
            stats_row = _normalize_row(
                conn.execute(
                    _adapt_sql(
                        """
                        SELECT
                            (SELECT COUNT(*) FROM messages WHERE user_id = ? AND role = 'user') AS total_turns,
                            (SELECT COUNT(*) FROM mistakes WHERE user_id = ?) AS total_mistakes_logged,
                            (SELECT COUNT(*) FROM mistakes WHERE user_id = ? AND resolved = 1) AS mistakes_resolved,
                            (SELECT COUNT(*) FROM messages WHERE user_id = ? AND tool_used IS NOT NULL AND tool_used != '') AS tools_used_count
                        """,
                        backend,
                    ),
                    (user_id, user_id, user_id, user_id),
                ).fetchone()
            )
            if session_id:
                hist_rows = conn.execute(
                    _adapt_sql(
                        "SELECT role, content, tool_used, latency_ms, cost_paise, created_at "
                        "FROM messages WHERE user_id = ? AND session_id = ? ORDER BY id DESC LIMIT ?",
                        backend,
                    ),
                    (user_id, session_id, recent_turns),
                ).fetchall()
            else:
                hist_rows = conn.execute(
                    _adapt_sql(
                        "SELECT role, content, tool_used, latency_ms, cost_paise, created_at "
                        "FROM messages WHERE user_id = ? ORDER BY id DESC LIMIT ?",
                        backend,
                    ),
                    (user_id, recent_turns),
                ).fetchall()

            history = []
            for r in reversed(hist_rows):
                h = _normalize_row(r)
                h["cost_paise"] = float(h.get("cost_paise") or 0.0)
                history.append(h)

            stats = (
                {k: int(v or 0) for k, v in stats_row.items()}
                if stats_row
                else {
                    "total_turns": 0,
                    "total_mistakes_logged": 0,
                    "mistakes_resolved": 0,
                    "tools_used_count": 0,
                }
            )
            sessions = _list_sessions_conn(conn, backend, user_id, user.get("language_pref", "hinglish"), limit=10)
            return {
                "profile": user,
                "unresolved_mistakes": unresolved,
                "resolved_mistakes": resolved,
                "stats": stats,
                "recent_history": history,
                "sessions": sessions,
            }

    return _run_with_pg_retry(_op)


if __name__ == "__main__":
    init_db()
    print(f"Initialized ({get_db_backend()}):", get_memory_snapshot("demo_user"))
