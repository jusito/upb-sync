"""Fixed error catalog and code location (`ort`) for log and state.

Errors leave only as a code from this catalog and as `ort` = `module:function`
in outputs, never as free text or `str(exc)` (spec.md §7.1). A location is a versioned string of the own source
or a fixed form (plan operator-config §6.3).
"""

from enum import StrEnum

import httpx


class ErrorCode(StrEnum):
    # Run and call
    CREDENTIALS_MISSING = "credentials_missing"
    INVALID_CALL = "invalid_call"
    NOT_IMPLEMENTED = "not_implemented"
    INTERNAL_ERROR = "internal_error"
    DIRECTORY_MISSING = "directory_missing"
    DIRECTORY_NOT_WRITABLE = "directory_not_writable"
    DIRECTORY_NOT_READABLE = "directory_not_readable"
    RUN_HALTED = "run_halted"
    RUN_ABORTED = "run_aborted"
    LOGIN_FAILED = "login_failed"
    LOGIN_REFUSED = "login_refused"  # the source answered and refused, cause open (D194)
    PASSWORD_EXPIRED = "password_expired"
    FORUM_PREFERENCE = "forum_preference"
    # Scheduler (plan scheduler §4.7, D191–D194)
    LOGIN_BLOCKED = "login_blocked"
    SCHEDULER_HALTED = "scheduler_halted"
    SCHEDULER_BUSY = "scheduler_busy"
    SCHEDULER_STATE_INVALID = "scheduler_state_invalid"
    # Log and secrets
    SECRET_FILTERED = "secret_filtered"
    SECRET_IN_OUTPUT = "secret_in_output"
    SECRET_TOO_SHORT = "secret_too_short"
    LOG_FIELD_INADMISSIBLE = "log_field_inadmissible"
    LIBRARY_LOG = "library_log"
    PYTHON_WARNING = "python_warning"
    # Policy, general rules (request-policy.md §1)
    POLICY_URL = "policy_url"
    POLICY_SCHEMA = "policy_schema"
    POLICY_PORT = "policy_port"
    POLICY_HOST = "policy_host"
    POLICY_METHOD = "policy_method"
    POLICY_PATH = "policy_path"
    POLICY_NO_RULE = "policy_no_rule"
    POLICY_FORBIDDEN = "policy_forbidden"
    PARAMETER_UNKNOWN = "parameter_unknown"
    PARAMETER_DUPLICATE = "parameter_duplicate"
    PARAMETER_MISSING = "parameter_missing"
    PARAMETER_VALUE = "parameter_value"
    PARAMETER_CONFLICT = "parameter_conflict"
    SESSKEY_INADMISSIBLE = "sesskey_inadmissible"
    LANG_INADMISSIBLE = "lang_inadmissible"
    BODY_INVALID = "body_invalid"
    BATCH_INVALID = "batch_invalid"
    HEADER_INADMISSIBLE = "header_inadmissible"
    # Policy, conditions
    ONLY_AS_REDIRECT = "only_as_redirect"
    ROLE_MISSING = "role_missing"
    COURSE_ATTRIBUTION = "course_attribution"
    A1_MISSING = "a1_missing"
    ORIGIN_MISSING = "origin_missing"
    LOGIN_LIMIT = "login_limit"
    PAUL_SESSION = "paul_session"
    YTDLP_CALL_MISSING = "ytdlp_call_missing"
    BLOCKED_D42 = "blocked_d42"
    BLOCKED_N27 = "blocked_n27"
    BLOCKED_O6 = "blocked_o6"
    # Redirects (request-policy.md §1.6)
    REDIRECT_DESTINATION_REJECTED = "redirect_destination_rejected"
    REDIRECT_LIMIT = "redirect_limit"
    # Network
    NET_TIMEOUT = "net_timeout"
    NET_ERROR = "net_error"
    RESPONSE_TOO_LARGE = "response_too_large"
    REQUEST_FAILURE_RATE = "request_failure_rate"  # H4 (plan deletion §4.3, D285)
    # Storage
    PATH_INVALID = "path_invalid"
    MIGRATION_FAILED = "migration_failed"
    DELETION_DEFERRED = "deletion_deferred"  # H2, H3, M, window (plan deletion §8, D292)
    # Events (AP C; shared with PAUL/Uni-Web)
    ICS_INVALID = "ics_invalid"
    MONTH_VIEW_UNKNOWN = "month_view_unknown"
    TIMEZONE_UNKNOWN = "timezone_unknown"
    DATE_UNREADABLE = "date_unreadable"
    EVENT_LABEL_UNKNOWN = "event_label_unknown"
    EVENT_TIME_DEVIATION = "event_time_deviation"
    EVENT_AMBIGUOUS = "event_ambiguous"
    EVENTS_INVENTORY_INVALID = "events_inventory_invalid"
    # PAUL, Uni-Web and deadlines (AP D)
    PAUL_LOGIN_FORM = "paul_login_form"
    PAUL_LOGIN_CHAIN = "paul_login_chain"
    PAUL_PAGE_UNKNOWN = "paul_page_unknown"
    PAUL_VERSION = "paul_version"
    PAUL_MONTH_MISSING = "paul_month_missing"
    PAUL_DATE_UNKNOWN = "paul_date_unknown"
    PAUL_EXAMS_UNKNOWN = "paul_exams_unknown"
    PAUL_EXAM_ID_COLLISION = "paul_exam_id_collision"
    PAUL_MONTH_VIEW_UNKNOWN = "paul_month_view_unknown"
    PAUL_SESSION_ID_COLLISION = "paul_session_id_collision"
    PAUL_MODULES_UNKNOWN = "paul_modules_unknown"
    ICS_TIMEZONE = "ics_timezone"
    UNIWEB_TABLE_UNKNOWN = "uniweb_table_unknown"
    DEADLINES_PAGE_UNKNOWN = "deadlines_page_unknown"
    RULES_CHECK = "rules_check"
    RULES_INVALID = "rules_invalid"
    RULES_MISSING = "rules_missing"
    RULE_REFERENCE_MISSING = "rule_reference_missing"
    SEMESTER_BOUNDARIES_FALLBACK = "semester_boundaries_fallback"
    # PANDA (AP B)
    LOGIN_FORM_UNKNOWN = "login_form_unknown"
    PASSWORD_EXPIRING = "password_expiring"
    SESSION_LOST = "session_lost"
    PAGE_UNRECOGNIZED = "page_unrecognized"
    REPORT_INCOMPLETE = "report_incomplete"
    COURSE_UNKNOWN = "course_unknown"
    COURSE_LIST_INCOMPLETE = "course_list_incomplete"
    STRUCTURE_DEVIATION = "structure_deviation"
    ROLE_TEACHING = "role_teaching"
    ROLE_UNCLEAR = "role_unclear"
    GRADE_UNKNOWN = "grade_unknown"
    SUBMISSION_UNKNOWN = "submission_unknown"
    ANNOUNCEMENTS_UNKNOWN = "announcements_unknown"
    REVIEW_UNKNOWN = "review_unknown"  # plan quiz-submissions §4.1, D141
    # Subprocesses
    DOWNLOAD_INCOMPLETE = "download_incomplete"
    DOWNLOAD_REPLY = "download_reply"
    OS_ERROR = "os_error"
    VIMP_STRUCTURE = "vimp_structure"
    YOUTUBE_EXTRACTION = "youtube_extraction"
    YOUTUBE_NO_FORMAT = "youtube_no_format"
    YOUTUBE_VERSION = "youtube_version"
    LOCK_MISSING = "lock_missing"
    SUBPROCESS_BLOCKED = "subprocess_blocked"
    FFMPEG_ERROR = "ffmpeg_error"
    FFMPEG_TIMEOUT = "ffmpeg_timeout"
    SUBPROCESS_REJECTED = "subprocess_rejected"
    # Two-stage media (plan Medien-zweistufig §5–§7)
    STORAGE_BLOCKED = "storage_blocked"
    STORAGE_WRITE_ERROR = "storage_write_error"
    RAW_SOURCE_CHANGED = "raw_source_changed"
    ENCODING_CRASH = "encoding_crash"
    JOB_DISCARDED = "job_discarded"
    JOB_RETRY = "job_retry"
    ENCODING_SERVICE_MISSING = "encoding_service_missing"
    ENCODING_SERVICE_SILENT = "encoding_service_silent"
    # Plan repo-layout §9.3 (D131)
    OLD_MOUNT_PATH = "old_mount_path"
    # Calendar (plan calendar-sync §11, D107)
    DAV_CONFIG_INVALID = "dav_config_invalid"
    DAV_AUTH_FAILED = "dav_auth_failed"
    DAV_DISCOVERY_FAILED = "dav_discovery_failed"
    DAV_CALENDAR_INVALID = "dav_calendar_invalid"
    DAV_CALENDAR_CREATE_FAILED = "dav_calendar_create_failed"
    DAV_STATUS = "dav_status"
    DAV_PRECONDITION_FAILED = "dav_precondition_failed"
    DAV_ITEM_REJECTED = "dav_item_rejected"
    DAV_RESPONSE_INVALID = "dav_response_invalid"
    CALENDAR_SNAPSHOT_INVALID = "calendar_snapshot_invalid"
    CALENDAR_DELETION_DEFERRED = "calendar_deletion_deferred"


