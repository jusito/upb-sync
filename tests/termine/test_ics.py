import pytest

from panda_sync.termine.ics import IcsUngueltig, lese


def test_komponenten_parameter_faltung_escapes():
    c = lese(b'\xef\xbb\xbfBEGIN:VCALENDAR\r\nVERSION:2.0\r\nBEGIN:VEVENT\r\nUID:a\r\nSUMMARY:Hallo\\, Wel\r\n t\\nZeile\\;x\\\\\r\nDTSTART;VALUE=DATE:20261224\r\nATTENDEE;CN="A:B; C":mailto:x@example.org\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n')
    assert c.name == 'VCALENDAR'
    e, = c.komponenten
    assert e.eins('SUMMARY').text == 'Hallo, Welt\nZeile;x\\'
    assert e.eins('DTSTART').parameter == {'VALUE':'DATE'}
    assert e.eins('ATTENDEE').parameter == {'CN':'A:B; C'}
    assert lese(b'BEGIN:VCALENDAR\nEND:VCALENDAR\n').komponenten == ()


@pytest.mark.parametrize('data', [b'<html>Login</html>', b'BEGIN:VCALENDAR\nBEGIN:VEVENT\nEND:VCALENDAR',
    b'BEGIN:VCALENDAR\nEND:VCALENDAR\nEND:VCALENDAR', b'BEGIN:VCALENDAR\nUID:x',
    b'BEGIN:VCALENDAR\nBROKEN\nEND:VCALENDAR', b'BEGIN:VCALENDAR\nSUMMARY:a\\x\nEND:VCALENDAR',
    b'BEGIN:VCALENDAR\nDTSTART;VALUE=DATE;VALUE=DATE:20261224\nEND:VCALENDAR', b'\xff'])
def test_strukturfehler(data):
    with pytest.raises(IcsUngueltig):
        lese(data)


def test_doppelte_pflichteigenschaft():
    c = lese(b'BEGIN:VCALENDAR\nUID:a\nUID:b\nEND:VCALENDAR')
    with pytest.raises(IcsUngueltig):
        c.eins('UID')


def test_text_darf_unpaarige_anfuehrungszeichen_enthalten():
    c = lese(b'BEGIN:VCALENDAR\nSUMMARY:Zitat " ohne Abschluss\nEND:VCALENDAR')
    assert c.eins('SUMMARY').text == 'Zitat " ohne Abschluss'
