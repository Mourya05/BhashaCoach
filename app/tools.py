import json
import re

from app.db import (
    MAX_SKILL_LEVEL,
    consume_quiz_promotion,
    create_quiz_attempt,
    get_active_quiz_attempt,
    get_or_create_user,
    get_unconsumed_passed_quiz,
    grade_quiz_attempt,
    insert_mistake,
    set_user_skill_level,
)

LESSONS = {
    "tenses": {
        1: {
            "title": "Simple Present vs Present Continuous",
            "rule": "Daily habits = 'I work' (V1). Happening right now = 'I am working' (is/am/are + V-ing).",
            "common_mistake": "Using 'am/is + V-ing' for daily routines (e.g., 'I am going daily').",
            "examples": [
                "Wrong: 'I am going to office daily.' -> Right: 'I go to office daily.'",
                "Wrong: 'She is knowing the answer.' -> Right: 'She knows the answer.'",
            ],
            "practice_prompt": "Ask the user to say in English: 'Main roz subah chai peeta hoon.'",
        },
        2: {
            "title": "Simple Past vs Present Perfect",
            "rule": "Finished past time (yesterday, last week, 2023) = V2 ('I went'). No specific time / still relevant = has/have + V3 ('I have finished').",
            "common_mistake": "Using 'have + V3' with finished past time words like 'yesterday' or 'last night'.",
            "examples": [
                "Wrong: 'I have seen him yesterday.' -> Right: 'I saw him yesterday.'",
                "Right (no specific time): 'I have submitted the report.'",
            ],
            "practice_prompt": "Ask the user to fix: 'I have submitted the form last night.'",
        },
        3: {
            "title": "Future Plans & Polite Conditionals",
            "rule": "Planned decision = 'going to' / 'will'. Polite workplace requests/hypotheticals = 'would' / 'could' + V1.",
            "common_mistake": "Using 'will' twice in 'if' clauses (e.g., 'If I will get time, I will call').",
            "examples": [
                "Wrong: 'If I will finish early, I will join.' -> Right: 'If I finish early, I will join.'",
                "Right (polite): 'Could you please share the updated sheet?'",
            ],
            "practice_prompt": "Ask the user to fix: 'If the client will agree, we will start tomorrow.'",
        },
    },
    "interview_intro": {
        1: {
            "title": "30-Second Self Introduction",
            "rule": "Formula: Name + Current Role/College + 1 Key Skill + 1 Project/Goal. Never start with 'Myself [Name]'.",
            "common_mistake": "Starting with 'Myself Rahul' or sharing family background first.",
            "examples": [
                "Wrong: 'Myself Rahul from Indore.' -> Right: 'Hi, I am Rahul from Indore.'",
                "Right: 'I am a B.Com graduate skilled in Excel and customer support.'",
            ],
            "practice_prompt": "Ask the user to write a 2-line intro using 'I am' instead of 'Myself'.",
        },
        2: {
            "title": "Answering 'Why should we hire you?'",
            "rule": "Formula: 1 Proof of work (number/result) + 1 Soft skill + How it helps the company.",
            "common_mistake": "Giving vague answers like 'I am hardworking, please give me a chance.'",
            "examples": [
                "Weak: 'I need this job and I work hard.' -> Strong: 'I handled 40+ customer tickets daily with 95% satisfaction.'",
                "Strong: 'I built an Excel tracker that saved my team 3 hours every week.'",
            ],
            "practice_prompt": "Ask the user to name one project, internship, or skill with a concrete result.",
        },
        3: {
            "title": "STAR Method for Behavioral Questions",
            "rule": "Structure 'Tell me about a challenge' as Situation -> Task -> Action -> Result in 4 crisp lines.",
            "common_mistake": "Saying 'we' for everything instead of explaining what 'I' personally did.",
            "examples": [
                "Weak: 'We fixed the server issue.' -> Strong: 'I isolated the broken query and cut page load from 5s to 1s.'",
                "Right (Result): 'Because of this fix, we met the Friday launch deadline.'",
            ],
            "practice_prompt": "Ask the user to describe one problem they solved using 'I' + the final result.",
        },
    },
    "excel_basics": {
        1: {
            "title": "SUM, AVERAGE, and COUNT",
            "rule": "Every Excel formula starts with '='. Use =SUM(A1:A10) to add, =AVERAGE(A1:A10) for mean, =COUNT(A1:A10) for numbers.",
            "common_mistake": "Forgetting the '=' sign or typing spaces inside function names.",
            "examples": [
                "Total of A1 to A5: =SUM(A1:A5)",
                "Average marks in B1 to B10: =AVERAGE(B1:B10)",
            ],
            "practice_prompt": "Ask the user what formula calculates the total of cells B1 to B10.",
        },
        2: {
            "title": "VLOOKUP Exact Match Basics",
            "rule": "=VLOOKUP(lookup_value, table_array, col_index, FALSE). Always use FALSE (or 0) for exact ID/name match.",
            "common_mistake": "Leaving the 4th argument blank (defaults to TRUE approximate match, returning wrong rows).",
            "examples": [
                "Find salary in col 3 by EmpID in A2: =VLOOKUP(A2, D2:F50, 3, FALSE)",
                "Note: Lookup value must be in the FIRST column of table_array.",
            ],
            "practice_prompt": "Ask the user why we put FALSE as the last argument in VLOOKUP.",
        },
        3: {
            "title": "IF Conditions & COUNTIF / SUMIF",
            "rule": "Use =IF(condition, true_val, false_val) for pass/fail logic, and =SUMIF(range, criteria, sum_range) for conditional totals.",
            "common_mistake": "Forgetting double quotes around text criteria like \"Pass\" or \"Sales\".",
            "examples": [
                "Pass/Fail check: =IF(B2>=40, \"Pass\", \"Fail\")",
                "Total Sales dept revenue: =SUMIF(A2:A20, \"Sales\", C2:C20)",
            ],
            "practice_prompt": "Ask the user to write an =IF formula that returns \"Pass\" if A1 >= 50 else \"Fail\".",
        },
    },
}

