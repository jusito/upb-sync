import pytest
from helpers.paths import FIXTURES
from upb_sync.sources.paul_ics import read, PaulIcsError
F=FIXTURES/'paul/oktober.ics'

def test_twelve_sessions_location_and_utf16():
    s=read(F.read_bytes());assert len(s)==12
    assert s[0].location=='A 1 101' and s[0].begin.tzinfo is None
    assert read(b'\xff\xfe'+F.read_bytes())==s


def test_folding_escapes_empty_calendar():
    text=F.read_bytes().decode('utf-16-le')
    e=read(text.replace('SUMMARY:Veranstaltung 1\r\n','SUMMARY:Ein\\, gefalteter\r\n  Titel\\nText\r\n',1).encode('utf-16-le'))
    assert e[0].title=='Ein, gefalteter Titel\nText'
    assert read((text[:text.index('BEGIN:VEVENT')]+'END:VCALENDAR\r\n').encode('utf-16-le'))==()

@pytest.mark.parametrize('a,b,code',[('CampusNetZeit','Fremd','ics_timezone'),('TZOFFSETTO:+0100','TZOFFSETTO:+0200','ics_timezone'),('BYMONTH=10','BYMONTH=9','ics_timezone'),('TZID=CampusNetZeit','TZID=Europe/Berlin','ics_invalid'),('END:VCALENDAR','','ics_invalid'),('DTSTART;TZID=CampusNetZeit:','DTSTART:','ics_invalid')])
def test_structural_counter_checks(a,b,code):
    text=F.read_bytes().decode('utf-16-le').replace(a,b)
    with pytest.raises(PaulIcsError) as e:read(text.encode('utf-16-le'))
    assert e.value.error.value==code

@pytest.mark.parametrize('payload',[b'garbage',b'\xff',b'BEGIN:VCALENDAR\nEND:VCALENDAR'])
def test_wrong_encoding(payload):
    with pytest.raises(PaulIcsError):read(payload)


@pytest.mark.parametrize('property',['RDATE:20260601T030000','EXDATE:20261025T030000','EXRULE:FREQ=YEARLY;BYMONTH=10'])
@pytest.mark.parametrize('phase',['STANDARD','DAYLIGHT'])
def test_not_supported_transition_properties_rejected(property,phase):
    text=F.read_bytes().decode('utf-16-le')
    with pytest.raises(PaulIcsError) as exc:
        read(text.replace('END:'+phase,property+'\r\nEND:'+phase).encode('utf-16-le'))
    assert exc.value.error.value=='ics_timezone'
    assert len(read(F.read_bytes()))==12


# Plan paul-timetable-fallback D558: what makes an export unusable (and so triggers the month view)
@pytest.mark.parametrize('cut',['one_byte','empty','before_end_calendar','inside_event'])
def test_unusable_exports(cut):
    text=F.read_bytes().decode('utf-16-le')
    payload={'one_byte':b'B','empty':b'','before_end_calendar':text[:text.rindex('END:VCALENDAR')].encode('utf-16-le'),
             'inside_event':text[:text.rindex('DTEND')].encode('utf-16-le')}[cut]
    with pytest.raises(PaulIcsError) as e:read(payload)
    assert e.value.error.value=='ics_invalid'


@pytest.mark.parametrize('uid',['999000000000001​','a\u0007b'])
def test_uid_with_control_or_format_character_invalid(uid):
    text=F.read_bytes().decode('utf-16-le').replace('UID:999000000000001',f'UID:{uid}',1)
    with pytest.raises(PaulIcsError) as e:read(text.encode('utf-16-le'))
    assert e.value.error.value=='ics_invalid'
