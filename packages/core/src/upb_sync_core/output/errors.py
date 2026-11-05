"""Fixed error catalog and code location (`ort`) for log and state.

Errors leave only as a code from this catalog and as `ort` = `module:function`
in outputs, never as free text or `str(exc)` (spec.md §7.1).
"""

from enum import StrEnum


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
    PASSWORD_EXPIRED = "password_expired"
    FORUM_PREFERENCE = "forum_preference"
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
    # Storage
    SUBMISSIONS_PROTECTED = "submissions_protected"
    PATH_INVALID = "path_invalid"
    MIGRATION_PENDING = "migration_pending"
    MIGRATION_FAILED = "migration_failed"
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
    VIDEO_TOO_LARGE = "video_too_large"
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
    ENV_RENAMED = "env_renamed"
    DIRECTORY_RENAMED = "directory_renamed"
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


UNKNOWN = "unknown:unknown"


def location_of(exc: BaseException) -> str:
    """`module:function` of the innermost traceback location, without the exception text."""
    tb = exc.__traceback__
    if tb is None:
        return UNKNOWN
    while tb.tb_next is not None:
        tb = tb.tb_next
    return location_of_frame(tb.tb_frame)


def location_of_frame(frame) -> str:
    module_name = frame.f_globals.get("__name__") or "unknown"
    return f"{module_name}:{frame.f_code.co_name}"