QUIZ_BANK = {
    "tenses": {
        1: [
            {
                "id": "q1",
                "prompt": "Pick the correct sentence for a daily habit:",
                "options": {"A": "She is going to college every day.", "B": "She goes to college every day.", "C": "She go to college every day."},
                "correct_option": "B",
                "accepted_texts": ["b", "she goes to college every day", "goes"],
                "explanation": "Daily habits use Simple Present; with 'She', add -es ('goes').",
            },
            {
                "id": "q2",
                "prompt": "Which sentence is grammatically right?",
                "options": {"A": "I am knowing him.", "B": "I knowing him.", "C": "I know him."},
                "correct_option": "C",
                "accepted_texts": ["c", "i know him", "know"],
                "explanation": "'Know' is a state verb and is not used in -ing continuous form.",
            },
            {
                "id": "q3",
                "prompt": "Fill in the blank: 'Right now, I ___ (prepare) for my interview.'",
                "options": {"A": "am preparing", "B": "prepare", "C": "preparing"},
                "correct_option": "A",
                "accepted_texts": ["a", "am preparing", "i am preparing"],
                "explanation": "Actions happening right now use is/am/are + V-ing.",
            },
        ],
        2: [
            {
                "id": "q1",
                "prompt": "Pick the correct sentence with 'yesterday':",
                "options": {"A": "I have called my manager yesterday.", "B": "I called my manager yesterday.", "C": "I was call my manager yesterday."},
                "correct_option": "B",
                "accepted_texts": ["b", "i called my manager yesterday", "called"],
                "explanation": "Finished past time ('yesterday') always uses Simple Past (V2), not 'have + V3'.",
            },
            {
                "id": "q2",
                "prompt": "Which is right when no specific past time is mentioned?",
                "options": {"A": "I have completed the task.", "B": "I have completed the task last week.", "C": "I did completed the task."},
                "correct_option": "A",
                "accepted_texts": ["a", "i have completed the task"],
                "explanation": "Present Perfect ('have completed') works when no finished past time word is given.",
            },
            {
                "id": "q3",
                "prompt": "Fix: 'He didn't went to office.'",
                "options": {"A": "He didn't gone to office.", "B": "He didn't go to office.", "C": "He not went to office."},
                "correct_option": "B",
                "accepted_texts": ["b", "he didn't go to office", "didn't go", "did not go"],
                "explanation": "After 'did' or 'didn't', always use the base verb V1 ('go'), never V2 ('went').",
            },
        ],
        3: [
            {
                "id": "q1",
                "prompt": "Pick the correct conditional sentence:",
                "options": {"A": "If I will reach early, I will call you.", "B": "If I reach early, I will call you.", "C": "If I reached early, I will call you."},
                "correct_option": "B",
                "accepted_texts": ["b", "if i reach early, i will call you", "if i reach early i will call you"],
                "explanation": "Use Simple Present in the 'if' clause and 'will' only in the main clause.",
            },
            {
                "id": "q2",
                "prompt": "Which is the most polite workplace request?",
                "options": {"A": "Send me the file now.", "B": "Could you please share the file by 5 PM?", "C": "You must send file to me."},
                "correct_option": "B",
                "accepted_texts": ["b", "could you please share the file by 5 pm"],
                "explanation": "'Could you please...' is polite, clear, and professional.",
            },
            {
                "id": "q3",
                "prompt": "Fill in the blank: 'By next month, we ___ finished the training.'",
                "options": {"A": "will have", "B": "will has", "C": "would had"},
                "correct_option": "A",
                "accepted_texts": ["a", "will have"],
                "explanation": "Future Perfect uses 'will have + V3' (never 'will has').",
            },
        ],
    },
    "interview_intro": {
        1: [
            {
                "id": "q1",
                "prompt": "How should you start your interview self-introduction?",
                "options": {"A": "Myself Priya from Pune.", "B": "Hi, I am Priya from Pune.", "C": "I am Priya, my father is a teacher."},
                "correct_option": "B",
                "accepted_texts": ["b", "hi, i am priya from pune", "i am priya from pune"],
                "explanation": "Always use 'I am [Name]' or 'My name is [Name]', never 'Myself [Name]'.",
            },
            {
                "id": "q2",
                "prompt": "What belongs in a crisp 30-second interview intro?",
                "options": {"A": "Childhood hobbies and family tree", "B": "Name, role/degree, 1 key skill, and 1 project/goal", "C": "Your salary expectation first"},
                "correct_option": "B",
                "accepted_texts": ["b", "name, role/degree, 1 key skill, and 1 project/goal"],
                "explanation": "Interviewers want your role, relevant skill, and proof of work in 30 seconds.",
            },
            {
                "id": "q3",
                "prompt": "Fill in the blank: 'I am looking ___ an entry-level role in operations.'",
                "options": {"A": "to", "B": "for", "C": "at"},
                "correct_option": "B",
                "accepted_texts": ["b", "for", "looking for"],
                "explanation": "The correct preposition for seeking a job is 'looking for'.",
            },
        ],
        2: [
            {
                "id": "q1",
                "prompt": "Which answer to 'Why should we hire you?' is strongest?",
                "options": {"A": "Please hire me, I am very sincere.", "B": "I automated daily reports in Excel, saving 4 hours a week.", "C": "I need a job urgently."},
                "correct_option": "B",
                "accepted_texts": ["b", "i automated daily reports in excel, saving 4 hours a week"],
                "explanation": "Concrete proof of work with a measurable result convinces hiring managers.",
            },
            {
                "id": "q2",
                "prompt": "When explaining a skill gap, what is the best approach?",
                "options": {"A": "Lie and say you know it", "B": "Say 'I don't know anything'", "C": "Show willingness + a related skill you already learned fast"},
                "correct_option": "C",
                "accepted_texts": ["c"],
                "explanation": "Honesty paired with fast learning and a related example builds trust.",
            },
            {
                "id": "q3",
                "prompt": "Pick the cleanest closing line for 'Why this company?':",
                "options": {"A": "Because your office is near my house.", "B": "I admire your fintech growth and want to contribute my Excel & support skills.", "C": "Any company is fine for me."},
                "correct_option": "B",
                "accepted_texts": ["b"],
                "explanation": "Connect the company's domain to the value you bring.",
            },
        ],
        3: [
            {
                "id": "q1",
                "prompt": "In the STAR method, what does 'A' stand for?",
                "options": {"A": "Attitude", "B": "Action (what YOU did)", "C": "Achievement"},
                "correct_option": "B",
                "accepted_texts": ["b", "action", "action (what you did)"],
                "explanation": "STAR stands for Situation, Task, Action, Result — focus on 'I' in Action.",
            },
            {
                "id": "q2",
                "prompt": "Which STAR line shows ownership best?",
                "options": {"A": "We somehow fixed the customer complaint.", "B": "I called the client, traced the billing error, and resolved it in 2 hours.", "C": "My manager told everyone to work hard."},
                "correct_option": "B",
                "accepted_texts": ["b"],
                "explanation": "Use 'I' with specific actions and a clear result.",
            },
            {
                "id": "q3",
                "prompt": "What should you ask when the interviewer says 'Any questions for us?'",
                "options": {"A": "No, nothing.", "B": "What does success look like in the first 90 days?", "C": "When is my next increment?"},
                "correct_option": "B",
                "accepted_texts": ["b"],
                "explanation": "Asking about 90-day expectations shows maturity and genuine interest.",
            },
        ],
    },
    "excel_basics": {
        1: [
            {
                "id": "q1",
                "prompt": "Every Excel formula must start with which symbol?",
                "options": {"A": "+", "B": "=", "C": "#"},
                "correct_option": "B",
                "accepted_texts": ["b", "=", "equals", "equal"],
                "explanation": "Excel only evaluates a cell as a formula when it starts with '='.",
            },
            {
                "id": "q2",
                "prompt": "Which formula finds the average of cells C1 to C5?",
                "options": {"A": "=AVG(C1:C5)", "B": "=AVERAGE(C1:C5)", "C": "AVERAGE(C1:C5)"},
                "correct_option": "B",
                "accepted_texts": ["b", "=average(c1:c5)"],
                "explanation": "Excel uses =AVERAGE(...) (not =AVG) and requires the leading '='.",
            },
            {
                "id": "q3",
                "prompt": "Which function counts only cells containing numbers?",
                "options": {"A": "=COUNT(A1:A10)", "B": "=SUM(A1:A10)", "C": "=TEXT(A1:A10)"},
                "correct_option": "A",
                "accepted_texts": ["a", "=count(a1:a10)", "count"],
                "explanation": "=COUNT() counts numeric cells in a range.",
            },
        ],
        2: [
            {
                "id": "q1",
                "prompt": "In VLOOKUP, what do we use for an exact match?",
                "options": {"A": "TRUE", "B": "FALSE", "C": "EXACT"},
                "correct_option": "B",
                "accepted_texts": ["b", "false", "0"],
                "explanation": "FALSE (or 0) forces an exact match in VLOOKUP.",
            },
            {
                "id": "q2",
                "prompt": "Where must the lookup_value column be in VLOOKUP's table_array?",
                "options": {"A": "The last column", "B": "The first (leftmost) column", "C": "Any column"},
                "correct_option": "B",
                "accepted_texts": ["b", "first", "first column", "leftmost"],
                "explanation": "VLOOKUP always searches the first column of table_array and looks right.",
            },
            {
                "id": "q3",
                "prompt": "What does '3' mean in =VLOOKUP(A2, D2:F20, 3, FALSE)?",
                "options": {"A": "Look at row 3", "B": "Return value from the 3rd column of D2:F20", "C": "Repeat 3 times"},
                "correct_option": "B",
                "accepted_texts": ["b"],
                "explanation": "The 3rd argument (col_index_num) is the column number inside table_array to return.",
            },
        ],
        3: [
            {
                "id": "q1",
                "prompt": "Which formula returns \"Pass\" if A1 is 50 or more, else \"Fail\"?",
                "options": {"A": "=IF(A1>=50, \"Pass\", \"Fail\")", "B": "=IF(A1>=50, Pass, Fail)", "C": "=CHECK(A1>=50, \"Pass\", \"Fail\")"},
                "correct_option": "A",
                "accepted_texts": ["a", "=if(a1>=50, \"pass\", \"fail\")"],
                "explanation": "Text outputs inside =IF() must be wrapped in double quotes.",
            },
            {
                "id": "q2",
                "prompt": "Which function adds values in C2:C20 ONLY where A2:A20 equals \"Sales\"?",
                "options": {"A": "=SUM(A2:A20, \"Sales\")", "B": "=SUMIF(A2:A20, \"Sales\", C2:C20)", "C": "=COUNTIF(A2:A20, \"Sales\")"},
                "correct_option": "B",
                "accepted_texts": ["b", "=sumif(a2:a20, \"sales\", c2:c20)"],
                "explanation": "SUMIF(range, criteria, sum_range) sums values matching a condition.",
            },
            {
                "id": "q3",
                "prompt": "How do you wrap a VLOOKUP so #N/A shows \"Not Found\" instead?",
                "options": {"A": "=IFERROR(VLOOKUP(...), \"Not Found\")", "B": "=IGNORE(VLOOKUP(...))", "C": "=ISERROR(VLOOKUP(...))"},
                "correct_option": "A",
                "accepted_texts": ["a", "=iferror(vlookup(...), \"not found\")", "iferror"],
                "explanation": "=IFERROR(formula, fallback) catches #N/A and shows a clean fallback.",
            },
        ],
    },
}


