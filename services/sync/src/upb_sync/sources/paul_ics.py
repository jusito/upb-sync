"""PAUL UTF-16LE and checked CampusNet time on the shared ICS base reader."""
from dataclasses import dataclass
from datetime import datetime, timedelta
import re
import unicodedata
from upb_sync_core.output.errors import ErrorCode
from upb_sync_core.events.ics import IcsInvalid, read as base_reader


class PaulIcsError(IcsInvalid):
    def __init__(self,error):
        super().__init__(error.value);self.error=error


@dataclass(frozen=True)
class SessionRaw:
    uid: str | None  # None: from the month view (plan paul-timetable-fallback)
    title: str
    begin: datetime
    finish: datetime
    location: str | None


def _zone(zone):
    try:
        if any(e.name not in {'TZID','LAST-MODIFIED','TZURL'} for e in zone.properties):raise ValueError('time zone property')
        if zone.one('TZID').val!='CampusNetZeit' or len(zone.components)!=2:raise ValueError('TZID')
        if {k.name for k in zone.components}!={'STANDARD','DAYLIGHT'}:raise ValueError('transitions')
        for k in zone.components:
            month,hour,from_,until=(10,3,'+0200','+0100') if k.name=='STANDARD' else (3,2,'+0100','+0200')
            if k.components:raise ValueError('children')
            # Only the observed RRULE determines transitions; RDATE/EXDATE/EXRULE
            # and unknown properties are not silently skipped.
            allowed={'DTSTART','RRULE','TZOFFSETFROM','TZOFFSETTO','TZNAME','COMMENT'}
            if any(e.name not in allowed for e in k.properties):raise ValueError('transition property')
            if any(k.one(n).parameter for n in ('DTSTART','TZOFFSETFROM','TZOFFSETTO')):raise ValueError('transition parameter')
            rule=k.one('RRULE');parts=rule.val.split(';');rr=dict(x.split('=') for x in parts)
            if len(rr)!=len(parts) or rr!={'FREQ':'YEARLY','BYDAY':'-1SU','BYMONTH':str(month)} or rule.parameter:raise ValueError('RRULE')
            start=datetime.strptime(k.one('DTSTART').val,'%Y%m%dT%H%M%S')
            if (start.month,start.hour,start.minute,start.second)!=(month,hour,0,0) or start.weekday()!=6 or (start+timedelta(days=7)).month==month:raise ValueError('transition date')
            if k.one('TZOFFSETFROM').val!=from_ or k.one('TZOFFSETTO').val!=until:raise ValueError('Offset')
    except (ValueError,TypeError,KeyError):
        raise PaulIcsError(ErrorCode.ICS_TIMEZONE) from None


def _time(e):
    if e.parameter!={'TZID':'CampusNetZeit'} or not re.fullmatch(r'[0-9]{8}T[0-9]{6}',e.val):raise ValueError('event time')
    return datetime.strptime(e.val,'%Y%m%dT%H%M%S')


def read(payload):
    try:
        text=payload.decode('utf-16-le').removeprefix('\ufeff')
        calendar=base_reader(text.encode('utf-8'))
        zones=[k for k in calendar.components if k.name=='VTIMEZONE']
        if len(zones)!=1:raise PaulIcsError(ErrorCode.ICS_TIMEZONE)
        _zone(zones[0]);result=[];uids=set()
        for k in calendar.components:
            if k.name=='VTIMEZONE':continue
            if k.name!='VEVENT' or k.components:raise ValueError('event')
            uid=k.one('UID').val
            if not uid.strip() or ':' in uid or uid in uids or any(unicodedata.category(c).startswith('C') for c in uid):raise ValueError('UID')
            uids.add(uid);begin=_time(k.one('DTSTART'));finish=_time(k.one('DTEND'))
            if finish<begin:raise ValueError('time order')
            title=k.one('SUMMARY').text;location=k.one('LOCATION',required=False)
            if not title.strip():raise ValueError('title')
            result.append(SessionRaw(uid,title,begin,finish,location.text if location and location.text.strip() else None))
        return tuple(result)
    except PaulIcsError:raise
    except (UnicodeError,ValueError,AttributeError,TypeError):
        raise PaulIcsError(ErrorCode.ICS_INVALID) from None
