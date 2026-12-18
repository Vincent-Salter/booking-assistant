"""Turns "next thursday" or "the 24th" into a real date. No AI in here, on purpose.

Small models are unreliable at calendar sums, and a wrong date looks just as confident as a right one.
Code gets it right every time, so the model only passes on the client's words and this file does the sum.

Run  python dates.py  to see how it reads some phrases."""
import re
from datetime import date, timedelta

DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"]
NUMBERS = {"a": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6}

# YOUR TURN: a real decision. It is Monday and a client says "next Thursday". Do they mean in 3 days, or in 10?
# True = the Thursday of next week (10 days). False = the first Thursday to come (3 days).
# People disagree, which is why the client always sees the full date before they confirm.
NEXT_MEANS_NEXT_WEEK = True


def _day_index(word):
    """'thurs' -> 3. Needs at least three letters."""
    for i, name in enumerate(DAYS):
        if len(word) >= 3 and (name.startswith(word) or word.rstrip("s") == name):
            return i
    return None


def _month_index(word):
    for i, name in enumerate(MONTHS):
        if len(word) >= 3 and name.startswith(word):
            return i + 1
    return None


def _safe(y, m, d):
    try:
        return date(y, m, d)
    except ValueError:
        return None


def read_day(text, today):
    """Returns a list of dates (one, or several for "next week"), or an empty list if it cannot tell."""
    t = re.sub(r"[,.!?]", " ", text.lower()).strip()
    t = re.sub(r"\s+", " ", t)

    if m := re.search(r"\b(\d{4})-(\d\d)-(\d\d)\b", t):                       # 2026-12-24
        d = _safe(*map(int, m.groups()))
        return [d] if d else []
    # "in 3 weeks", "3 weeks from today", "two days from now", "in 2 weeks' time". This must come BEFORE the "today" rule,
    # which would otherwise see the word "today" and stop there.
    if m := (re.search(r"\b(\w+) (day|week)s? from (today|now)\b", t) or re.search(r"\bin (\w+) (day|week)s?\b", t)):
        n = NUMBERS.get(m[1]) or (int(m[1]) if m[1].isdigit() else None)
        if n: return [today + timedelta(n * (7 if m[2] == "week" else 1))]
    if "day after tomorrow" in t: return [today + timedelta(2)]
    if re.search(r"\b(tomorrow|tmrw|tomoz)\b", t): return [today + timedelta(1)]
    if re.search(r"\b(today|tonight|this (morning|afternoon|evening))\b", t): return [today]

    if m := re.search(r"\b(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?\b", t):          # 24/12, always day first (UK)
        day, month, year = int(m[1]), int(m[2]), m[3]
        if year: d = _safe(int(year) + (2000 if len(year) == 2 else 0), month, day); return [d] if d else []
        d = _safe(today.year, month, day)
        return [d if d >= today else _safe(today.year + 1, month, day) or d] if d else []

    words = re.findall(r"[a-z]+|\d+", t)
    month = next((_month_index(w) for w in words if _month_index(w)), None)   # 24 december, dec 24th
    number = re.search(r"\b(\d{1,2})(?:st|nd|rd|th)?\b", t)
    if month and number:
        d = _safe(today.year, month, int(number[1]))
        return [d if d >= today else _safe(today.year + 1, month, int(number[1])) or d] if d else []

    monday = today - timedelta(today.weekday())
    weekday = next((_day_index(w) for w in words if _day_index(w) is not None), None)
    if weekday is not None:
        first = today + timedelta((weekday - today.weekday()) % 7 or 7)       # the first one to come, never today
        if re.search(r"\bweek (on|from)\b", t) or re.search(r"day week\b", t): return [first + timedelta(7)]
        if "next" in words and NEXT_MEANS_NEXT_WEEK: return [monday + timedelta(7 + weekday)]
        return [first]

    if "weekend" in t:
        saturday = monday + timedelta(5 + (7 if "next" in words else 0))
        return [d for d in (saturday, saturday + timedelta(1)) if d >= today]
    if "next week" in t: return [monday + timedelta(7 + i) for i in range(7)]
    if "this week" in t: return [monday + timedelta(i) for i in range(7) if monday + timedelta(i) >= today]
    if m := re.fullmatch(r"(?:on )?(?:the )?(\d{1,2})(?:st|nd|rd|th)", t):     # the 24th
        for ahead in range(0, 3):
            y, mo = today.year + (today.month - 1 + ahead) // 12, (today.month - 1 + ahead) % 12 + 1
            d = _safe(y, mo, int(m[1]))
            if d and d >= today: return [d]
    return []


def read_time(text):
    """'4pm', '16:30' or 'half 4' -> minutes after midnight, or None."""
    t = str(text).lower().strip().replace(".", ":")
    if t in ("noon", "midday", "12 noon"): return 720
    half = re.fullmatch(r"half (?:past )?(\d{1,2})\s*(am|pm)?", t)
    m = re.fullmatch(r"(\d{1,2})(?::(\d\d))?\s*(am|pm)?", t)
    if half: hour, minute, ap = int(half[1]), 30, half[2]
    elif m: hour, minute, ap = int(m[1]), int(m[2] or 0), m[3]
    else: return None
    if ap == "pm" and hour < 12: hour += 12
    if ap == "am" and hour == 12: hour = 0
    if ap is None and 1 <= hour <= 7: hour += 12                              # the clinic is never open at 4 in the morning
    return hour * 60 + minute if hour < 24 and minute < 60 else None


clock = lambda mins: f"{mins // 60:02d}:{mins % 60:02d}"
pretty = lambda d: f"{d:%A} {d.day} {d:%B %Y}"

if __name__ == "__main__":
    # YOUR TURN: add phrases your clients would really use. Any that come out wrong? Fix the code, not the model.
    today = date(2026, 12, 14)
    print("Pretending today is", pretty(today))
    for phrase in ["tomorrow", "thursday", "next thursday", "thurs", "a week on friday", "tuesday week", "the 24th", "24 december",
                   "dec 24th", "24/12", "5 jan", "in two weeks", "3 weeks from today", "two weeks from now", "next week", "this weekend", "soonish", "2026-12-24"]:
        found = read_day(phrase, today)
        print(f"  {phrase:18s} {', '.join(pretty(d) for d in found) if found else 'cannot tell, so the assistant must ask'}")
