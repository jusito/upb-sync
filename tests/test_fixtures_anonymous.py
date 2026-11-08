"""PAUL/Uni-Web fixtures contain only technical structure and fictitious data."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).parent / 'fixtures'


def test_fixtures_present_and_anonymous():
    files = list((ROOT/'paul').glob('*')) + list((ROOT/'uniweb').glob('*'))
    assert len(files) >= 8
    for path in files:
        text = path.read_bytes().decode('utf-16-le' if path.suffix == '.ics' else 'utf-8')
        assert 'mailto:' not in text.casefold()
        assert not re.search(r'filetransfer\.exe\?',text)
        assert all(re.fullmatch(r'0{14}1|999\d{12}',x) for x in re.findall(r'\d{12,}',text))
        if path.suffix == '.html' and path.parent.name == 'paul' and path.stem != 'login':
            assert 'filename:' in text and 'version:' in text
    manifest = json.loads((ROOT/'paul/herkunft.json').read_text())
    assert set(manifest) == {p.name for p in (ROOT/'paul').glob('*') if p.name != 'herkunft.json'}
    assert all(e['quelle'] for e in manifest.values())
    assert manifest['login.html']['synthetisch'] is False and 'beobachtet 2026-11-08' in (ROOT/'paul/login.html').read_text()
