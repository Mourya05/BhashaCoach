import os
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

load_dotenv()

DB_PATH = Path("bhashacoach.db")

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
        max_idle=60,
        reconnect_timeout=15,
        kwargs={
            "row_factory": dict_row,
            "prepare_threshold": None,
            "connect_timeout": 10,
        },
        check=ConnectionPool.check_connection,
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
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        try:
            with conn:
                yield conn, backend
        finally:
            conn.close()


def _execute(sql: str, params: tuple | list = ()) -> int:
    with _tx() as (conn, backend):
        cur = conn.execute(_adapt_sql(sql, backend), params)
        return cur.rowcount if cur.rowcount is not None else 0


def _fetchone(sql: str, params: tuple | list = ()) -> dict | None:
    with _tx() as (conn, backend):
        row = conn.execute(_adapt_sql(sql, backend), params).fetchone()
        return _normalize_row(row)


def _fetchall(sql: str, params: tuple | list = ()) -> list[dict]:
    with _tx() as (conn, backend):
        rows = conn.execute(_adapt_sql(sql, backend), params).fetchall()
        return [_normalize_row(r) for r in rows if r is not None]


def ping_db() -> str:
    backend = get_db_backend()
    _fetchone("SELECT 1 AS ok")
    return backend


def _sanitize_user(row: dict) -> dict:
    d = dict(row)
    d.pop("pin_hash", None)
    d["xp"] = int(d.get("xp") or 0)
    d["skill_level"] = int(d.get("skill_level") or 1)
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

            # Lock down PostgREST access via RLS (backend connects as Postgres role)
            for tbl in ("users", "chat_sessions", "mistakes", "messages"):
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


def get_or_create_user(user_id: str) -> dict:
    today = date.today().isoformat()
    row = _fetchone("SELECT * FROM users WHERE user_id = ?", (user_id,))
    if not row:
        _execute(
            "INSERT INTO users (user_id, name, last_active) VALUES (?, ?, ?)",
            (user_id, user_id, today),
        )
        row = _fetchone("SELECT * FROM users WHERE user_id = ?", (user_id,))
    return _sanitize_user(row)


def sync_supabase_user(user_id: str, email: str = "", name: str = "") -> dict:
    """Ensures a Supabase user exists in the database and updates their daily streak."""
    today = date.today()
    today_iso = today.isoformat()
    display_name = (name or "").strip() or (email.split("@")[0] if "@" in email else "Learner")

    row = _fetchone("SELECT * FROM users WHERE user_id = ?", (user_id,))
    if not row:
        _execute(
            """
            INSERT INTO users (user_id, name, email, language_pref, goal, voice_gender, skill_level, xp, streak_days, last_active)
            VALUES (?, ?, ?, 'hinglish', 'interview_intro', 'female', 1, 0, 1, ?)
            """,
            (user_id, display_name, email, today_iso),
        )
        created = _fetchone("SELECT * FROM users WHERE user_id = ?", (user_id,))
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

    new_name = (name or "").strip() or row.get("name") or display_name
    new_email = (email or "").strip() or row.get("email") or ""
    _execute(
        "UPDATE users SET name = ?, email = ?, streak_days = ?, last_active = ? WHERE user_id = ?",
        (new_name, new_email, streak, today_iso, user_id),
    )
    updated = _fetchone("SELECT * FROM users WHERE user_id = ?", (user_id,))
    profile = _sanitize_user(updated)
    profile["level_progress"] = get_level_progress(profile["xp"])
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
    _execute(
        "UPDATE users SET skill_level = ? WHERE user_id = ?",
        (int(new_level), user_id),
    )


def record_chat_turn(
    user_id: str,
    session_id: str | None,
    user_message: str,
    reply_text: str,
    tools_called: list[str],
    latency_ms: int,
    cost_paise: float,
) -> None:
    tool_str = ",".join(tools_called) or None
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
        conn.execute(
            _adapt_sql(
                "UPDATE users SET total_cost_paise = COALESCE(total_cost_paise, 0.0) + ? WHERE user_id = ?",
                backend,
            ),
            (float(cost_paise), user_id),
        )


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


def _migrate_legacy_messages(user_id: str, language_pref: str) -> None:
    orphan = _fetchone(
        "SELECT 1 AS has_orphan FROM messages WHERE user_id = ? AND session_id IS NULL LIMIT 1",
        (user_id,),
    )
    if not orphan:
        return
    legacy_id = uuid.uuid4().hex
    _execute(
        """
        INSERT INTO chat_sessions (id, user_id, title, topic, language_pref)
        VALUES (?, ?, 'Previous Chat', 'general', ?)
        """,
        (legacy_id, user_id, language_pref or "hinglish"),
    )
    _execute(
        "UPDATE messages SET session_id = ? WHERE user_id = ? AND session_id IS NULL",
        (legacy_id, user_id),
    )