# Plan operator-config §6.3 (D176, OC-R4): the only first segments a location may name; the rest never goes out.
KNOWN_LOGGERS = frozenset({
    "upb_sync", "upb_sync_core", "upb_sync_util", "upb_sync_encode_videos", "upb_sync_calendar_sync", "httpx",
    "httpcore", "h11", "yt_dlp", "urllib3", "charset_normalizer", "bs4", "yaml", "asyncio", "concurrent", "py",
    "root"})
BUILTIN_WARNINGS = frozenset({
    "Warning", "UserWarning", "DeprecationWarning", "PendingDeprecationWarning", "SyntaxWarning", "RuntimeWarning",
    "FutureWarning", "ImportWarning", "UnicodeWarning", "BytesWarning", "ResourceWarning", "EncodingWarning"})
OTHER_EXCEPTION = "other:exception"
_OWN = frozenset({"upb_sync", "upb_sync_core", "upb_sync_util", "upb_sync_encode_videos", "upb_sync_calendar_sync"})
# Plan field-fixes-2 §1 (D411): a location in third-party code names the exception class, but only from this list,
# by exact type; the name is fixed when this module loads (never from the raised object, never the message).
_NAMED_EXCEPTIONS = {
    **{t: t.__name__ for t in (
        ValueError, TypeError, KeyError, IndexError, LookupError, AttributeError, RuntimeError, AssertionError,
        NotImplementedError, RecursionError, OverflowError, ZeroDivisionError, OSError, UnicodeError,
        UnicodeEncodeError, UnicodeDecodeError, StopIteration)},
    **{t: t.__name__ for t in (
        httpx.DecodingError, httpx.TooManyRedirects, httpx.InvalidURL, httpx.CookieConflict, httpx.StreamConsumed,
        httpx.StreamClosed, httpx.ResponseNotRead, httpx.RequestNotRead, httpx.ConnectTimeout, httpx.ReadTimeout,
        httpx.WriteTimeout, httpx.PoolTimeout, httpx.ConnectError, httpx.ReadError, httpx.WriteError,
        httpx.CloseError, httpx.RemoteProtocolError, httpx.LocalProtocolError, httpx.ProxyError,
        httpx.UnsupportedProtocol)},
}


