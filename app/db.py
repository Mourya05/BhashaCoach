import hashlib
import hmac
import re
import secrets
import sqlite3
from datetime import date, timedelta
from pathlib import Path

DB_PATH = Path("bhashacoach.db")

VALID_LANGUAGES = {"hinglish", "tenglish", "tanglish", "marathi", "english"}
VALID_GOALS = {"tenses", "interview_intro", "excel_basics"}

USERNAME_RE = re.compile(r"^[A-Za-z0-9_-]{2,24}$")
PIN_RE = re.compile(r"^\d{4}$")


def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    return conn


def _hash_pin(pin: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"), salt.encode("utf-8"), 100_000).hex()
    return f"{salt}${digest}"


def _verify_pin(pin: str, stored_hash: str | None) -> bool:
    if not stored_hash or "$" not in stored_hash:
        return False
    salt, expected_digest = stored_hash.split("$", 1)
    actual_digest = hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"), salt.encode("utf-8"), 100_000).hex()
    return hmac.compare_digest(expected_digest, actual_digest)


def _sanitize_user(row: sqlite3.Row | dict) -> dict:
    d = dict(row)
    d.pop("pin_hash", None)
    d["xp"] = int(d.get("xp") or 0)
    d["skill_level"] = int(d.get("skill_level") or 1)
    d["streak_days"] = int(d.get("streak_days") or 1)
    d["total_cost_paise"] = float(d.get("total_cost_paise") or 0.0)
    d["language_pref"] = d.get("language_pref") or "hinglish"
    d["goal"] = d.get("goal") or "interview_intro"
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
    with get_conn() as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS users (
                user_id TEXT PRIMARY KEY,
                name TEXT DEFAULT 'Learner',
                pin_hash TEXT,
                language_pref TEXT DEFAULT 'hinglish',
                goal TEXT DEFAULT 'interview_intro',
                skill_level INTEGER DEFAULT 1,
                xp INTEGER DEFAULT 0,
                streak_days INTEGER DEFAULT 1,
                last_active TEXT,
                total_cost_paise REAL DEFAULT 0.0
            );

            CREATE TABLE IF NOT EXISTS mistakes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id TEXT NOT NULL,
                concept TEXT NOT NULL,
                example_error TEXT,
                resolved INTEGER DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(user_id)
            );

            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id TEXT NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                tool_used TEXT,
                latency_ms INTEGER,
                cost_paise REAL DEFAULT 0.0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(user_id)
            );

            CREATE TABLE IF NOT EXISTS sessions (
                token TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(user_id)
            );
        """)

        # Idempotent migrations for existing databases
        existing_cols = {
            row["name"] for row in conn.execute("PRAGMA table_info(users)").fetchall()
        }
        migrations = [
            ("pin_hash", "TEXT"),
            ("language_pref", "TEXT DEFAULT 'hinglish'"),
            ("goal", "TEXT DEFAULT 'interview_intro'"),
            ("skill_level", "INTEGER DEFAULT 1"),
            ("xp", "INTEGER DEFAULT 0"),
            ("streak_days", "INTEGER DEFAULT 1"),
            ("last_active", "TEXT"),
            ("total_cost_paise", "REAL DEFAULT 0.0"),
        ]
        for col_name, col_def in migrations:
            if col_name not in existing_cols:
                conn.execute(f"ALTER TABLE users ADD COLUMN {col_name} {col_def}")


def get_or_create_user(user_id: str) -> dict:
    today = date.today().isoformat()
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM users WHERE user_id = ?", (user_id,)).fetchone()
        if not row:
            conn.execute(
                "INSERT INTO users (user_id, name, last_active) VALUES (?, ?, ?)",
                (user_id, user_id, today),
            )
            row = conn.execute("SELECT * FROM users WHERE user_id = ?", (user_id,)).fetchone()
        return _sanitize_user(row)


def create_session(user_id: str) -> str:
    token = secrets.token_urlsafe(24)
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO sessions (token, user_id) VALUES (?, ?)",
            (token, user_id),
        )
    return token


def verify_session(token: str) -> str | None:
    if not token:
        return None
    with get_conn() as conn:
        row = conn.execute(
            "SELECT user_id FROM sessions WHERE token = ?",
            (token,),
        ).fetchone()
        return row["user_id"] if row else None


def delete_session(token: str) -> None:
    if not token:
        return
    with get_conn() as conn:
        conn.execute("DELETE FROM sessions WHERE token = ?", (token,))


def register_or_login(
    user_id: str,
    pin: str,
    name: str = "",
    language_pref: str = "hinglish",
    goal: str = "interview_intro",
) -> dict:
    uid = (user_id or "").strip()
    pin_str = (pin or "").strip()
    if not USERNAME_RE.fullmatch(uid):
        raise ValueError("Username must be 2-24 characters (letters, numbers, _ or -).")
    if not PIN_RE.fullmatch(pin_str):
        raise ValueError("PIN must be exactly 4 digits.")

    lang = (language_pref or "hinglish").strip().lower()
    if lang not in VALID_LANGUAGES:
        lang = "hinglish"

    user_goal = (goal or "interview_intro").strip().lower()
    if user_goal not in VALID_GOALS:
        user_goal = "interview_intro"

    today = date.today()
    today_iso = today.isoformat()

    with get_conn() as conn:
        row = conn.execute("SELECT * FROM users WHERE user_id = ?", (uid,)).fetchone()
        if row:
            if not _verify_pin(pin_str, row["pin_hash"]):
                raise PermissionError("Incorrect PIN for this account.")

            last_active_str = row["last_active"]
            streak = int(row["streak_days"] or 1)
            if last_active_str:
                try:
                    last_active_date = date.fromisoformat(last_active_str)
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

            conn.execute(
                "UPDATE users SET streak_days = ?, last_active = ? WHERE user_id = ?",
                (streak, today_iso, uid),
            )
            updated = conn.execute("SELECT * FROM users WHERE user_id = ?", (uid,)).fetchone()
            token = secrets.token_urlsafe(24)
            conn.execute("INSERT INTO sessions (token, user_id) VALUES (?, ?)", (token, uid))
            profile = _sanitize_user(updated)
            profile["level_progress"] = get_level_progress(profile["xp"])
            return {"status": "logged_in", "token": token, "profile": profile}

        display_name = (name or "").strip() or uid
        pin_hash = _hash_pin(pin_str)
        conn.execute(
            """
            INSERT INTO users (user_id, name, pin_hash, language_pref, goal, skill_level, xp, streak_days, last_active)
            VALUES (?, ?, ?, ?, ?, 1, 0, 1, ?)
            """,
            (uid, display_name, pin_hash, lang, user_goal, today_iso),
        )
        created = conn.execute("SELECT * FROM users WHERE user_id = ?", (uid,)).fetchone()
        token = secrets.token_urlsafe(24)
        conn.execute("INSERT INTO sessions (token, user_id) VALUES (?, ?)", (token, uid))
        profile = _sanitize_user(created)
        profile["level_progress"] = get_level_progress(profile["xp"])
        return {"status": "registered", "token": token, "profile": profile}


def update_preferences(
    user_id: str,
    language_pref: str | None = None,
    goal: str | None = None,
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

    with get_conn() as conn:
        if updates:
            params.append(user_id)
            conn.execute(
                f"UPDATE users SET {', '.join(updates)} WHERE user_id = ?",
                params,
            )
        row = conn.execute("SELECT * FROM users WHERE user_id = ?", (user_id,)).fetchone()
        profile = _sanitize_user(row)
        profile["level_progress"] = get_level_progress(profile["xp"])
        return profile


def add_xp(user_id: str, points: int) -> dict:
    get_or_create_user(user_id)
    pts = int(points)
    with get_conn() as conn:
        conn.execute(
            "UPDATE users SET xp = MAX(0, COALESCE(xp, 0) + ?) WHERE user_id = ?",
            (pts, user_id),
        )
        row = conn.execute("SELECT xp FROM users WHERE user_id = ?", (user_id,)).fetchone()
        new_xp = int(row["xp"] or 0)
    return {"xp": new_xp, "xp_added": pts, "level_progress": get_level_progress(new_xp)}


def resolve_mistake(user_id: str, mistake_id: int) -> dict:
    get_or_create_user(user_id)
    with get_conn() as conn:
        row = conn.execute(
            "SELECT id, resolved FROM mistakes WHERE id = ? AND user_id = ?",
            (mistake_id, user_id),
        ).fetchone()
        if not row:
            raise LookupError("Mistake not found.")

        if int(row["resolved"] or 0) == 1:
            user_row = conn.execute("SELECT xp FROM users WHERE user_id = ?", (user_id,)).fetchone()
            current_xp = int(user_row["xp"] or 0)
            return {
                "status": "already_resolved",
                "mistake_id": mistake_id,
                "xp_awarded": 0,
                "already_resolved": True,
                "xp": current_xp,
                "level_progress": get_level_progress(current_xp),
            }

        conn.execute(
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
    with get_conn() as conn:
        cur = conn.execute("DELETE FROM messages WHERE user_id = ?", (user_id,))
    return {"status": "cleared", "deleted_messages": cur.rowcount}


def get_memory_snapshot(user_id: str, recent_turns: int = 10) -> dict:
    """Returns compressed user state + recent turns to keep prompt tokens low."""
    user = get_or_create_user(user_id)
    user["level_progress"] = get_level_progress(user["xp"])
    with get_conn() as conn:
        unresolved = conn.execute(
            "SELECT id, concept, example_error, created_at FROM mistakes "
            "WHERE user_id = ? AND resolved = 0 ORDER BY id DESC LIMIT 20",
            (user_id,),
        ).fetchall()
        resolved = conn.execute(
            "SELECT id, concept, example_error, created_at FROM mistakes "
            "WHERE user_id = ? AND resolved = 1 ORDER BY id DESC LIMIT 20",
            (user_id,),
        ).fetchall()
        stats_row = conn.execute(
            """
            SELECT
                (SELECT COUNT(*) FROM messages WHERE user_id = ? AND role = 'user') AS total_turns,
                (SELECT COUNT(*) FROM mistakes WHERE user_id = ?) AS total_mistakes_logged,
                (SELECT COUNT(*) FROM mistakes WHERE user_id = ? AND resolved = 1) AS mistakes_resolved,
                (SELECT COUNT(*) FROM messages WHERE user_id = ? AND tool_used IS NOT NULL AND tool_used != '') AS tools_used_count
            """,
            (user_id, user_id, user_id, user_id),
        ).fetchone()
        history = conn.execute(
            "SELECT role, content, tool_used, latency_ms, cost_paise, created_at "
            "FROM messages WHERE user_id = ? ORDER BY id DESC LIMIT ?",
            (user_id, recent_turns),
        ).fetchall()

    return {
        "profile": user,
        "unresolved_mistakes": [dict(m) for m in unresolved],
        "resolved_mistakes": [dict(m) for m in resolved],
        "stats": dict(stats_row) if stats_row else {
            "total_turns": 0,
            "total_mistakes_logged": 0,
            "mistakes_resolved": 0,
            "tools_used_count": 0,
        },
        "recent_history": [dict(h) for h in reversed(history)],
    }


if __name__ == "__main__":
    init_db()
    print("Initialized bhashacoach.db:", get_memory_snapshot("demo_user"))
