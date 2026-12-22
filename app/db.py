import sqlite3
from datetime import date
from pathlib import Path

DB_PATH = Path("bhashacoach.db")

def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    return conn

def init_db() -> None:
    with get_conn() as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS users (
                user_id TEXT PRIMARY KEY,
                name TEXT DEFAULT 'Learner',
                language_pref TEXT DEFAULT 'hinglish', -- 'hindi', 'hinglish', 'english'
                skill_level INTEGER DEFAULT 1,         -- 1 (Beginner) to 5 (Advanced)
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
                role TEXT NOT NULL,                    -- 'user' or 'assistant'
                content TEXT NOT NULL,
                tool_used TEXT,
                latency_ms INTEGER,
                cost_paise REAL DEFAULT 0.0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(user_id)
            );
        """)

def get_or_create_user(user_id: str) -> dict:
    today = date.today().isoformat()
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM users WHERE user_id = ?", (user_id,)).fetchone()
        if not row:
            conn.execute(
                "INSERT INTO users (user_id, last_active) VALUES (?, ?)",
                (user_id, today),
            )
            row = conn.execute("SELECT * FROM users WHERE user_id = ?", (user_id,)).fetchone()
        return dict(row)

def get_memory_snapshot(user_id: str, recent_turns: int = 6) -> dict:
    """Returns compressed user state + recent turns to keep prompt tokens low."""
    user = get_or_create_user(user_id)
    with get_conn() as conn:
        mistakes = conn.execute(
            "SELECT concept, example_error FROM mistakes WHERE user_id = ? AND resolved = 0 ORDER BY id DESC LIMIT 5",
            (user_id,),
        ).fetchall()
        history = conn.execute(
            "SELECT role, content FROM messages WHERE user_id = ? ORDER BY id DESC LIMIT ?",
            (user_id, recent_turns),
        ).fetchall()
    return {
        "profile": user,
        "unresolved_mistakes": [dict(m) for m in mistakes],
        "recent_history": [dict(h) for h in reversed(history)],
    }

if __name__ == "__main__":
    init_db()
    print("Initialized bhashacoach.db:", get_memory_snapshot("demo_user"))