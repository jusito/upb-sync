"""PANDA lesen, vollständige Kurse schreiben und gemergte C/E-Verträge bedienen."""

from dataclasses import replace
from datetime import UTC, date, datetime
from collections import Counter

from panda_sync.ablage import state as zustand
from panda_sync.ablage.ablage import PfadUngueltig, SecretInAusgabe
from panda_sync.ausgabe.fehler import Fehler
from panda_sync.lauf import Bereich, Zustand
from panda_sync.medien import sync as medien
from panda_sync.netz.antwort import AntwortZuGross, NetzFehler
from panda_sync.netz.kontext import Rolle
from panda_sync.quellen.panda.aktivitaeten import lese_aktivitaet
from panda_sync.quellen.panda.ankuendigungen import lese_forum
from panda_sync.quellen.panda.kursliste import lese_kurse
from panda_sync.quellen.panda.rolle import pruefe_rolle
from panda_sync.quellen.panda.schreiben import pfade_fuer, schreibe_kurs
from panda_sync.quellen.panda.seiten import PandaFehler, datumszeilen
from panda_sync.quellen.panda.semester import zuordnung
from panda_sync.quellen.panda.sitzung import NETZFEHLER, Sitzung
from panda_sync.quellen.panda.struktur import pruefe_kursseite, struktur_von
from panda_sync.termine import monate_zu_lesen
from panda_sync.termine import panda as termine
from panda_sync.termine.panda import KursTermineRoh, PandaTermineRoh, PandaZiele, Seite
from panda_sync.termine.semester import semester_von

_ERWARTET = (PandaFehler, *NETZFEHLER, OSError, SecretInAusgabe, PfadUngueltig)


def _fehler(exc):
    if hasattr(exc, 'fehler'):
        return exc.fehler
    if isinstance(exc, NetzFehler):
        return Fehler.NETZ_TIMEOUT if exc.art == 'timeout' else Fehler.NETZ_FEHLER
    if isinstance(exc, AntwortZuGross):
        return Fehler.ANTWORT_ZU_GROSS
    if isinstance(exc, SecretInAusgabe):
        return Fehler.SECRET_IN_AUSGABE
    if isinstance(exc, PfadUngueltig):
        return Fehler.PFAD_UNGUELTIG
    return Fehler.INTERNER_FEHLER


def _bereich(name, fehler=None):
    return Bereich(name, Zustand.UNVOLLSTAENDIG if fehler else Zustand.VOLLSTAENDIG, fehler)


