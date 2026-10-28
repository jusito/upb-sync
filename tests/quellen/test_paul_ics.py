from pathlib import Path
import pytest
from panda_sync.quellen.paul_ics import lese, PaulIcsFehler
F=Path(__file__).parents[1]/'fixtures/paul/oktober.ics'

def test_zwölf_sitzungen_ort_und_utf16():
    s=lese(F.read_bytes());assert len(s)==12
    assert s[0].ort=='A 1 101' and s[0].beginn.tzinfo is None
    assert lese(b'\xff\xfe'+F.read_bytes())==s


def test_faltung_escapes_leerer_kalender():
    text=F.read_bytes().decode('utf-16-le')
    e=lese(text.replace('SUMMARY:Veranstaltung 1\r\n','SUMMARY:Ein\\, gefalteter\r\n  Titel\\nText\r\n',1).encode('utf-16-le'))
    assert e[0].titel=='Ein, gefalteter Titel\nText'
    assert lese((text[:text.index('BEGIN:VEVENT')]+'END:VCALENDAR\r\n').encode('utf-16-le'))==()

@pytest.mark.parametrize('a,b,code',[('CampusNetZeit','Fremd','ics_zeitzone'),('TZOFFSETTO:+0100','TZOFFSETTO:+0200','ics_zeitzone'),('BYMONTH=10','BYMONTH=9','ics_zeitzone'),('TZID=CampusNetZeit','TZID=Europe/Berlin','ics_ungueltig'),('END:VCALENDAR','','ics_ungueltig'),('DTSTART;TZID=CampusNetZeit:','DTSTART:','ics_ungueltig')])
def test_strukturelle_gegenproben(a,b,code):
    text=F.read_bytes().decode('utf-16-le').replace(a,b)
    with pytest.raises(PaulIcsFehler) as e:lese(text.encode('utf-16-le'))
    assert e.value.fehler.value==code

@pytest.mark.parametrize('daten',[b'garbage',b'\xff',b'BEGIN:VCALENDAR\nEND:VCALENDAR'])
def test_falsche_kodierung(daten):
    with pytest.raises(PaulIcsFehler):lese(daten)


@pytest.mark.parametrize('eigenschaft',['RDATE:20260601T030000','EXDATE:20261025T030000','EXRULE:FREQ=YEARLY;BYMONTH=10'])
@pytest.mark.parametrize('phase',['STANDARD','DAYLIGHT'])
def test_nicht_unterstuetzte_uebergangseigenschaften_abgewiesen(eigenschaft,phase):
    text=F.read_bytes().decode('utf-16-le')
    with pytest.raises(PaulIcsFehler) as exc:
        lese(text.replace('END:'+phase,eigenschaft+'\r\nEND:'+phase).encode('utf-16-le'))
    assert exc.value.fehler.value=='ics_zeitzone'
    assert len(lese(F.read_bytes()))==12