def fetch_micro_lesson(topic: str, level: int = 1) -> dict:
    """Fetches a bite-sized lesson for a topic ('tenses', 'interview_intro', 'excel_basics') and level (1..3)."""
    topic_key = topic.lower().strip()
    if topic_key not in LESSONS:
        return {"error": f"Unknown topic '{topic}'. Available: {list(LESSONS.keys())}"}
    clamped_level = max(1, min(MAX_SKILL_LEVEL, int(level or 1)))
    return {"topic": topic_key, "level": clamped_level, **LESSONS[topic_key][clamped_level]}


def generate_3q_quiz(
    user_id: str,
    topic: str,
    level: int = 1,
    session_id: str | None = None,
) -> dict:
    """Persists a 3-question quiz in quiz_attempts and returns questions WITHOUT answer keys."""
    topic_key = topic.lower().strip()
    if topic_key not in QUIZ_BANK:
        return {"error": f"Unknown topic '{topic}'. Available: {list(QUIZ_BANK.keys())}"}

    clamped_level = max(1, min(MAX_SKILL_LEVEL, int(level or 1)))
    raw_questions = QUIZ_BANK[topic_key][clamped_level]
    attempt = create_quiz_attempt(
        user_id=user_id,
        topic=topic_key,
        level=clamped_level,
        questions_json=json.dumps(raw_questions),
        session_id=session_id,
    )

    public_questions = [
        {"id": q["id"], "prompt": q["prompt"], "options": q["options"]}
        for q in raw_questions
    ]
    return {
        "quiz_id": attempt["id"],
        "topic": topic_key,
        "level": clamped_level,
        "questions": public_questions,
        "instruction": "Present all 3 questions with options A/B/C clearly and ask the user to reply with their 3 answers (e.g., 1A 2B 3C).",
    }


