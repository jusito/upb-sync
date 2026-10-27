Die PANDA-ICS-Fixture übernimmt Zeitwerte und Kalenderkopf aus dem bereits
redigierten Kalenderexport. IDs, Titel und Beschreibungen sind synthetisch;
öffentliche Kurs-Kurznamen bleiben erhalten. Die CRLF-Zeilen und eine gefaltete
Beschreibung prüfen den Leser.

`panda_monate_batch.json` ist eine rekonstruierte Moodle-4.5-Exporterstruktur,
keine beobachtete AJAX-Antwort. Sie liefert zwei P11-Batch-Antworten für Oktober
und November 2026. Die Event-IDs passen zur ICS-Fixture; zusätzliche Ereignisse
prüfen Quiz-Öffnungen, allgemeine Termine und Overrides. Ein Live-Abgleich der
Struktur bleibt Aufgabe von AP F.

`aktivitaetsdaten.json` verwendet bekannte Labelvarianten mit erfundenen
Aktivitätsnamen, Zeiten und IDs. Cut-off und englische Varianten sind
synthetische Ergänzungen. Sommerzeit, Ganztag und Bestände sind vollständig
synthetisch; `bestand_ungueltig.json` und `bestand_kein_json.json` sind bewusst
ungültige Eingaben.

Erzeugung und Prüfung: ignoriertes Skript
`.local/agents/scratch/termine_fixtures.py` im Hauptcheckout, ausschließlich
gegen die redigierte Kopie. Numerische Kurs-/Aktivitätszuordnungen für AP B
stehen dort in `fixture-ids.json` (`kurse` und `cmids`).
