"""Fester Fehlerkatalog und Code-Stelle (`ort`) für Log und State.

Fehler gehen nur als Code aus diesem Katalog und als `ort` = `modul:funktion`
in Ausgaben, nie als Freitext oder `str(exc)` (spec.md §7.1).
"""

from enum import StrEnum


class ErrorCode(StrEnum):
    # Lauf und Aufruf
    CREDENTIALS_MISSING = "zugang_fehlt"
    INVALID_CALL = "ungueltiger_aufruf"
    NOT_IMPLEMENTED = "nicht_umgesetzt"
    INTERNAL_ERROR = "interner_fehler"
    DIRECTORY_MISSING = "verzeichnis_fehlt"
    DIRECTORY_NOT_WRITABLE = "verzeichnis_nicht_beschreibbar"
    DIRECTORY_NOT_READABLE = "verzeichnis_nicht_lesbar"
    RUN_ABORTED = "lauf_abgebrochen"
    LOGIN_FAILED = "login_fehlgeschlagen"
    PASSWORD_EXPIRED = "passwort_abgelaufen"
    FORUM_PREFERENCE = "forum_praeferenz"
    # Log und Secrets
    SECRET_FILTERED = "secret_gefiltert"
    SECRET_IN_OUTPUT = "secret_in_ausgabe"
    SECRET_TOO_SHORT = "secret_zu_kurz"
    LOG_FIELD_INADMISSIBLE = "log_feld_unzulaessig"
    LIBRARY_LOG = "bibliothek_log"
    PYTHON_WARNING = "python_warnung"
    # Policy, allgemeine Regeln (request-policy.md §1)
    POLICY_URL = "policy_url"
    POLICY_SCHEMA = "policy_schema"
    POLICY_PORT = "policy_port"
    POLICY_HOST = "policy_host"
    POLICY_METHOD = "policy_methode"
    POLICY_PATH = "policy_pfad"
    POLICY_NO_RULE = "policy_keine_regel"
    POLICY_FORBIDDEN = "policy_verboten"
    PARAMETER_UNKNOWN = "parameter_unbekannt"
    PARAMETER_DUPLICATE = "parameter_doppelt"
    PARAMETER_MISSING = "parameter_fehlt"
    PARAMETER_VALUE = "parameter_wert"
    PARAMETER_CONFLICT = "parameter_konflikt"
    SESSKEY_INADMISSIBLE = "sesskey_unzulaessig"
    LANG_INADMISSIBLE = "lang_unzulaessig"
    BODY_INVALID = "body_ungueltig"
    BATCH_INVALID = "batch_ungueltig"
    HEADER_INADMISSIBLE = "header_unzulaessig"
    # Policy, Bedingungen
    ONLY_AS_REDIRECT = "nur_als_redirect"
    ROLE_MISSING = "rolle_fehlt"
    COURSE_ATTRIBUTION = "kurs_zuordnung"
    A1_MISSING = "a1_fehlt"
    ORIGIN_MISSING = "herkunft_fehlt"
    LOGIN_LIMIT = "login_limit"
    PAUL_SESSION = "paul_sitzung"
    YTDLP_CALL_MISSING = "ytdlp_aufruf_fehlt"
    BLOCKED_D42 = "gesperrt_d42"
    BLOCKED_N27 = "gesperrt_n27"
    BLOCKED_O6 = "gesperrt_o6"
    # Weiterleitungen (request-policy.md §1.6)
    REDIRECT_DESTINATION_REJECTED = "redirect_ziel_abgelehnt"
    REDIRECT_LIMIT = "redirect_limit"
    # Netz
    NET_TIMEOUT = "netz_timeout"
    NET_ERROR = "netz_fehler"
    RESPONSE_TOO_LARGE = "antwort_zu_gross"
    # Ablage
    SUBMISSIONS_PROTECTED = "abgaben_geschuetzt"
    PATH_INVALID = "pfad_ungueltig"
    # Termine (AP C; gemeinsam mit PAUL/Uni-Web)
    ICS_INVALID = "ics_ungueltig"
    MONTH_VIEW_UNKNOWN = "monatsansicht_unbekannt"
    TIMEZONE_UNKNOWN = "zeitzone_unbekannt"
    DATE_UNREADABLE = "datum_unlesbar"
    EVENT_LABEL_UNKNOWN = "termin_label_unbekannt"
    EVENT_TIME_DEVIATION = "termin_zeit_abweichung"
    EVENT_AMBIGUOUS = "termin_mehrdeutig"
    EVENTS_INVENTORY_INVALID = "termine_bestand_ungueltig"
    # PAUL, Uni-Web und Fristen (AP D)
    PAUL_LOGIN_FORM = "paul_login_formular"
    PAUL_LOGIN_CHAIN = "paul_login_kette"
    PAUL_PAGE_UNKNOWN = "paul_seite_unbekannt"
    PAUL_VERSION = "paul_version"
    PAUL_MONTH_MISSING = "paul_monat_fehlt"
    PAUL_DATE_UNKNOWN = "paul_datum_unbekannt"
    PAUL_EXAMS_UNKNOWN = "paul_pruefungen_unbekannt"
    PAUL_EXAM_ID_COLLISION = "paul_pruefung_id_kollision"
    ICS_TIMEZONE = "ics_zeitzone"
    UNIWEB_TABLE_UNKNOWN = "uniweb_tabelle_unbekannt"
    DEADLINES_PAGE_UNKNOWN = "fristen_seite_unbekannt"
    RULES_CHECK = "regeln_pruefen"
    RULES_INVALID = "regeln_ungueltig"
    RULES_MISSING = "regeln_fehlen"
    RULE_REFERENCE_MISSING = "regel_bezug_fehlt"
    SEMESTER_BOUNDARIES_FALLBACK = "semestergrenzen_ersatz"
    # PANDA (AP B)
    LOGIN_FORM_UNKNOWN = "login_formular_unbekannt"
    PASSWORD_EXPIRING = "passwort_laeuft_ab"
    SESSION_LOST = "sitzung_verloren"
    PAGE_UNRECOGNIZED = "seite_unerkannt"
    REPORT_INCOMPLETE = "bericht_unvollstaendig"
    COURSE_UNKNOWN = "kurs_unbekannt"
    COURSE_LIST_INCOMPLETE = "kursliste_unvollstaendig"
    STRUCTURE_DEVIATION = "struktur_abweichung"
    ROLE_TEACHING = "rolle_lehrend"
    ROLE_UNCLEAR = "rolle_unklar"
    GRADE_UNKNOWN = "bewertung_unbekannt"
    SUBMISSION_UNKNOWN = "abgabe_unbekannt"
    ANNOUNCEMENTS_UNKNOWN = "ankuendigungen_unbekannt"
    # Unterprozesse
    DOWNLOAD_INCOMPLETE = "download_unvollstaendig"
    DOWNLOAD_REPLY = "download_antwort"
    VIMP_STRUCTURE = "vimp_struktur"
    YOUTUBE_EXTRACTION = "youtube_extraktion"
    YOUTUBE_NO_FORMAT = "youtube_kein_format"
    YOUTUBE_VERSION = "youtube_version"
    LOCK_MISSING = "sperre_fehlt"
    SUBPROCESS_BLOCKED = "unterprozess_gesperrt"
    FFMPEG_ERROR = "ffmpeg_fehler"
    FFMPEG_TIMEOUT = "ffmpeg_timeout"
    VIDEO_TOO_LARGE = "video_zu_gross"
    SUBPROCESS_REJECTED = "unterprozess_abgelehnt"
    # Zweistufige Medien (Plan Medien-zweistufig §5–§7)
    STORAGE_BLOCKED = "ablage_gesperrt"
    STORAGE_WRITE_ERROR = "ablage_schreibfehler"
    RAW_SOURCE_CHANGED = "rohquelle_geaendert"
    ENCODING_CRASH = "kodierung_absturz"
    JOB_DISCARDED = "auftrag_verworfen"
    JOB_RETRY = "auftrag_wiederholung"
    ENCODING_SERVICE_MISSING = "kodierdienst_fehlt"
    ENCODING_SERVICE_SILENT = "kodierdienst_still"


UNKNOWN = "unbekannt:unbekannt"


def location_of(exc: BaseException) -> str:
    """`modul:funktion` der innersten Stelle des Tracebacks, ohne Text der Ausnahme."""
    tb = exc.__traceback__
    if tb is None:
        return UNKNOWN
    while tb.tb_next is not None:
        tb = tb.tb_next
    return location_of_frame(tb.tb_frame)


def location_of_frame(frame) -> str:
    module_name = frame.f_globals.get("__name__") or "unbekannt"
    return f"{module_name}:{frame.f_code.co_name}"
