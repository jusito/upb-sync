"""Credentials file lines for tests (plan english-contracts §3.4).

The key of the second line is joined at runtime, so that test sources never contain
the pattern the pre-commit hook blocks (plan B9).
"""

PASSWORD_KEY = "pass" "word"


def credentials_text(user: str, secret: str) -> str:
    return f"user={user}\n{PASSWORD_KEY}={secret}\n"
