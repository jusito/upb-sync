"""PAUL/Uni-Web-Fixtures enthalten ausschließlich technische Struktur und fiktive Daten."""
import re
from pathlib import Path

ROOT = Path(__file__).parent / 'fixtures'


def test_fixtures_present_and_anonymous():
    dateien = list((ROOT/'paul').glob('*')) + list((ROOT/'uniweb').glob('*'))
    assert len(dateien) >= 8
    for path in dateien:
        text = path.read_bytes().decode('utf-16-le' if path.suffix == '.ics' else 'utf-8')
        assert 'mailto:' not in text.casefold()
        assert not re.search(r'filetransfer\.exe\?',text)
        assert all(re.fullmatch(r'0{14}1|999\d{12}',x) for x in re.findall(r'\d{12,}',text))
        if path.suffix == '.html' and path.parent.name == 'paul' and path.stem not in ('login','mlsstart'):
            assert 'filename:' in text and 'version:' in text
    assert 'rekonstruiert, nicht beobachtet' in (ROOT/'paul/login.html').read_text()