def create_session(
    user_id: str,
    topic: str = "general",
    language_pref: str | None = None,
    title: str | None = None,
) -> dict:
    user = get_or_create_user(user_id)
    topic_key = (topic or "general").strip().lower()
    if topic_key not in TOPIC_DEFAULT_TITLES:
        topic_key = "general"
    lang = (language_pref or user.get("language_pref") or "hinglish").strip().lower()
    if lang not in VALID_LANGUAGES:
        lang = user.get("language_pref") or "hinglish"
    session_title = (title or "").strip() or TOPIC_DEFAULT_TITLES.get(topic_key, "New Chat")
    session_id = uuid.uuid4().hex

    _execute(
        """
        INSERT INTO chat_sessions (id, user_id, title, topic, language_pref)
        VALUES (?, ?, ?, ?, ?)
        """,
        (session_id, user_id, session_title[:60], topic_key, lang),
    )
    row = _fetchone("SELECT * FROM chat_sessions WHERE id = ?", (session_id,))
    row["message_count"] = 0
    row["last_message_preview"] = ""
    return row


def list_sessions(user_id: str, limit: int = 30) -> list[dict]:
    user = get_or_create_user(user_id)
    _migrate_legacy_messages(user_id, user.get("language_pref", "hinglish"))
    rows = _fetchall(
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
        (user_id, limit),
    )

    sessions = []
    for d in rows:
        raw_preview = (d.pop("last_content", None) or "").replace("\n", " ").strip()
        d["message_count"] = int(d.get("message_count") or 0)
        d["last_message_preview"] = (raw_preview[:70] + "...") if len(raw_preview) > 70 else raw_preview
        sessions.append(d)
    return sessions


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
    _execute("DELETE FROM messages WHERE user_id = ?", (user_id,))
    _execute("DELETE FROM mistakes WHERE user_id = ?", (user_id,))
    _execute("DELETE FROM chat_sessions WHERE user_id = ?", (user_id,))
    _execute("DELETE FROM users WHERE user_id = ?", (user_id,))


def get_memory_snapshot(user_id: str, recent_turns: int = 10, session_id: str | None = None) -> dict:
    """Returns compressed user state + recent turns to keep prompt tokens low."""
    user = get_or_create_user(user_id)
    user["level_progress"] = get_level_progress(user["xp"])
    unresolved = _fetchall(
        "SELECT id, concept, example_error, created_at FROM mistakes "
        "WHERE user_id = ? AND resolved = 0 ORDER BY id DESC LIMIT 20",
        (user_id,),
    )
    resolved = _fetchall(
        "SELECT id, concept, example_error, created_at FROM mistakes "
        "WHERE user_id = ? AND resolved = 1 ORDER BY id DESC LIMIT 20",
        (user_id,),
    )
    stats_row = _fetchone(
        """
        SELECT
            (SELECT COUNT(*) FROM messages WHERE user_id = ? AND role = 'user') AS total_turns,
            (SELECT COUNT(*) FROM mistakes WHERE user_id = ?) AS total_mistakes_logged,
            (SELECT COUNT(*) FROM mistakes WHERE user_id = ? AND resolved = 1) AS mistakes_resolved,
            (SELECT COUNT(*) FROM messages WHERE user_id = ? AND tool_used IS NOT NULL AND tool_used != '') AS tools_used_count
        """,
        (user_id, user_id, user_id, user_id),
    )
    if session_id:
        history = _fetchall(
            "SELECT role, content, tool_used, latency_ms, cost_paise, created_at "
            "FROM messages WHERE user_id = ? AND session_id = ? ORDER BY id DESC LIMIT ?",
            (user_id, session_id, recent_turns),
        )
    else:
        history = _fetchall(
            "SELECT role, content, tool_used, latency_ms, cost_paise, created_at "
            "FROM messages WHERE user_id = ? ORDER BY id DESC LIMIT ?",
            (user_id, recent_turns),
        )

    for h in history:
        h["cost_paise"] = float(h.get("cost_paise") or 0.0)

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

    return {
        "profile": user,
        "unresolved_mistakes": unresolved,
        "resolved_mistakes": resolved,
        "stats": stats,
        "recent_history": list(reversed(history)),
        "sessions": list_sessions(user_id, limit=10),
    }


if __name__ == "__main__":
    init_db()
    print(f"Initialized ({get_db_backend()}):", get_memory_snapshot("demo_user"))
