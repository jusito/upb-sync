from pathlib import Path
import pytest
from panda_sync.sources.paul_ics import read, PaulIcsError
F=Path(__file__).parents[1]/'fixtures/paul/oktober.ics'

def test_twelve_sessions_location_and_utf16():
    s=read(F.read_bytes());assert len(s)==12
    assert s[0].ort=='A 1 101' and s[0].begin.tzinfo is None
    assert read(b'\xff\xfe'+F.read_bytes())==s


def test_folding_escapes_empty_calendar():
    text=F.read_bytes().decode('utf-16-le')
    e=read(text.replace('SUMMARY:Veranstaltung 1\r\n','SUMMARY:Ein\\, gefalteter\r\n  Titel\\nText\r\n',1).encode('utf-16-le'))
    assert e[0].titel=='Ein, gefalteter Titel\nText'
    assert read((text[:text.index('BEGIN:VEVENT')]+'END:VCALENDAR\r\n').encode('utf-16-le'))==()

@pytest.mark.parametrize('a,b,code',[('CampusNetZeit','Fremd','ics_zeitzone'),('TZOFFSETTO:+0100','TZOFFSETTO:+0200','ics_zeitzone'),('BYMONTH=10','BYMONTH=9','ics_zeitzone'),('TZID=CampusNetZeit','TZID=Europe/Berlin','ics_ungueltig'),('END:VCALENDAR','','ics_ungueltig'),('DTSTART;TZID=CampusNetZeit:','DTSTART:','ics_ungueltig')])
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
    assert exc.value.error.value=='ics_zeitzone'
    assert len(read(F.read_bytes()))==12
