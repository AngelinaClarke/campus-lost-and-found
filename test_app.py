"""Run:  python -m unittest -v"""
import io
import os
import re
import tempfile
import unittest
from datetime import timedelta
from urllib.parse import urlencode

from app import make_app
from auth import Auth
from matching import find_matches
from seed import seed
from storage import Store, today


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.store = Store(os.path.join(self.dir.name, "test.db"))

    def tearDown(self):
        self.dir.cleanup()

    def add(self, kind="lost", **changes):
        data = dict(name="Keys", category="Keys", description="red keychain",
                    location="Library", event_date=today().isoformat(),
                    contact="a@example.edu")
        data.update(changes)
        return self.store.add(kind, **data)


class StorageTests(Base):
    def test_register_and_persist(self):
        i = self.add()
        self.assertEqual(Store(self.store.path).get(i)["status"], "Lost")
        self.assertEqual(self.store.get(self.add("found"))["status"], "Found")

    def test_validation(self):
        tomorrow = (today() + timedelta(days=1)).isoformat()
        for bad in ({"name": "  "}, {"category": "x"}, {"location": "x"},
                    {"event_date": "abc"}, {"event_date": tomorrow}):
            with self.assertRaises(ValueError):
                self.add(**bad)

    def test_search_and_filter(self):
        seed(self.store)
        self.assertEqual(len(self.store.search(category="Keys")), 2)
        self.assertEqual(len(self.store.search(location="Library")), 2)
        self.assertEqual(len(self.store.search(text="red keychain", location="Hostel")), 1)

    def test_matching(self):
        seed(self.store)
        names = {(m[2]["name"], m[3]["name"]) for m in find_matches(self.store)}
        self.assertEqual(names, {("Blue water bottle", "Steel bottle"),
                                 ("Room keys", "Bunch of keys")})

    def test_no_match_if_found_before_lost(self):
        self.add()
        self.add("found", event_date=(today() - timedelta(days=1)).isoformat())
        self.assertEqual(find_matches(self.store), [])

    def test_return_and_reopen(self):
        a, b = self.add(), self.add("found")
        self.store.confirm_return(a, b)
        self.assertEqual(self.store.get(a)["matched_id"], b)
        self.assertEqual(self.store.get(b)["matched_id"], a)
        self.assertEqual(find_matches(self.store), [])
        with self.assertRaises(ValueError):
            self.store.confirm_return(a, b)
        self.store.set_status(a, "Lost")
        self.assertEqual(self.store.get(b)["status"], "Found")
        self.assertIsNone(self.store.get(b)["matched_id"])

    def test_csv_blocks_formulas(self):
        self.add(name="=1+1")
        self.assertIn("'=1+1", self.store.to_csv())


class WebTests(Base):
    def setUp(self):
        super().setUp()
        self.app = make_app(self.store, signup_code="campus123")

    def call(self, path, data=None, cookie="", **env):
        body = urlencode(data or {}).encode()
        environ = {"PATH_INFO": path, "REQUEST_METHOD": "GET" if data is None else "POST",
                   "CONTENT_LENGTH": str(len(body)), "wsgi.input": io.BytesIO(body),
                   "HTTP_COOKIE": cookie, "HTTP_HOST": "site.example", **env}
        out = {}
        def start(status, headers):
            out.update(status=int(status[:3]), headers=dict(headers))
        out["body"] = b"".join(self.app(environ, start)).decode()
        return out

    def user(self, name):
        """Register and log in. Returns (cookie, csrf token)."""
        creds = {"username": name, "password": "password123"}
        self.call("/register", {**creds, "code": "campus123"})
        cookie = self.call("/login", creds)["headers"]["Set-Cookie"].split(";")[0]
        html = self.call("/report", cookie=cookie)["body"]
        return cookie, re.search(r'name="csrf" value="([^"]+)"', html).group(1)

    def report(self, who, kind="lost", name="Keys"):
        cookie, csrf = who
        return self.call("/report", dict(
            csrf=csrf, report_type=kind, name=name, category="Keys",
            description="red keychain", location="Library",
            event_date=today().isoformat(), contact="c@example.edu"), cookie)

    def test_login_required(self):
        for path in ("/", "/matches", "/report", "/export.csv"):
            self.assertEqual(self.call(path)["headers"]["Location"], "/login")

    def test_signup_code_and_wrong_password(self):
        creds = {"username": "asha", "password": "password123"}
        self.assertEqual(self.call("/register", {**creds, "code": "no"})["status"], 400)
        self.call("/register", {**creds, "code": "campus123"})
        for _ in range(5):
            self.assertIn("Wrong", self.call("/login", {**creds, "password": "x"})["body"])
        self.assertIn("Too many", self.call("/login", creds)["body"])

    def test_permissions(self):
        owner, other = self.user("owner"), self.user("other")
        self.report(owner)
        self.report(other, "found")
        change = {"id": "1", "status": "Returned"}
        self.assertEqual(self.call("/status", {**change, "csrf": other[1]}, other[0])["status"], 403)
        pair = {"lost_id": "1", "found_id": "2"}
        self.assertEqual(self.call("/return", {**pair, "csrf": other[1]}, other[0])["status"], 403)
        self.assertEqual(self.call("/return", {**pair, "csrf": owner[1]}, owner[0])["status"], 303)
        # A linked report can then only be reopened by an admin.
        reopen = {"id": "1", "status": "Lost", "csrf": owner[1]}
        self.assertEqual(self.call("/status", reopen, owner[0])["status"], 403)
        Auth(self.store).make_admin("owner")
        self.assertEqual(self.call("/status", reopen, owner[0])["status"], 303)
        self.assertEqual(self.call("/export.csv", cookie=owner[0])["status"], 200)
        self.assertEqual(self.call("/export.csv", cookie=other[0])["status"], 403)

    def test_csrf_origin_escaping_and_logout(self):
        who = self.user("asha")
        self.report(who, name="<script>x</script>")
        html = self.call("/", cookie=who[0])["body"]
        self.assertIn("&lt;script&gt;", html)
        self.assertNotIn("<script>x", html)
        self.assertEqual(self.report((who[0], "wrong"))["status"], 403)
        foreign = self.call("/logout", {"csrf": who[1]}, who[0], HTTP_ORIGIN="https://evil.example")
        self.assertEqual(foreign["status"], 403)
        self.call("/logout", {"csrf": who[1]}, who[0])
        self.assertEqual(self.call("/", cookie=who[0])["status"], 303)


if __name__ == "__main__":
    unittest.main()
