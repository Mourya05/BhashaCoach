from app.db import get_conn, get_or_create_user

LESSONS = {
    "tenses": {
        1: {
            "title": "Simple Present vs Present Continuous",
            "rule": "Daily habits = 'I work' (V1). Happening right now = 'I am working' (is/am/are + V-ing).",
            "hinglish_example": "Galat: 'I am going to office daily.' Sahi: 'I go to office daily.'",
            "practice_prompt": "Ask the user to translate: 'Main roz subah chai peeta hoon.'",
        },
        2: {
            "title": "Simple Past vs Present Perfect",
            "rule": "Finished past time (yesterday, last week) = V2 ('I went'). No specific time / still relevant = has/have + V3 ('I have finished').",
            "hinglish_example": "Galat: 'I have seen him yesterday.' Sahi: 'I saw him yesterday.'",
            "practice_prompt": "Ask the user to fix: 'I have submitted the form last night.'",
        },
    },
    "interview_intro": {
        1: {
            "title": "30-Second Self Introduction",
            "rule": "Formula: Name + Current Role/College + 1 Key Skill + 1 Project/Goal. Avoid 'Myself Rahul'.",
            "hinglish_example": "Galat: 'Myself Rahul from Indore.' Sahi: 'Hi, I am Rahul from Indore.'",
            "practice_prompt": "Ask the user to write a 2-line intro using 'I am' instead of 'Myself'.",
        },
        2: {
            "title": "Answering 'Why should we hire you?'",
            "rule": "Formula: 1 Proof of work + 1 Soft skill + How it helps the company.",
            "hinglish_example": "Bolo: 'I built X which saved Y time, and I learn fast.'",
            "practice_prompt": "Ask the user to name one project or skill they are proud of.",
        },
    },
    "excel_basics": {
        1: {
            "title": "SUM, AVERAGE, and COUNT",
            "rule": "Always start formulas with '='. Use =SUM(A1:A10) to add a range.",
            "hinglish_example": "Agar A1 se A5 tak sales hai, total ke liye =SUM(A1:A5) likho.",
            "practice_prompt": "Ask the user what formula adds cells B1 to B10.",
        },
        2: {
            "title": "VLOOKUP Basics",
            "rule": "=VLOOKUP(lookup_value, table_array, col_index, FALSE). Always use FALSE for exact match.",
            "hinglish_example": "Employee ID se salary nikalne ke liye VLOOKUP use hota hai.",
            "practice_prompt": "Ask the user what the last argument (FALSE) does in VLOOKUP.",
        },
    },
}

QUIZ_BANK = {
    "tenses": [
        "Fix this: 'She is going to college every day.'",
        "Fill in the blank: 'Yesterday, I ___ (call) my manager.'",
        "Which is right? A) I am knowing him. B) I know him.",
    ],
    "interview_intro": [
        "Fix this: 'Myself Priya and I am doing B.Com.'",
        "True or False: You should start your interview intro with your family background.",
        "Fill in the blank: 'I am looking ___ an entry-level role in sales.' (for / to)",
    ],
    "excel_basics": [
        "Every Excel formula must start with which symbol?",
        "Write the formula to find the average of cells C1 to C5.",
        "In VLOOKUP, do we use TRUE or FALSE for an exact match?",
    ],
}


def fetch_micro_lesson(topic: str, level: int = 1) -> dict:
    """Fetches a bite-sized lesson for a topic ('tenses', 'interview_intro', 'excel_basics') and level (1 or 2)."""
    topic_key = topic.lower().strip()
    if topic_key not in LESSONS:
        return {"error": f"Unknown topic '{topic}'. Available: {list(LESSONS.keys())}"}
    clamped_level = 1 if level <= 1 else 2
    return {"topic": topic_key, "level": clamped_level, **LESSONS[topic_key][clamped_level]}


def generate_3q_quiz(topic: str) -> dict:
    """Returns a 3-question micro-quiz for the given topic ('tenses', 'interview_intro', 'excel_basics')."""
    topic_key = topic.lower().strip()
    if topic_key not in QUIZ_BANK:
        return {"error": f"Unknown topic '{topic}'. Available: {list(QUIZ_BANK.keys())}"}
    return {"topic": topic_key, "questions": QUIZ_BANK[topic_key]}


def log_user_mistake(user_id: str, concept: str, example_error: str) -> dict:
    """Logs a specific mistake the user made so the tutor remembers it in future sessions."""
    get_or_create_user(user_id)
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO mistakes (user_id, concept, example_error) VALUES (?, ?, ?)",
            (user_id, concept.strip(), example_error.strip()),
        )
    return {"status": "logged", "concept": concept, "example_error": example_error}


def adjust_difficulty(user_id: str, delta: int) -> dict:
    """Adjusts the user's skill_level by delta (+1 to level up, -1 to simplify). Clamped between 1 and 5."""
    user = get_or_create_user(user_id)
    new_level = max(1, min(5, user["skill_level"] + delta))
    with get_conn() as conn:
        conn.execute(
            "UPDATE users SET skill_level = ? WHERE user_id = ?",
            (new_level, user_id),
        )
    return {"status": "updated", "old_level": user["skill_level"], "new_level": new_level}