"""Create an admin: uv run python -m src.modules.auth.create_user boss@example.test --company "PT Contoh"

The password is asked for, or taken from NEW_USER_PASSWORD; never give it as an argument, other programs can see those.
"""

import argparse
import sys
from getpass import getpass

from sqlalchemy import text

from ...config import settings
from ...db import session_scope
from .service import UserRefused, create_user


def main(args: list[str]) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("email")
    parser.add_argument("--company", required=True, help="name; a new company is made when no company has it")
    given = parser.parse_args(args)
    password = settings.NEW_USER_PASSWORD.get_secret_value() if settings.NEW_USER_PASSWORD else getpass("Password: ")
    try:
        with session_scope() as session:
            name = {"name": given.company}
            company = (session.scalar(text("SELECT id FROM companies WHERE name = :name LIMIT 1"), name)
                       or session.scalar(text("INSERT INTO companies (name) VALUES (:name) RETURNING id"), name))
            user = create_user(session, company, given.email, password, "admin")
    except UserRefused as error:
        sys.exit(str(error))
    print(f"Created the admin {user.email} of {given.company}")


if __name__ == "__main__":
    main(sys.argv[1:])
