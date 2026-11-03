"""Fester Fehlerkatalog und Code-Stelle (`ort`) für Log und State.

Fehler gehen nur als Code aus diesem Katalog und als `ort` = `modul:funktion`
in Ausgaben, nie als Freitext oder `str(exc)` (spec.md §7.1).
"""

from enum import StrEnum


class Fehler(StrEnum):
    # Lauf und Aufruf
    ZUGANG_FEHLT = "zugang_fehlt"
    UNGUELTIGER_AUFRUF = "ungueltiger_aufruf"
    NICHT_UMGESETZT = "nicht_umgesetzt"
    INTERNER_FEHLER = "interner_fehler"
    VERZEICHNIS_FEHLT = "verzeichnis_fehlt"
    VERZEICHNIS_NICHT_BESCHREIBBAR = "verzeichnis_nicht_beschreibbar"
    VERZEICHNIS_NICHT_LESBAR = "verzeichnis_nicht_lesbar"
    LAUF_ABGEBROCHEN = "lauf_abgebrochen"
    LOGIN_FEHLGESCHLAGEN = "login_fehlgeschlagen"
    PASSWORT_ABGELAUFEN = "passwort_abgelaufen"
    FORUM_PRAEFERENZ = "forum_praeferenz"
    # Log und Secrets
    SECRET_GEFILTERT = "secret_gefiltert"
    SECRET_IN_AUSGABE = "secret_in_ausgabe"
    SECRET_ZU_KURZ = "secret_zu_kurz"
    LOG_FELD_UNZULAESSIG = "log_feld_unzulaessig"
    BIBLIOTHEK_LOG = "bibliothek_log"
    PYTHON_WARNUNG = "python_warnung"
    # Policy, allgemeine Regeln (request-policy.md §1)
    POLICY_URL = "policy_url"
    POLICY_SCHEMA = "policy_schema"
    POLICY_PORT = "policy_port"
    POLICY_HOST = "policy_host"
    POLICY_METHODE = "policy_methode"
    POLICY_PFAD = "policy_pfad"
    POLICY_KEINE_REGEL = "policy_keine_regel"
    POLICY_VERBOTEN = "policy_verboten"
    PARAMETER_UNBEKANNT = "parameter_unbekannt"
    PARAMETER_DOPPELT = "parameter_doppelt"
    PARAMETER_FEHLT = "parameter_fehlt"
    PARAMETER_WERT = "parameter_wert"
    PARAMETER_KONFLIKT = "parameter_konflikt"
    SESSKEY_UNZULAESSIG = "sesskey_unzulaessig"
    LANG_UNZULAESSIG = "lang_unzulaessig"
    BODY_UNGUELTIG = "body_ungueltig"
    BATCH_UNGUELTIG = "batch_ungueltig"
    HEADER_UNZULAESSIG = "header_unzulaessig"
    # Policy, Bedingungen
    NUR_ALS_REDIRECT = "nur_als_redirect"
    ROLLE_FEHLT = "rolle_fehlt"
    KURS_ZUORDNUNG = "kurs_zuordnung"
    A1_FEHLT = "a1_fehlt"
    HERKUNFT_FEHLT = "herkunft_fehlt"
    LOGIN_LIMIT = "login_limit"
    PAUL_SITZUNG = "paul_sitzung"
    YTDLP_AUFRUF_FEHLT = "ytdlp_aufruf_fehlt"
    GESPERRT_D42 = "gesperrt_d42"
    GESPERRT_N27 = "gesperrt_n27"
    GESPERRT_O6 = "gesperrt_o6"
    # Weiterleitungen (request-policy.md §1.6)
    REDIRECT_ZIEL_ABGELEHNT = "redirect_ziel_abgelehnt"
    REDIRECT_LIMIT = "redirect_limit"
    # Netz
    NETZ_TIMEOUT = "netz_timeout"
    NETZ_FEHLER = "netz_fehler"
    ANTWORT_ZU_GROSS = "antwort_zu_gross"
    # Ablage
    ABGABEN_GESCHUETZT = "abgaben_geschuetzt"
    PFAD_UNGUELTIG = "pfad_ungueltig"
    # Termine (AP C; gemeinsam mit PAUL/Uni-Web)
    ICS_UNGUELTIG = "ics_ungueltig"
    MONATSANSICHT_UNBEKANNT = "monatsansicht_unbekannt"
    ZEITZONE_UNBEKANNT = "zeitzone_unbekannt"
    DATUM_UNLESBAR = "datum_unlesbar"
    TERMIN_LABEL_UNBEKANNT = "termin_label_unbekannt"
    TERMIN_ZEIT_ABWEICHUNG = "termin_zeit_abweichung"
    TERMIN_MEHRDEUTIG = "termin_mehrdeutig"
    TERMINE_BESTAND_UNGUELTIG = "termine_bestand_ungueltig"
    # PAUL, Uni-Web und Fristen (AP D)
    PAUL_LOGIN_FORMULAR = "paul_login_formular"
    PAUL_LOGIN_KETTE = "paul_login_kette"
    PAUL_SEITE_UNBEKANNT = "paul_seite_unbekannt"
    PAUL_VERSION = "paul_version"
    PAUL_MONAT_FEHLT = "paul_monat_fehlt"
    PAUL_DATUM_UNBEKANNT = "paul_datum_unbekannt"
    PAUL_PRUEFUNGEN_UNBEKANNT = "paul_pruefungen_unbekannt"
    PAUL_PRUEFUNG_ID_KOLLISION = "paul_pruefung_id_kollision"
    ICS_ZEITZONE = "ics_zeitzone"
    UNIWEB_TABELLE_UNBEKANNT = "uniweb_tabelle_unbekannt"
    FRISTEN_SEITE_UNBEKANNT = "fristen_seite_unbekannt"
    REGELN_PRUEFEN = "regeln_pruefen"
    REGELN_UNGUELTIG = "regeln_ungueltig"
    REGELN_FEHLEN = "regeln_fehlen"
    REGEL_BEZUG_FEHLT = "regel_bezug_fehlt"
    SEMESTERGRENZEN_ERSATZ = "semestergrenzen_ersatz"
    # PANDA (AP B)
    LOGIN_FORMULAR_UNBEKANNT = "login_formular_unbekannt"
    PASSWORT_LAEUFT_AB = "passwort_laeuft_ab"
    SITZUNG_VERLOREN = "sitzung_verloren"
    SEITE_UNERKANNT = "seite_unerkannt"
    BERICHT_UNVOLLSTAENDIG = "bericht_unvollstaendig"
    KURS_UNBEKANNT = "kurs_unbekannt"
    KURSLISTE_UNVOLLSTAENDIG = "kursliste_unvollstaendig"
    STRUKTUR_ABWEICHUNG = "struktur_abweichung"
    ROLLE_LEHREND = "rolle_lehrend"
    ROLLE_UNKLAR = "rolle_unklar"
    BEWERTUNG_UNBEKANNT = "bewertung_unbekannt"
    ABGABE_UNBEKANNT = "abgabe_unbekannt"
    ANKUENDIGUNGEN_UNBEKANNT = "ankuendigungen_unbekannt"
    # Unterprozesse
    DOWNLOAD_UNVOLLSTAENDIG = "download_unvollstaendig"
    DOWNLOAD_ANTWORT = "download_antwort"
    VIMP_STRUKTUR = "vimp_struktur"
    YOUTUBE_EXTRAKTION = "youtube_extraktion"
    YOUTUBE_KEIN_FORMAT = "youtube_kein_format"
    YOUTUBE_VERSION = "youtube_version"
    SPERRE_FEHLT = "sperre_fehlt"
    UNTERPROZESS_GESPERRT = "unterprozess_gesperrt"
    FFMPEG_FEHLER = "ffmpeg_fehler"
    FFMPEG_TIMEOUT = "ffmpeg_timeout"
    VIDEO_ZU_GROSS = "video_zu_gross"
    UNTERPROZESS_ABGELEHNT = "unterprozess_abgelehnt"
    # Zweistufige Medien (Plan Medien-zweistufig §5–§7)
    ABLAGE_GESPERRT = "ablage_gesperrt"
    ABLAGE_SCHREIBFEHLER = "ablage_schreibfehler"
    ROHQUELLE_GEAENDERT = "rohquelle_geaendert"
    KODIERUNG_ABSTURZ = "kodierung_absturz"
    AUFTRAG_VERWORFEN = "auftrag_verworfen"
    AUFTRAG_WIEDERHOLUNG = "auftrag_wiederholung"
    KODIERDIENST_FEHLT = "kodierdienst_fehlt"
    KODIERDIENST_STILL = "kodierdienst_still"


UNBEKANNT = "unbekannt:unbekannt"


def ort_von(exc: BaseException) -> str:
    """`modul:funktion` der innersten Stelle des Tracebacks, ohne Text der Ausnahme."""
    tb = exc.__traceback__
    if tb is None:
        return UNBEKANNT
    while tb.tb_next is not None:
        tb = tb.tb_next
    return ort_von_frame(tb.tb_frame)


def ort_von_frame(frame) -> str:
    modul = frame.f_globals.get("__name__") or "unbekannt"
    return f"{modul}:{frame.f_code.co_name}"