def _segment(name) -> str | None:
    segment = name.split(".")[0] if isinstance(name, str) else None
    return segment if segment in KNOWN_LOGGERS else None


def logger_location(name) -> str:
    """`<first segment>:log` of a known logger, else `other:log`."""
    segment = _segment(name)
    return f"{segment}:log" if segment else "other:log"


def warning_location(category) -> str:
    """`builtins:<name>` of a built-in warning class, else `other:warning`."""
    if isinstance(category, type) and category.__module__ == "builtins" and category.__name__ in BUILTIN_WARNINGS:
        return f"builtins:{category.__name__}"
    return "other:warning"


def _innermost(exc):
    tb = getattr(exc, "__traceback__", None)
    if tb is None:
        return None
    while tb.tb_next is not None:
        tb = tb.tb_next
    return tb.tb_frame


def channel_location(exc) -> str:
    """Hook channels (`excepthook`, `threading.excepthook`, `unraisablehook`): `<first segment>:exception` of the
    innermost frame's module when that segment is known, else `other:exception`; never a module path or a function.
    For a known third-party segment `<segment>:<class>` when the exact class is in `_NAMED_EXCEPTIONS` (D411)."""
    frame = _innermost(exc)
    segment = _segment(frame.f_globals.get("__name__")) if frame is not None else None
    if segment is None:
        return OTHER_EXCEPTION
    named = _NAMED_EXCEPTIONS.get(type(exc)) if segment not in _OWN else None
    return f"{segment}:{named or 'exception'}"


def location_of(exc: BaseException) -> str:
    """`module:function` of the innermost traceback location when it is a pair of the own source (`KNOWN_LOCATIONS`),
    else `channel_location`; never the exception text (D66, plan operator-config §6.3)."""
    from upb_sync_core.output.locations import KNOWN_LOCATIONS
    frame = _innermost(exc)
    if frame is not None:
        candidate = f"{frame.f_globals.get('__name__')}:{frame.f_code.co_name}"
        if candidate in KNOWN_LOCATIONS:
            return candidate
    return channel_location(exc)
