"""Give an existing account admin rights:  python manage.py USERNAME"""
import sys

from auth import Auth
from storage import Store

if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    try:
        Auth(Store()).make_admin(sys.argv[1])
    except ValueError as error:
        sys.exit(str(error))
    print("Done.")
