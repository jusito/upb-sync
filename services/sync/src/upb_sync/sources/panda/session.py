"""One login per run; PANDA HTML, AJAX and the purely reading calendar chain."""

import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from urllib.parse import parse_qs, urljoin, urlsplit

from bs4 import BeautifulSoup

from upb_sync_core.output.errors import ErrorCode
from upb_sync_core.secret.register import SecretTooShort
from upb_sync_core.net.response import ResponseTooLarge, ReplyWithheld, NetError
from upb_sync_core.net.client import REDIRECT_STATUS, ChainEnded, PolicyRejected
from upb_sync import login_report
from upb_sync.sources.panda.pages import PandaError, read
from upb_sync.sources.panda.review_phase import reply_time

PANDA = "https://panda.uni-paderborn.de"
HTML_LIMIT = 8 * 1024 * 1024
AJAX_LIMIT = 16 * 1024 * 1024
NET_ERROR = (NetError, ResponseTooLarge, ReplyWithheld, PolicyRejected)


@dataclass(frozen=True)
class Moved:
    """A 3xx reply of P4 that the run does not follow (plan moodle-coverage §4.1): its target, after `urljoin`."""
    url: str


class Session:
    def __init__(self, environment, clock=None):
        self.u = environment
        self.sesskey = None
        self.profile_timezone = ""
        self._attempted = False
        self.clock = clock or (lambda: datetime.now(UTC))
        self._offset = None  # server minus local time of the last PANDA reply with a readable Date (D155)

    def note_reply(self, reply) -> tuple[datetime, bool]:
        """Time of a reply (its Date, else the local receive time) and whether it had a readable Date; a readable
        Date sets the offset between the PANDA clock and the local one."""
        received = self.clock()
        time, has_date = reply_time(reply.head, received)
        if has_date:
            self._offset = time - received
        return time, has_date

    def server_now(self) -> tuple[datetime, bool]:
        """PANDA's clock now: the local clock plus the offset of the last reply with a readable Date (plan
        user-decisions §4.1); without one the local clock, marked as without Date."""
        now = self.clock()
        return (now + self._offset, True) if self._offset is not None else (now, False)

    def abort(self, error):
        if error in (ErrorCode.LOGIN_REFUSED, ErrorCode.PASSWORD_EXPIRED):
            login_report.report("refused", "panda")  # D470
        self.u.context.abort(error)
        raise PandaError(error)

    def login(self):
        if self._attempted or self.u.credentials is None:
            self.abort(ErrorCode.LOGIN_FAILED)
        self._attempted = True
        try:
            with self.u.client.send("GET", PANDA+"/login/index.php") as reply:
                if reply.status != 200:
                    self.abort(ErrorCode.LOGIN_FAILED)
                soup = BeautifulSoup(reply.content(HTML_LIMIT), "html.parser")
            form = soup.select_one("form#login")
            if form is None or form.get("method", "").lower() != "post" or \
                    urljoin(PANDA, form.get("action", "")) != PANDA+"/login/index.php":
                self.abort(ErrorCode.LOGIN_FORM_UNKNOWN)
            fields = form.select("[name]")
            names = [f["name"] for f in fields]
            if len(names) != len(set(names)) or set(names) - {"username", "password", "logintoken", "anchor"} or \
                    not {"username", "password", "logintoken"} <= set(names):
                self.abort(ErrorCode.LOGIN_FORM_UNKNOWN)
            token = form.select_one('[name="logintoken"]').get("value", "")
            self.u.register.remember(token)
            body = {"username": self.u.credentials.user, "password": self.u.credentials.user_password, "logintoken": token}
            if "anchor" in names:
                if form.select_one('[name="anchor"]').get("value", ""):
                    self.abort(ErrorCode.LOGIN_FORM_UNKNOWN)
                body["anchor"] = ""
            login_report.report("attempt", "panda")  # D470: before the credentials leave
            with self.u.client.send("POST", PANDA+"/login/index.php", form=body) as reply:
                if reply.status == 200:
                    self._login_page(reply.content(HTML_LIMIT))
                else:
                    self._loginredirect(reply)
            soup = self.page("/my/courses.php", "courses")
            cfg = None
            for script in soup.select("script"):
                match = re.search(r"\bM\.cfg\s*=\s*(\{.*?\})\s*;", script.get_text(), re.S)
                if match:
                    cfg = json.loads(match[1])
                    break
            if not isinstance(cfg, dict) or cfg.get("wwwroot") != PANDA or not isinstance(cfg.get("sesskey"), str):
                self.abort(ErrorCode.LOGIN_FAILED)  # a sesskey that is no string never reaches the register
            self.sesskey = cfg["sesskey"]
            self.u.register.remember(self.sesskey)
            self.profile_timezone = str(cfg.get("usertimezone", ""))
            login_report.report("accepted", "panda")
        except PandaError:
            raise
        except (*NET_ERROR, ValueError, KeyError, TypeError, SecretTooShort):
            self.abort(ErrorCode.LOGIN_FAILED)

    def _loginredirect(self, reply):
        if self._refused(reply):  # never followed, Location never logged (plan scheduler §5.2, D194)
            self.abort(ErrorCode.LOGIN_REFUSED)
        next = self.u.client.redirect(reply)
        if isinstance(next, ChainEnded):
            return
        if not hasattr(next, "content"):
            self.abort(ErrorCode.LOGIN_FAILED)
        with next:
            finish = self.u.client.redirect(next)
            if not isinstance(finish, ChainEnded):
                if hasattr(finish, "close"):
                    finish.close()
                self.abort(ErrorCode.LOGIN_FAILED)

    @staticmethod
    def _refused(reply) -> bool:
        """P2 redirects back to the login page without `testsession`: Moodle refused (wrong password, unknown user,
        locked account, invalid logintoken, failed LDAP bind all answer alike)."""
        location = reply.head.get("location")
        if reply.status not in (301, 302, 303, 307, 308) or not location:
            return False
        destination = urlsplit(urljoin(reply.url, location))
        return (destination.hostname == "panda.uni-paderborn.de" and destination.path == "/login/index.php"
                and "testsession" not in parse_qs(destination.query, keep_blank_values=True))

    def _login_page(self, unparsed):
        soup = BeautifulSoup(unparsed, "html.parser")
        box = soup.select_one('.confirmation, .box.generalbox, [data-region="confirmation"]')
        text = box.get_text(" ", strip=True).casefold() if box else ""
        user_password = "password" in text or "kennwort" in text or "passwort" in text
        if user_password and ("has expired" in text or "ist abgelaufen" in text):
            self.abort(ErrorCode.PASSWORD_EXPIRED)
        if user_password and ("will expire in" in text or re.search(r"läuft in \d+ tagen ab", text)):
            self.u.log.event(level="warning", source="panda", error=ErrorCode.PASSWORD_EXPIRING)
            return
        self.abort(ErrorCode.LOGIN_FAILED)

    def check_redirect(self, reply):
        try:
            destination = urlsplit(urljoin(reply.url, reply.head.get("location", "")))
        except ValueError:
            return  # no login target; the caller does not know the reply (review round 2, MCR-R6 follow-up)
        if destination.hostname == "panda.uni-paderborn.de" and destination.path == "/login/index.php":
            self.abort(ErrorCode.SESSION_LOST)

    def page(self, path, type, *, course=None, cmid=None, moved=False, format=None):
        """`moved`: a 3xx reply is returned as `Moved`, never followed (after the check for a lost session)."""
        with self.u.client.send("GET", urljoin(PANDA, path), course=course) as reply:
            self.note_reply(reply)
            self.check_redirect(reply)
            if moved and reply.status in REDIRECT_STATUS:
                return Moved(urljoin(reply.url, reply.head.get("location", "")))
            if reply.status != 200:
                raise PandaError(ErrorCode.PAGE_UNRECOGNIZED)
            try:
                return read(reply.content(HTML_LIMIT), type, course=course, cmid=cmid, format=format)
            except PandaError as exc:
                if exc.error == ErrorCode.SESSION_LOST:
                    self.abort(exc.error)
                raise

    def ajax(self, calls, *, course=None):
        body = [{"index": n, "methodname": name, "args": args} for n, (name, args) in enumerate(calls)]
        query = {"sesskey": self.sesskey, "info": ",".join(n for n, _ in calls)}
        with self.u.client.send("POST", PANDA+"/lib/ajax/service.php", query=query, json=body, course=course) as reply:
            self.note_reply(reply)
            self.check_redirect(reply)
            if reply.status != 200:
                raise PandaError(ErrorCode.PAGE_UNRECOGNIZED)
            try:
                payload = json.loads(reply.content(AJAX_LIMIT))
                if not isinstance(payload, list) or len(payload) != len(body):
                    raise ValueError
                result = []
                for item in payload:
                    if item.get("error") is not False:
                        if item.get("exception", {}).get("errorcode") in ("servicerequireslogin", "invalidsesskey"):
                            self.abort(ErrorCode.SESSION_LOST)
                        raise ValueError
                    result.append(item["data"])
                return result
            except (ValueError, KeyError, TypeError, AttributeError):
                raise PandaError(ErrorCode.PAGE_UNRECOGNIZED) from None

    def calendar_ics(self):
        with self.u.client.send("GET", PANDA+"/calendar/export.php") as reply:
            self.check_redirect(reply)
            if reply.status != 200:
                raise PandaError(ErrorCode.PAGE_UNRECOGNIZED)
            soup = BeautifulSoup(reply.content(HTML_LIMIT), "html.parser")
            field = soup.select_one('input[name="sesskey"]')
            if field is None or field.get("value") != self.sesskey:
                raise PandaError(ErrorCode.PAGE_UNRECOGNIZED)
        form = {"sesskey": self.sesskey, "_qf__core_calendar_export_form": "1", "events[exportevents]": "all",
                "period[timeperiod]": "custom", "export": "Export"}
        with self.u.client.send("POST", PANDA+"/calendar/export.php", form=form) as reply:
            self.check_redirect(reply)
            destination = reply.head.get("location", "")
            token = parse_qs(urlsplit(destination).query).get("authtoken", [])
            if len(token) != 1:
                raise PandaError(ErrorCode.PAGE_UNRECOGNIZED)
            try:
                self.u.register.remember(token[0])
            except SecretTooShort:
                raise PandaError(ErrorCode.PAGE_UNRECOGNIZED) from None
            export = self.u.client.redirect(reply)
            if not hasattr(export, "content"):
                raise PandaError(ErrorCode.PAGE_UNRECOGNIZED)
            with export:
                if export.status != 200 or export.rule != "P10":
                    raise PandaError(ErrorCode.PAGE_UNRECOGNIZED)
                return export.content(HTML_LIMIT)