class PandaQuelle:
    name = "panda"
    braucht_zugang = True

    def __init__(self, *, kurs_optionen=None, grenzen=(), jetzt=None, kurs=None):
        self.kurs = kurs
        self.kurs_optionen = kurs_optionen or {}
        self.grenzen = tuple(grenzen)
        self.jetzt = jetzt
        self.bestaetigte_dateien = {}

    def synchronisiere(self, umgebung):
        u = umgebung
        jetzt = self.jetzt or datetime.now(UTC)
        s = Sitzung(u)
        self.bestaetigte_dateien = {}
        self._roh = {}
        try:
            s.login()
        except _ERWARTET as exc:
            code = _fehler(exc)
            u.kontext.abbrechen(code)
            u.log.ereignis(stufe='fehler', quelle='panda', fehler=code)
            return [_bereich('panda:kursliste', code)]
        state = zustand.lade(u.ablage)
        try:
            kursliste = lese_kurse(s)
        except _ERWARTET as exc:
            code = _fehler(exc)
            u.log.ereignis(stufe='fehler', quelle='panda', fehler=code)
            return [_bereich('panda:kursliste', code)]
        bereiche = [_bereich('panda:kursliste', None if kursliste.vollstaendig else Fehler.KURSLISTE_UNVOLLSTAENDIG)]
        ziele = {}
        haeufigkeit = Counter(k.shortname for k in kursliste.kurse)
        # C muss auch ausgeschlossene Kurse erkennen, um deren ICS-Termine zu verwerfen.
        kurznamen = {k.shortname:k.id for k in kursliste.kurse if haeufigkeit[k.shortname] == 1}
        kurse = kursliste.kurse
        if self.kurs is not None:
            if not kursliste.vollstaendig:
                return bereiche
            kurse = tuple(k for k in kurse if k.id == self.kurs)
            if not kurse:
                return [*bereiche, _bereich('panda:kursauswahl', Fehler.KURS_UNBEKANNT)]
        for kurs in kurse:
            if u.kontext.abgebrochen is not None:
                bereiche.append(_bereich(f'panda:kurs:{kurs.id}', u.kontext.abgebrochen))
                continue
            try:
                pfad, neue = self._kurs(s, kurs, state, jetzt)
                bereiche.extend(neue)
                if pfad is not None:
                    ziele[kurs.id] = pfad
            except _ERWARTET as exc:
                code = _fehler(exc)
                if kurs.id in self._roh:
                    self._roh[kurs.id] = replace(self._roh[kurs.id], vollstaendig=False)
                u.log.ereignis(stufe='fehler', quelle='panda', fehler=code, ids=[kurs.id])
                bereiche.extend(_bereich(f'panda:{teil}:{kurs.id}', code) for teil in ('kurs', 'bewertungen', 'ankuendigungen'))
            if not u.dry_run:
                # E persistiert seinen eigenen Dateistand; dessen Änderungen nicht überschreiben.
                aktuell = zustand.lade(u.ablage)
                aktuell.kurse.update(state.kurse)
                state = aktuell
        ics, monate = self._kalender(s, state, jetzt)
        # Der letzte Netzabruf (auch Kalender) liegt vor der teuren Kodierung.
        kodiert = medien.kodiere_ausstehende(u)
        for kurs, result in kodiert.items():
            self.bestaetigte_dateien.setdefault(kurs, set()).update(result.dateien)
            if not result.vollstaendig:
                code = next(iter(result.fehler), Fehler.FFMPEG_FEHLER)
                bereiche = [replace(b, zustand=Zustand.UNVOLLSTAENDIG, fehler=code)
                            if b.name == f'panda:kurs:{kurs}' else b for b in bereiche]
        roh = PandaTermineRoh(ics, jetzt, monate, jetzt, tuple(self._roh.values()))
        plan = termine.bereite_panda_vor(u, roh, PandaZiele(ziele, kurznamen, self.grenzen), jetzt=jetzt)
        if self.kurs is not None:
            # Verwarfene fremde Kurstermine sind beim späteren Gesamtlauf noch ungelesen.
            plan = replace(plan, abrufe={k:v for k,v in plan.abrufe.items() if k != 'panda-monatsansicht'})
        aktuell = zustand.lade(u.ablage) if not u.dry_run else state
        aktuell.kurse.update(state.kurse)
        bereiche.extend(termine.schreibe_panda(u, plan, aktuell, vollstaendig=plan.vollstaendig, loeschen=frozenset()))
        if not u.dry_run:
            zustand.speichere(u.ablage, aktuell)
        return bereiche

    def _kurs(self, s, kurs, state, jetzt):
        u = s.u
        semester = zuordnung(kurs, self.kurs_optionen.get(kurs.id), grenzen=self.grenzen)
        eintrag = {**state.kurse.get(str(kurs.id), {}), 'semester':semester, 'shortname':kurs.shortname,
                   'inprogress':kurs.inprogress, 'rolle':Rolle.UNKLAR.value}
        state.kurse[str(kurs.id)] = eintrag
        (raw,) = s.ajax([('core_courseformat_get_state', {'courseid':kurs.id})])
        struktur = struktur_von(raw, kurs.id)
        rolle = pruefe_rolle(s, struktur)
        eintrag['rolle'] = rolle.rolle.value
        if rolle.rolle != Rolle.STUDIEREND:
            code = Fehler.ROLLE_LEHREND if rolle.rolle == Rolle.LEHREND else Fehler.ROLLE_UNKLAR
            u.log.ereignis(stufe='info' if rolle.rolle == Rolle.LEHREND else 'warnung', quelle='panda',
                          schritt='kurs_uebersprungen', fehler=code, ids=[kurs.id])
            return None, [] if rolle.rolle == Rolle.LEHREND else [_bereich(f'panda:kurs:{kurs.id}', code)]
        self._roh[kurs.id] = KursTermineRoh(kurs.id, False, frozenset(), frozenset(), s.profilzeitzone, (), jetzt)
        seite = s.seite(f'/course/view.php?id={kurs.id}', 'kurs', kurs=kurs.id)
        if seite.select_one('form.editmode-switch-form'):
            u.kontext.setze_rolle(kurs.id, Rolle.LEHREND)
            eintrag['rolle'] = Rolle.LEHREND.value
            self._roh.pop(kurs.id)
            u.log.ereignis(stufe='info', quelle='panda', schritt='kurs_uebersprungen', fehler=Fehler.ROLLE_LEHREND, ids=[kurs.id])
            return None, []
        pruefe_kursseite(struktur, seite)
        daten = tuple(d for a in struktur.aktivitaeten for d in datumszeilen(
            seite.select_one(f'#module-{a.id}'), a.id, a.module, a.name, Seite.KURS))
        self._roh[kurs.id] = replace(self._roh[kurs.id], cmids=struktur.cmids, daten=daten)
        ziele = pfade_fuer(u.ablage, kurs, semester, struktur)
        seiten, ankuendigungen = {}, []
        for a in struktur.aktivitaeten:
            if a.module == 'label':
                continue
            if a.module == 'forum':
                ankuendigungen.extend(lese_forum(s, kurs.id, a.id, ziele.kurs))
                continue
            if a.module == 'assign':
                if a.id not in rolle.a1:
                    continue
                u.kontext.setze_a1(a.id)
            result = lese_aktivitaet(s, a, kurs.id, ziele.aktivitaeten[a.id])
            seiten[a.id] = result
            if result.aufgabenseite:
                alt = self._roh[kurs.id]
                self._roh[kurs.id] = replace(alt, aufgabenseiten=alt.aufgabenseiten|{a.id}, daten=alt.daten+result.daten)
        self._roh[kurs.id] = replace(self._roh[kurs.id], vollstaendig=True)
        links = schreibe_kurs(u, kurs, semester, struktur, ziele, seite, seiten,
                             rolle.bewertungen, tuple(ankuendigungen), state)
        eintrag['pfad'] = str(ziele.kurs.relative_to(u.ablage.wurzel))
        if not u.dry_run:
            zustand.speichere(u.ablage, state)
        result = medien.verarbeite(links, u)
        self.bestaetigte_dateien[kurs.id] = set(result.dateien)
        u.log.ereignis(stufe='info', quelle='panda', kennzahl='aktivitaeten', wert=len(struktur.aktivitaeten), ids=[kurs.id])
        code = None if result.vollstaendig else next(iter(result.fehler), Fehler.DOWNLOAD_UNVOLLSTAENDIG)
        return ziele.kurs, [_bereich(f'panda:kurs:{kurs.id}', code), _bereich(f'panda:bewertungen:{kurs.id}'),
                            _bereich(f'panda:ankuendigungen:{kurs.id}')]

    def _kalender(self, s, state, jetzt):
        ics, monate = None, None
        if s.u.kontext.abgebrochen is not None:
            return ics, monate
        try:
            ics = s.kalender_ics()
        except _ERWARTET as exc:
            s.u.log.ereignis(stufe='fehler', quelle='panda', fehler=_fehler(exc))
        if s.u.kontext.abgebrochen is not None:
            return ics, monate
        try:
            letzter = state.abrufe.get('panda-monatsansicht', {}).get('abgerufen')
            letzter = datetime.fromisoformat(letzter) if letzter else None
            semester = semester_von(jetzt.date(), self.grenzen)
            grenze = next((g.beginn for g in self.grenzen if g.name == semester), None)
            if grenze is None:
                grenze = date(int(semester[2:6]), 10 if semester.startswith('WS') else 4, 1)
            nummern = monate_zu_lesen(letzter, grenze, jetzt)
            daten = s.ajax([('core_calendar_get_calendar_monthly_view', {
                'year':jahr, 'month':monat, 'day':1, 'courseid':1, 'includenavigation':False, 'mini':False})
                for jahr,monat in nummern])
            monate = dict(zip(nummern, daten))
        except (*_ERWARTET, ValueError, TypeError):
            s.u.log.ereignis(stufe='fehler', quelle='panda', fehler=Fehler.MONATSANSICHT_UNBEKANNT)
        return ics, monate
