from bs4 import BeautifulSoup

from panda_sync.quellen.panda.bewertungen import lese_bewertungen


def test_zeilen_ueber_cmid_auch_tests_ohne_testabruf():
    soup = BeautifulSoup('<table class="user-grade"><tr><th class="column-itemname"><a href="https://panda.uni-paderborn.de/mod/quiz/view.php?id=9900010">Test</a></th><td class="column-grade">15,0</td><td class="column-range">0–20</td><td class="column-feedback"><p>Gut</p></td></tr></table>', 'html.parser')
    b = lese_bewertungen(soup, {9900010:'quiz'})[9900010]
    assert b.werte == {'grade':'15,0', 'range':'0–20'}
    assert '<p>Gut</p>' in b.feedback
    assert not b.unbewertet
