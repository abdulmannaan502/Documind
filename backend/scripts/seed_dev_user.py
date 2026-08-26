"""Create a single development user, for local testing only.

Never runs automatically — this is a manual, explicit action. Production
must not get a default account silently created for it; there is no
code path anywhere in the app itself that calls this.

Usage:
    cd backend
    python scripts/seed_dev_user.py --email dev@example.com --password "a-fine-password"

Reads DATABASE_URL from the environment/`.env` the same way the app
does (via app.core.config.get_settings()). Refuses to run when
APP_ENV=production, as a second line of defense beyond "you have to
invoke this script yourself."
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy.orm import Session  # noqa: E402

from app.auth.exceptions import DuplicateEmailError, WeakPasswordError  # noqa: E402
from app.auth.service import AuthService  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.db.database import engine  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--email", required=True)
    parser.add_argument("--password", required=True)
    args = parser.parse_args()

    settings = get_settings()
    if settings.APP_ENV == "production":
        print("Refusing to seed a development user with APP_ENV=production.", file=sys.stderr)
        return 1

    with Session(engine) as session:
        service = AuthService(session, settings)
        try:
            user = service.register(email=args.email, password=args.password)
        except DuplicateEmailError:
            print(f"A user with email {args.email!r} already exists.", file=sys.stderr)
            return 1
        except WeakPasswordError as exc:
            print(str(exc), file=sys.stderr)
            return 1

    print(f"Created development user {user.email} ({user.id})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