_OPTION_ANSWER_RE = re.compile(
    r"^\s*(?:(?:answer|ans)\s+)?(?:q(?:uestion)?\s*)?[123]?\s*[:.)\-\s]*(?:option\s+)?([abc])\s*[.)]?\s*$",
    re.IGNORECASE,
)


def _normalize_quiz_answer(ans: str) -> str:
    raw = (ans or "").strip()
    m = _OPTION_ANSWER_RE.match(raw)
    if m:
        return m.group(1).lower()
    cleaned = raw.lower()
    cleaned = re.sub(r"^(?:(?:answer|ans)\s+)?(?:q?\d[\.\)\:\-\s]+)", "", cleaned)
    cleaned = re.sub(r"^option\s+", "", cleaned)
    cleaned = cleaned.strip(" .!?,;:\"'")
    return cleaned


def submit_quiz_answers(
    user_id: str,
    answer_1: str,
    answer_2: str,
    answer_3: str,
    session_id: str | None = None,
) -> dict:
    """Deterministically grades the user's active 3-question quiz and handles verified level-up."""
    attempt = get_active_quiz_attempt(user_id, session_id=session_id)
    if not attempt:
        return {
            "graded": False,
            "error": "no_active_quiz",
            "message": "No active quiz found. Generate a 3-question quiz first before grading.",
        }

    questions = json.loads(attempt["questions_json"])
    user_answers = [answer_1, answer_2, answer_3]
    breakdown = []
    score = 0

    for idx, (q, raw_ans) in enumerate(zip(questions, user_answers), start=1):
        norm_ans = _normalize_quiz_answer(raw_ans)
        correct_opt = q["correct_option"].lower()
        accepted = {_normalize_quiz_answer(t) for t in q.get("accepted_texts", [])}
        accepted.add(correct_opt)

        is_correct = bool(norm_ans and norm_ans in accepted)
        if is_correct:
            score += 1
        else:
            insert_mistake(
                user_id=user_id,
                concept=f"{attempt['topic']}_level_{attempt['level']}",
                example_error=f"Q{idx}: {q['prompt']} (answered '{raw_ans.strip()}')",
            )

        breakdown.append({
            "question_id": q["id"],
            "correct": is_correct,
            "your_answer": raw_ans.strip(),
            "expected": f"{q['correct_option']}) {q['options'][q['correct_option']]}",
            "explanation": q["explanation"],
        })

    passed = score >= 2
    xp_awarded = score * 15
    user = get_or_create_user(user_id)
    current_level = user["skill_level"]
    should_promote = bool(passed and int(attempt["level"]) >= current_level and current_level < MAX_SKILL_LEVEL)

    grade_res = grade_quiz_attempt(
        quiz_id=attempt["id"],
        user_id=user_id,
        user_answers_json=json.dumps(user_answers),
        score=score,
        passed=passed,
        xp_awarded=xp_awarded,
        should_promote=should_promote,
    )

    return {
        "graded": True,
        "quiz_id": attempt["id"],
        "topic": attempt["topic"],
        "quiz_level": int(attempt["level"]),
        "score": score,
        "total_questions": len(questions),
        "passed": passed,
        "xp_awarded": xp_awarded,
        "leveled_up": grade_res["leveled_up"],
        "new_level": grade_res["new_level"],
        "new_xp": grade_res["new_xp"],
        "breakdown": breakdown,
    }


