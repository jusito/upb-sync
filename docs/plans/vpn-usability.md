# Plan vpn-usability: Gründe statt `certificate_invalid`, PEM und umbrochenes Base64, Logs unter `logs/vpn/`

Status: kleines Fix-Paket 2026-11-10 · Branch `fix/vpn-usability` · Basis `main` 64c1bae
(`pkg/vpn-usability/start`).

## Auftrag

Nutzer (Chat, 2026-11-10, live, nach dem Einschalten des VPN, über den Root): `docker compose logs vpn` zeigt
`[upb-sync-vpn][INFO] vpn_starting`, dann `[upb-sync-vpn][ERROR] vpn_halted reason=certificate_invalid`. Dazu:

- „warum legt vpn die logs nicht auch lokal ab?“
- „soll ich die Datei als base64 encodieren oder den Inhalt der Datei? Eigentlich sollte das mit beidem klarkommen.“

Die Vorlage sagte: die `.p12` aus dem Serviceportal als Base64 in einer Zeile (`base64 -w0 Network_Certificate.p12`),
das Importpasswort mit jedem `$` als `$$`.

Entscheidungen des Root (provisorisch, Annahme des Root), festgehalten als D510–D512:

1. Logs: die festen eigenen Zeilen (`[upb-sync-vpn][…] …`, wertfrei nach D436) auch in eine Datei unter dem Volume
   `logs`, Benennung und Rotation wie bei den übrigen Diensten (D175, D397), nur in `vpn` eingebunden; OpenVPNs
   eigene Ausgabe bleibt nur auf stdout/stderr. D436 entsprechend anpassen.
2. Zertifikat: `VPN_CERTIFICATE` als Base64 (a) einer PKCS#12-Datei (`.p12`/`.pfx`, auch Legacy RC2) oder (b) einer
   PEM-Datei mit Zertifikat und privatem Schlüssel (verschlüsselt mit dem Importpasswort oder unverschlüsselt:
   entscheiden und dokumentieren). Leerraum und Zeilenumbrüche im Wert tolerieren, ebenso die Ausgabe von `base64`
   unter macOS. Rohe Binärdaten passen nicht in die `.env`: dokumentieren, dass der Wert immer das Base64 der Datei
   ist, mit Befehlen für Linux, macOS und Windows PowerShell.
3. Diagnose: statt `certificate_invalid` feste, wertfreie Gründe, z. B. `certificate_not_base64`,
   `certificate_format_unknown`, `certificate_password_wrong`, `certificate_key_missing`, `certificate_expired`.
   `validate-env` meldet dieselben Klassen vor dem Start, ohne Werte. Bei falschem Passwort die `$$`-Regel nennen
   (operations.md, Fehlerbehebung).

Abnahmekriterien (Root): Test zuerst (rot, dann grün) für Skripte und `validate-env`; Docker-Abnahme im Wegwerfklon
mit Testzertifikaten für jede Eingabeform (p12 Legacy, p12 modern, PEM, Base64 mit Umbrüchen, falsches Passwort,
Müll), die Gründe in `docker compose logs vpn` und in der Logdatei, kein Wert in Logs. Spec §6.2,
`docs/operations.md` (VPN, Fehlerbehebung), Kommentar in `template.env` (kurz), dieser Plan. Volle Suite,
`check-contracts`, `rename_to_english.py check`, `generate_locations.py --check`, shellcheck, `git diff --check`.

## Befund

- `start_vpn.sh` prüfte vor jeder Runde nur zwei Exit-Status: `openssl pkcs12 -legacy … -nokeys -clcerts` (sonst
  `certificate_invalid`) und `x509 -checkend 0` (sonst `certificate_expired`). Jeder andere Fehler — falsches
  Passwort, keine `.p12`, abgeschnittener Wert, fehlender Schlüssel — hieß gleich. Die Ursache beim Nutzer ist aus
  der Zeile nicht ablesbar; `validate-env` hatte den Wert angenommen (Standard-Base64, erstes Byte `0x30`).
