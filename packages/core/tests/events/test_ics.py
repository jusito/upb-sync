import pytest

from upb_sync_core.events.ics import IcsInvalid, read


def test_components_parameter_folding_escapes():
    c = read(b'\xef\xbb\xbfBEGIN:VCALENDAR\r\nVERSION:2.0\r\nBEGIN:VEVENT\r\nUID:a\r\nSUMMARY:Hallo\\, Wel\r\n t\\nZeile\\;x\\\\\r\nDTSTART;VALUE=DATE:20261224\r\nATTENDEE;CN="A:B; C":mailto:x@example.org\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n')
    assert c.name == 'VCALENDAR'
    e, = c.components
    assert e.one('SUMMARY').text == 'Hallo, Welt\nZeile;x\\'
    assert e.one('DTSTART').parameter == {'VALUE':'DATE'}
    assert e.one('ATTENDEE').parameter == {'CN':'A:B; C'}
    assert read(b'BEGIN:VCALENDAR\nEND:VCALENDAR\n').components == ()


@pytest.mark.parametrize('data', [b'<html>Login</html>', b'BEGIN:VCALENDAR\nBEGIN:VEVENT\nEND:VCALENDAR',
    b'BEGIN:VCALENDAR\nEND:VCALENDAR\nEND:VCALENDAR', b'BEGIN:VCALENDAR\nUID:x',
    b'BEGIN:VCALENDAR\nBROKEN\nEND:VCALENDAR', b'BEGIN:VCALENDAR\nSUMMARY:a\\x\nEND:VCALENDAR',
    b'BEGIN:VCALENDAR\nDTSTART;VALUE=DATE;VALUE=DATE:20261224\nEND:VCALENDAR', b'\xff'])
def test_structure_error(data):
    with pytest.raises(IcsInvalid):
        read(data)


def test_duplicate_required_property():
    c = read(b'BEGIN:VCALENDAR\nUID:a\nUID:b\nEND:VCALENDAR')
    with pytest.raises(IcsInvalid):
        c.one('UID')


def test_text_may_contain_unpaired_quotes():
    c = read(b'BEGIN:VCALENDAR\nSUMMARY:Zitat " ohne Abschluss\nEND:VCALENDAR')
    assert c.one('SUMMARY').text == 'Zitat " ohne Abschluss'
