"""Score how likely a lost report and a found report describe the same item."""
import re
from datetime import date

STOP_WORDS = {"a", "an", "the", "and", "or", "of", "in", "on", "at", "with", "my",
              "is", "it", "to", "near", "has", "was", "i", "lost", "found", "one"}
MIN_SCORE = 50


def keywords(item):
    words = re.findall(r"[a-z0-9]+", f"{item['name']} {item['description']}".lower())
    # Dropping a trailing "s" makes "keys" and "key" compare equal.
    return {w[:-1] if len(w) > 3 and w.endswith("s") else w
            for w in words if w not in STOP_WORDS}


def score(lost, found):
    """Return (points out of 100, reasons). 0 means it cannot be a match."""
    if lost["category"] != found["category"]:
        return 0, []
    gap = (date.fromisoformat(found["event_date"])
           - date.fromisoformat(lost["event_date"])).days
    if gap < 0:  # found before it was lost
        return 0, []

    points, reasons = 30, ["same category"]
    a, b = keywords(lost), keywords(found)
    shared = a & b
    if shared:
        # Share of the shorter description's words that also appear in the other.
        points += round(40 * len(shared) / min(len(a), len(b)))
        reasons.append("common words: " + ", ".join(sorted(shared)))
    if lost["location"] == found["location"]:
        points += 20
        reasons.append("same location")
    if gap <= 7:
        points += 10
        reasons.append(f"found {gap} day(s) after loss")
    return points, reasons


def find_matches(store):
    """Possible (points, reasons, lost, found) pairs, best first."""
    lost = [i for i in store.search(report_type="lost") if i["status"] != "Returned"]
    found = [i for i in store.search(report_type="found") if i["status"] != "Returned"]
    results = []
    for l in lost:
        for f in found:
            points, reasons = score(l, f)
            if points >= MIN_SCORE:
                results.append((points, reasons, l, f))
    return sorted(results, key=lambda r: (-r[0], r[2]["id"], r[3]["id"]))
