"""Add made-up sample reports for a demo. Run once:  python seed.py"""
from datetime import timedelta

from storage import Store, today


def seed(store):
    def ago(days):
        return (today() - timedelta(days=days)).isoformat()

    for row in [
        ("lost", "Blue water bottle", "Water Bottle", "Blue steel bottle with a mountain sticker", "Library", ago(3)),
        ("found", "Steel bottle", "Water Bottle", "Blue bottle, sticker of a mountain on side", "Library", ago(2)),
        ("lost", "Room keys", "Keys", "Two keys on a red keychain", "Hostel", ago(5)),
        ("found", "Bunch of keys", "Keys", "Keys with red keychain", "Canteen", ago(4)),
        ("lost", "Physics textbook", "Books", "Engineering physics book, name written inside", "Classroom Block", ago(6)),
        ("found", "Calculator", "Electronics", "Black scientific calculator", "Laboratory", ago(1)),
    ]:
        store.add(*row, contact="student@example.edu")


if __name__ == "__main__":
    db = Store()
    if db.search():
        print("Database already has records; nothing added.")
    else:
        seed(db)
        print("Sample data added.")
