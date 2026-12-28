"""Create .env from .env.example with random secrets. Never overwrites an existing .env."""

import secrets
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SECRET_NAMES = ("DJANGO_SECRET_KEY", "POSTGRES_PASSWORD")


def main():
    target = ROOT / ".env"
    text = (ROOT / ".env.example").read_text(encoding="utf-8")
    for name in SECRET_NAMES:
        text = text.replace(f"\n{name}=\n", f"\n{name}={secrets.token_urlsafe(48)}\n")
    try:
        with target.open("x", encoding="utf-8", newline="\n") as file:
            file.write(text)
    except FileExistsError:
        print(".env already exists; left unchanged.")
    else:
        print("Created .env with new random secrets.")


if __name__ == "__main__":
    main()
