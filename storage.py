"""SQLite storage for lost and found reports."""
import csv
import io
import os
import sqlite3
from contextlib import closing
from datetime import date, datetime, timedelta, timezone

CATEGORIES = ["ID Card", "Books", "Water Bottle", "Keys", "Electronics",
              "Bag", "Clothing", "Other"]
LOCATIONS = ["Library", "Canteen", "Classroom Block", "Laboratory", "Hostel",
             "Sports Ground", "Parking", "Auditorium", "Other"]
STATUSES = ["Lost", "Found", "Returned"]
TYPES = {"lost": "Lost", "found": "Found"}  # report type -> starting status
FIELDS = ["id", "report_type", "name", "category", "description", "location",
          "event_date", "contact", "status", "matched_id", "owner_id"]
# A fixed path, so it works whatever folder the web server starts in.
DEFAULT_DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "campus.db")


def today():
    """Date in India, even when the server clock is on UTC."""
    return datetime.now(timezone(timedelta(hours=5, minutes=30))).date()


class Store:
    def __init__(self, path=DEFAULT_DB):
        self.path = path
        self._run("""CREATE TABLE IF NOT EXISTS items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            report_type TEXT NOT NULL,
            name TEXT NOT NULL,
            category TEXT NOT NULL,
            description TEXT NOT NULL,
            location TEXT NOT NULL,
            event_date TEXT NOT NULL,
            contact TEXT NOT NULL,
            status TEXT NOT NULL,
            matched_id INTEGER,
            owner_id INTEGER)""")

    def _run(self, sql, params=()):
        with closing(sqlite3.connect(self.path)) as conn:
            conn.row_factory = sqlite3.Row
            with conn:  # commits, or rolls back on error
                cur = conn.execute(sql, params)
                return [dict(r) for r in cur.fetchall()], cur.lastrowid

    def add(self, report_type, name, category, description, location,
            event_date, contact, owner_id=None):
        """Validate and save a report. Returns its ID."""
        name, description, contact = (s.strip() for s in (name, description, contact))
        if report_type not in TYPES:
            raise ValueError("Report type must be lost or found.")
        if not (name and description and contact):
            raise ValueError("Item name, description and contact are required.")
        if category not in CATEGORIES:
            raise ValueError("Choose a valid category.")
        if location not in LOCATIONS:
            raise ValueError("Choose a valid location.")
        try:
            day = date.fromisoformat(event_date)
        except ValueError:
            raise ValueError("Enter a valid date (YYYY-MM-DD).") from None
        if day > today():
            raise ValueError("The date cannot be in the future.")
        _, new_id = self._run(
            "INSERT INTO items (report_type, name, category, description, location,"
            " event_date, contact, status, owner_id) VALUES (?,?,?,?,?,?,?,?,?)",
            (report_type, name, category, description, location,
             day.isoformat(), contact, TYPES[report_type], owner_id))
        return new_id

    def get(self, item_id):
        rows, _ = self._run("SELECT * FROM items WHERE id = ?", (item_id,))
        return rows[0] if rows else None

    def search(self, text="", category="", location="", status="", report_type=""):
        """All filters are optional and combine with AND."""
        sql, params = "SELECT * FROM items WHERE 1=1", []
        for column, value in (("category", category), ("location", location),
                              ("status", status), ("report_type", report_type)):
            if value:
                sql += f" AND {column} = ?"
                params.append(value)
        rows, _ = self._run(sql + " ORDER BY event_date DESC, id DESC", params)
        words = text.lower().split()
        return [r for r in rows
                if all(w in f"{r['name']} {r['description']}".lower() for w in words)]

    def set_status(self, item_id, status):
        if status not in STATUSES:
            raise ValueError("Invalid status.")
        item = self.get(item_id)
        if not item:
            raise ValueError("Item not found.")
        if status != "Returned" and item["matched_id"]:
            # Reopening one side of a returned pair unlinks both.
            self._run("UPDATE items SET matched_id = NULL WHERE id IN (?, ?)",
                      (item_id, item["matched_id"]))
            other = self.get(item["matched_id"])
            self._run("UPDATE items SET status = ? WHERE id = ?",
                      (TYPES[other["report_type"]], other["id"]))
        self._run("UPDATE items SET status = ? WHERE id = ?", (status, item_id))

    def confirm_return(self, lost_id, found_id):
        """Mark a matched pair as Returned and link the two reports."""
        lost, found = self.get(lost_id), self.get(found_id)
        if not lost or not found or lost["report_type"] != "lost" \
                or found["report_type"] != "found":
            raise ValueError("Choose one lost report and one found report.")
        if "Returned" in (lost["status"], found["status"]):
            raise ValueError("One of these reports is already returned.")
        self._run("UPDATE items SET status = 'Returned',"
                  " matched_id = CASE id WHEN ? THEN ? ELSE ? END WHERE id IN (?, ?)",
                  (lost_id, found_id, lost_id, lost_id, found_id))

    def to_csv(self):
        out = io.StringIO()
        writer = csv.DictWriter(out, fieldnames=FIELDS)
        writer.writeheader()
        for row in self.search():
            # Stop spreadsheet apps from running user text as a formula.
            writer.writerow({k: "'" + v if isinstance(v, str) and v[:1] in "=+-@" and v
                             else v for k, v in row.items()})
        return out.getvalue()