def log_user_mistake(user_id: str, concept: str, example_error: str) -> dict:
    """Logs a specific mistake the user made so the tutor remembers it in future sessions."""
    return insert_mistake(user_id=user_id, concept=concept, example_error=example_error)


def adjust_difficulty(user_id: str, direction: str, reason: str = "") -> dict:
    """Adjusts difficulty ('up' or 'down'). Promotion ('up') requires a verified unconsumed passing quiz."""
    user = get_or_create_user(user_id)
    current_level = user["skill_level"]
    dir_key = (direction or "").strip().lower()

    if dir_key in ("up", "+1", "1", "harder"):
        if current_level >= MAX_SKILL_LEVEL:
            return {
                "changed": False,
                "allowed": False,
                "current_level": current_level,
                "reason": "max_level_reached",
            }
        passed_quiz = get_unconsumed_passed_quiz(user_id, min_level=current_level)
        if not passed_quiz:
            return {
                "changed": False,
                "allowed": False,
                "current_level": current_level,
                "reason": "verified_quiz_required",
                "instruction": (
                    "Do NOT promote the user or announce a higher level. "
                    "Warmly explain they need to complete and pass a 3-question quiz first, and offer to start one now."
                ),
            }
        new_level = consume_quiz_promotion(passed_quiz["id"], user_id, current_level + 1)
        return {
            "changed": True,
            "allowed": True,
            "old_level": current_level,
            "new_level": new_level,
            "leveled_up": True,
        }

    if dir_key in ("down", "-1", "easier"):
        if current_level <= 1:
            return {"changed": False, "allowed": True, "current_level": 1, "reason": "min_level_reached"}
        new_level = current_level - 1
        set_user_skill_level(user_id=user_id, new_level=new_level)
        return {
            "changed": True,
            "allowed": True,
            "old_level": current_level,
            "new_level": new_level,
            "leveled_up": False,
        }

    return {"changed": False, "allowed": False, "current_level": current_level, "reason": f"invalid_direction:{direction}"}