- Probe (2026-11-10, `/tmp`, `docker compose config`): Steht ein umbrochener Wert ohne Quotes in der `.env`, behält
  Compose still nur die erste Zeile, ohne Fehler. Die erste Zeile von `base64` (GNU, 76 Zeichen) ist gültiges Base64
  und beginnt mit `0x30`, bestand also `validate-env` und endete in `certificate_invalid`. In Doublequotes liest
  Compose den Wert mit Zeilenumbrüchen. Das ist eine plausible Ursache, aber nicht belegt; ebenso ein einzelnes `$`
  im Passwort oder eine DER-`.cer` statt der `.p12`. Die neuen Gründe unterscheiden genau diese Fälle.
- Probe im Alpine-Image (openssl 3.5.9): Gleiche Datei für `-passin` und `-passout` liest für `-passout` die zweite
  Zeile; eine leere Passwortdatei bricht mit „Error reading password from BIO“ ab; `openssl pkcs12 -export` wählt
  aus mehreren Zertifikaten das zum Schlüssel und scheitert mit „No cert … matches private key“. busybox `base64 -d`
  liest Zeilenumbrüche und Leerzeichen.
- Logs: `vpn` läuft als root ohne `DAC_OVERRIDE` (D433) und darf in das `logs/` von `SYNC_UID` (0750) nicht
  schreiben; deshalb ein One-shot als Dienstnutzer und eine Zusatzgruppe (D510 (3)).

## Fix

1. **Gründe (D512):** `start_vpn.sh` schreibt das Passwort mit Builtins, das Zertifikat über `tr -d '[:space:]'`
   (stdin) nach `/run/vpn`, entfernt beide aus der Umgebung und bereitet einmal vor: Alphabet und `base64 -d`
   (`certificate_not_base64`), Form aus den ersten Bytes mit `od` (`pkcs12`: DER-Folge mit Version 3;
   `certificate_truncated`: kürzer als der Kopf; `pem`: mit Zertifikat; sonst `certificate_format_unknown`), dann je
   Form Passwort (`certificate_password_wrong`, leer: `credentials_missing`) und Schlüssel
   (`certificate_key_missing`). Vor jeder Runde wie bisher Öffnen und Ablauf (`certificate_expired`).
2. **Eingabeformen (D511):** Eine PEM-Datei wird mit `openssl pkcs12 -export` zur `.p12` mit frischem Passwort
   (`openssl rand -hex 32`); OpenVPN bekommt immer `--pkcs12` und `--askpass`. Ein unverschlüsselter PEM-Schlüssel
   braucht kein Passwort.
3. **validate-env (D512 (2), (3)):** neues Modul `upb_sync_core.vpn_certificate` (nur Standardbibliothek): dieselbe
   Formerkennung, PEM-Blöcke, MAC einer `.p12` nach RFC 7292 (PKCS#12-Schlüsselableitung, HMAC; UTF-16 und Byte je
   Zeichen wie OpenSSL). `env_checks` nennt die Klasse am Ende der Regel in Klammern. Nicht geprüft: Ablauf,
   Schlüssel in einer `.p12`, Passwort eines PEM-Schlüssels, Zugehörigkeit von Zertifikat und Schlüssel.
4. **Logs (D510):** `log_vpn_event.sh` schreibt jede eigene Zeile auf stderr und nach
   `logs/vpn/console-<JJJJ-MM-TT>.log` (4 MiB, `vpn_log_truncated`, 14 Tage, 0640, keine Symlinks, nur feste Wörter);
   `prepare_vpn_logs.sh` im One-shot `vpn-init` legt `logs/vpn/` als `SYNC_UID` mit 2770 an; `vpn` erhält das Volume
   `logs` und `group_add: [SYNC_GID]`. `docs/examples/compose.vpn.override.yaml` bindet die Hostlogs in beide.
5. **Doku:** spec §6.2, `docs/operations.md` (Uni-VPN, Logs, Fehlerbehebung je Grund), `template.env`, D510–D512,
   Verweise in D434–D436 und im Live-Check-Hinweis von Plan vpn §9.

## Abschluss

- **Auftrag:** siehe oben (Nutzerzitate und Root-Entscheidungen 2026-11-10).
- **Basis-Commit:** 64c1bae (`main`, `pkg/vpn-usability/start`).
- **Rot/Grün:** ausstehend (wird mit den Prüfungen eingetragen).
- **Docker-Abnahme:** ausstehend.
- **Review-Runden:** ausstehend.
- **Nutzerentscheidungen:** keine neuen; D510–D512 sind Annahmen des Root bzw. des Umsetzers, nachträglich zu
  bestätigen.
