"""Fixture contract: small, fully covered, no identities or secrets."""

import json
import re
import runpy
from pathlib import Path

from bs4 import BeautifulSoup

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "panda"


def test_fixtures_manifest_and_hygiene():
    manifest = json.loads((FIXTURES / "herkunft.json").read_text())
    files = sorted(p for p in FIXTURES.rglob("*") if p.is_file() and p.name != "herkunft.json")
    assert len(files) >= 10
    assert set(manifest) == {p.relative_to(FIXTURES).as_posix() for p in files}
    assert sum(p.stat().st_size for p in files) <= 1024 * 1024
    hook = runpy.run_path(str(FIXTURES.parents[2] / '.githooks/pre-commit'))
    for path in files:
        assert path.stat().st_size <= 64 * 1024
        assert manifest[path.relative_to(FIXTURES).as_posix()]["quelle"]
        text = path.read_text()
        assert not re.search(r"user/(?:profile|view)\.php|mailto:|/user/icon/|\[REDACTED\]", text)
        assert not any(not hook['ALLOWED_PLACEHOLDERS'].search(m[0])
                       for pattern in hook['PATTERNS'].values() for m in re.finditer(pattern, text))
        if path.suffix == ".html":
            soup = BeautifulSoup(text, "html.parser")
            assert all(s.get_text().strip().startswith("M.cfg =") for s in soup.select("script"))
            assert not soup.select("style, svg, nav, footer")
            for script in soup.select('script'):
                cfg = json.loads(script.get_text().strip().removeprefix('M.cfg =').strip().removesuffix(';'))
                assert set(cfg) == {'wwwroot', 'sesskey', 'usertimezone'}
