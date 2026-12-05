# Smart Campus Lost-and-Found Management System

Needs Python 3.8 or newer. No packages to install.

## Run on your computer

Set a signup code (people need it to register), then start the app.

    # macOS / Linux
    export LF_SIGNUP_CODE="choose-your-own-code"
    # Windows PowerShell
    $env:LF_SIGNUP_CODE="choose-your-own-code"

    python seed.py      # optional: made-up sample data
    python app.py       # then open http://127.0.0.1:8000

Register on the site, then make yourself admin: `python manage.py YOUR_USERNAME`

Test: `python -m unittest -v`  (use `python3` if `python` is not found)

## Put it online (PythonAnywhere)

1. Create a free account at https://www.pythonanywhere.com.
2. Open a **Bash console** and run (use your repository address; it must be public):

       git clone https://github.com/GITHUB_USER/REPO.git lostfound

3. **Web** tab > **Add a new web app** > **Manual configuration** > pick a Python 3 version.
4. On the Web tab, open the **WSGI configuration file**, delete its contents and paste
   the following, changing `YOURNAME` and the code:

       import sys
       sys.path.insert(0, "/home/YOURNAME/lostfound")
       from app import make_app
       from storage import Store
       application = make_app(Store(), signup_code="choose-your-own-code",
                              secure_cookie=True)

   Keep the real code only in this file, never in GitHub.
5. Turn on **Force HTTPS** on the Web tab, then press **Reload**.
6. Open `https://YOURNAME.pythonanywhere.com`, register, then in the Bash console run
   `cd ~/lostfound && python3 manage.py YOUR_USERNAME`

Free web apps expire after one month, so check the Web tab and extend it before then.
If the files are not at the top level of your repository, add the folder name to the
paths above.

## Who can do what

| Action | Student | Admin |
|---|---|---|
| Search, view contacts, report items | Yes | Yes |
| Update status | Own reports, until linked as returned | Any |
| Confirm a return | Own lost report | Any |
| Export CSV | No | Yes |

## Requirements covered

| Requirement | Where |
|---|---|
| Register lost and found items | Report item page |
| Search and filter by category or location | Search page (also keyword, status, type) |
| Possible matches | Matches page |
| Status: Lost, Found, Returned | Update status, or Confirm returned |
| Record keeping | SQLite file `campus.db`, plus CSV export |

## Files

- `app.py`: web pages and request handling (WSGI)
- `auth.py`: accounts, password hashing, sessions
- `manage.py`: make a user an admin
- `storage.py`: database, validation, search, CSV export
- `matching.py`: match scoring
- `seed.py`: sample data
- `test_app.py`: automated tests

## How matching works

A lost and a found report are compared only if they share a category, the found
date is not before the lost date, and neither is Returned.

| Signal | Points |
|---|---|
| Same category | 30 |
| Shared words in name and description | up to 40 |
| Same location | 20 |
| Found within 7 days of the loss | 10 |

Pairs scoring 50 or more are shown, highest first.

Data structures used: dictionaries for records, lists for results, and sets for
word overlap. Matching compares every open lost report with every open found
report (O(n*m)), which is fine at campus prototype scale.

## Limitations and next steps

- Anyone with the signup code can register and see contact details.
- No password reset, and no page for deleting spam reports or accounts.
- Matching is word-based, so synonyms ("flask" and "bottle") are missed.
- Possible additions: photo upload, email alerts, proof-of-ownership questions.
