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

1. **Gründe (D512):** `start_vpn.sh` schreibt als Erstes, vor jedem Kindprozess, Passwort und Zertifikat nur mit
   Builtins nach `/run/vpn`, entfernt beide aus der Umgebung (VU-R3) und bereitet einmal vor: `tr -d '[:space:]'` aus
   der Datei, Alphabet und `base64 -d`
   (`certificate_not_base64`), Form aus den ersten Bytes mit `od` (`pkcs12`: DER-Folge mit Version 3;
   `certificate_truncated`: kürzer als der Kopf; `pem`: mit Zertifikat; sonst `certificate_format_unknown`), dann je
   Form Passwort (`certificate_password_wrong`, leer: `credentials_missing`) und Schlüssel
   (`certificate_key_missing`). Vor jeder Runde wie bisher Öffnen und Ablauf (`certificate_expired`).
2. **Eingabeformen (D511):** Eine PEM-Datei wird mit `openssl pkcs12 -export` zur `.p12` mit frischem Passwort
   (`openssl rand -hex 32`); OpenVPN bekommt immer `--pkcs12` und `--askpass`. Ein unverschlüsselter PEM-Schlüssel
   braucht kein Passwort.
3. **validate-env (D512 (2), (3)):** neues Modul `upb_sync_core.vpn_certificate` (nur Standardbibliothek): dieselbe
   Formerkennung, PEM-Blöcke, MAC einer `.p12` nach RFC 7292 (PKCS#12-Schlüsselableitung, HMAC; UTF-16 und Byte je
   Zeichen wie OpenSSL), nur aus einer Struktur nach RFC 7292 mit höchstens 1 000 000 MAC-Iterationen, sonst keine
   Aussage (VU-R1, VU-R2). `env_checks` nennt die Klasse am Ende der Regel in Klammern. Nicht geprüft: Ablauf,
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
- **Rot/Grün** (Tests zuerst, rot gegen den Code der Basis):
  - `packages/core/tests/test_env_checks.py`: 68 failed, 241 passed → grün.
  - `services/util/tests/test_validate_env.py`: 7 failed, 27 passed → grün (beide zusammen 343 passed).
  - `tests/test_vpn_scripts.py`: 3 failed, 2 passed, 99 errors (fehlende Skripte, `Box` kopiert vier) → 104 passed;
    das Stub-`openssl` protokolliert und ruft dann das echte `openssl` mit der Test-PKI aus
    `tests/helpers/vpn_certificates.py` auf. Ein Befund auf dem Weg: die Vorbereitung lief zuerst vor `unset`, die
    Werte standen in der Umgebung von `openssl` (Test VPN6 rot), behoben.
  - `tests/test_compose_contract.py`, `tests/test_build_contract.py`: 7 failed, 49 passed → 56 passed.
  - `tests/test_template_env.py`: neue Zusicherungen grün nach der Vorlage; `test_compose_changes_are_found_oc7`
    nimmt die VPN-Datei mit auf (sie nutzt jetzt `SYNC_UID`).
- **Docker-Abnahme** (`services/vpn/acceptance/acceptance.py --repo /workspace/panda --start pkg/vpn/start`,
  Wegwerfklon unter `/tmp`, Projekt `upbvpnaccept<hex>`, Test-PKI im Wegwerf-Container, ohne Uni-Kontakt):
  - Lauf 1 auf 0f05ecf: 55/58. R9 scheiterte, weil `r9.yaml` das Image von `vpn-init` nicht ersetzte; A13, weil A14
    `vpn` allein entfernte und `sync` im alten Namespace ließ (P4). Beides im Harness behoben (eb25a4b, 89de1cf).
  - Lauf 2 auf 89de1cf: 57/58, Aufräumen 0 Reste. A14 alle zwölf Formen: p12 Legacy, p12 modern, PEM unverschlüsselt
    ohne Passwort, PEM verschlüsselt und Base64 mit Umbrüchen in Doublequotes verbinden (`vpn_connected routes=1`);
    p12 mit falschem Passwort, PEM mit falschem Passwort, kein Base64, Base64 von Müll, nur die erste Zeile,
    abgelaufen und PEM ohne Schlüssel halten mit `certificate_password_wrong`, `certificate_password_wrong`,
    `certificate_not_base64`, `certificate_format_unknown`, `certificate_truncated`, `certificate_expired`,
    `certificate_key_missing`; jede Zeile in `docker compose logs vpn` und in `logs/vpn/console-<datum>.log`;
    `validate-env` meldet dieselbe Klasse (Exit 4) außer bei PEM-Passwort und Ablauf (Exit 0, D512 (3)). Kein
    Passwort, kein Stück eines Zertifikatswerts und kein `PRIVATE KEY`/`BEGIN CERTIFICATE` in den Compose-Logs und
    unter `logs/vpn`. A15: `logs/vpn` 2770 `1000:1000`, Dateien 640 `0:1000`. A9 (kein Wert unter `logs/`) grün.
  - A0 scheitert in beiden Läufen unabhängig von diesem Paket: Es vergleicht die Konfiguration ohne `COMPOSE_FILE`
    mit `pkg/vpn/start`, und `main` weicht davon seit D500 ab (`PANDA_COURSE` in `sync` und `validate-env`). Probe in
    `/tmp`: die Konfiguration ohne `COMPOSE_FILE` ist auf 0f05ecf gleich der von `main` 64c1bae.
- **Prüfungen** auf 89de1cf (venv im `PATH`, `PYTHONPATH` auf die Quellen dieses Worktrees, weil die `.pth` der venv
  auf den Hauptcheckout zeigen): Suite `PYTHONDONTWRITEBYTECODE=1 python -m pytest -q -p no:cacheprovider`:
  5829 passed (18 min 48 s). `rename_to_english.py check` 0 (26 neue englische Wörter eingetragen),
  `check-contracts` 0, `generate_locations.py --check` 0 (mit `--write` neu erzeugt), `shellcheck` der Skripte und
  des Harness 0, `git diff --check main...HEAD` leer. `docker compose config` im `/tmp`-Klon: mit
  `compose.vpn.override.yaml` binden `vpn-init` und `vpn` `.local/export/logs`, `vpn` mit `group_add` `1000`.
- **Review-Runden:**
  - Runde 1 (Codex, Code auf 921437e): Urteil freigabefähig, drei Befunde medium, alle behoben in 8ea001b (Tests
    zuerst, rot gegen 921437e):
    - VU-R1 [medium] `vpn_certificate.py`: die MAC-Iterationszahl kam ohne Obergrenze aus der Datei (2^64 aus einem
      kleinen ASN.1-Wert hielt `validate-env` und damit das ganze Projekt praktisch ewig auf). Behoben:
      `MAX_MAC_ITERATIONS = 1 000 000` (OpenSSL schreibt 2048, Java `keytool` 10 000, vor JDK 12 100 000; etwa 0,6 s
      je Versuch in Python); darüber keine Aussage, `vpn` entscheidet mit openssl. Gleiche Kodierung für ASCII wird
      nur einmal versucht. Tests: 2^64, 2^31, 1 000 001 (je unter 5 s ohne Befund) und echte `.p12` mit
      `-iter 1000000` (falsches Passwort erkannt) und `-iter 1000001` (keine Aussage).
    - VU-R2 [medium] `vpn_certificate.py`: ungeprüfte Indexzugriffe; leere MacData endete in `IndexError` statt einer
      Meldung. Behoben: `_mac` liest PFX, ContentInfo, MacData, DigestInfo und AlgorithmIdentifier mit festen Tags und
      Elementzahlen (`_fields`); jede andere Struktur ist keine Aussage (`password_opens` gibt None). Abweichung vom
      Vorschlag `certificate_format_unknown`: D512 (1) bestimmt die Form aus den ersten Bytes wie `start_vpn.sh`;
      ein strengeres Urteil allein in `validate-env` nannte eine andere Klasse als `vpn` (das für dieselbe Datei
      `certificate_password_wrong` meldet). Tests: 17 kaputte Unterstrukturen, Fuzz über jede Kürzung der Datei, ihres
      Inhalts und der MacData unter richtiger äußerer Länge sowie jedes MacData-Byte auf 0x00/0xff (keine Ausnahme,
      nur feste Regeln, keine Ausgabe), dazu `validate-env` mit leerer MacData (Exit 0 statt `IndexError`).
    - VU-R3 [medium] `start_vpn.sh`: der Log-Helfer (`vpn_starting`, auch `vpn_invalid_call` beim Parsen der
      Argumente) und `tr` liefen vor `unset` und erbten beide Werte. Behoben: Schreiben nur mit Builtins und `unset`
      als Erstes vor dem Parsen, `tr` liest danach die Datei; ein ungültiger Aufruf entfernt die geschriebenen
      Dateien. Test: Spion vor jedem Programm aus `/usr/bin` und `/bin` und vor dem Log-Helfer (p12, PEM, Halt,
      ungültiger Aufruf); rot mit `log_vpn_event.sh`, `date`, `tr` in der Umgebung mit Werten.
  - Rot/Grün Runde 1: `test_env_checks.py -k vu_r` 14 failed, 1 error, 9 passed → grün;
    `test_validate_env.py -k vu_r2` 1 failed (`IndexError`) → grün; `test_vpn_scripts.py -k vu_r3` 4 failed → grün.
  - Prüfungen auf 8ea001b: Suite 5858 passed (19 min 9 s); `rename_to_english.py check` 0 (sieben englische Wörter
    eingetragen, Testhelfer `_der` heißt `_encoded`), `check-contracts` 0, `generate_locations.py --check` 0 (neu
    erzeugt), `shellcheck` 0, `git diff --check main...HEAD` leer.
  - Docker-Abnahme (start_vpn.sh geändert: Reihenfolge von Schreiben, `unset` und `tr`): voller Lauf
    `acceptance.py --repo /workspace/panda --commit 8ea001b --start pkg/vpn/start`, 57/58 in 620 s, Aufräumen 0 Reste;
    A1, A9 (kein Wert in Logs, `/proc/*/cmdline`, Umgebung von `openvpn`; `/run/vpn` 0600), alle zwölf Formen von
    A14 und A15 grün; A0 scheitert wie in Lauf 1 und 2 unabhängig von diesem Paket (D500).
  - Runde 2 (Codex, auf 4ba1566 nach Integration von `main` 9e7d750): VU-R1 bis VU-R3 geschlossen, Behandlung von VU-R2
    („keine Aussage“) akzeptiert, keine neuen Befunde, freigabefähig.
- **Nutzerentscheidungen:** keine neuen; D510–D512 sind Annahmen des Root bzw. des Umsetzers, nachträglich zu
  bestätigen.
