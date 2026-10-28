"""OIDC-Login über PolicyClient: höchstens ein A3, keine Wiederanmeldung."""
import re
from urllib.parse import urlencode,urljoin,urlsplit,parse_qs
from bs4 import BeautifulSoup
from panda_sync.ausgabe.fehler import Fehler
from panda_sync.geheim.register import SecretZuKurz
from panda_sync.netz import regeln
from panda_sync.netz.antwort import Antwort,AntwortZuGross,AntwortZurueckgehalten,NetzFehler
from panda_sync.netz.client import PolicyAbgelehnt
from panda_sync.netz.kontext import normalisiere

DSF='https://'+regeln.HOST_PAUL_DSF
DLL='https://'+regeln.HOST_PAUL+'/scripts/mgrqispi.dll'
LOGIN_ANFANG=DSF+'/IdentityServer/connect/authorize?'+urlencode(dict(client_id='ClassicWeb',scope='openid DSF email',response_mode='query',response_type='code',redirect_uri=DLL+'?'+urlencode(dict(APPNAME='CampusNet',PRGNAME='LOGINCHECK',ARGUMENTS='-N'+'0'*14+'1,ids_mode',ids_mode='Y'))))
_FELDER={'ReturnUrl','CancelUrl','Username','Password','RememberLogin','button','__RequestVerificationToken'}


class PaulLoginFehler(ValueError):
    def __init__(self,fehler):
        super().__init__(fehler.value);self.fehler=fehler


def _antwort(a,regel):
    if not isinstance(a,Antwort) or a.regel!=regel:
        if isinstance(a,Antwort):a.close()
        raise PaulLoginFehler(Fehler.PAUL_LOGIN_KETTE)
    return a


def _text(a):
    if a.status!=200:raise PaulLoginFehler(Fehler.PAUL_LOGIN_KETTE)
    try:return a.inhalt(max_bytes=2*1024*1024).decode('utf-8-sig')
    except UnicodeError:raise PaulLoginFehler(Fehler.PAUL_LOGIN_KETTE) from None


def _formular(text,register):
    try:
        soup=BeautifulSoup(text,'html.parser');forms=soup.select('form')
        if len(forms)!=1:raise ValueError('Formular')
        form=forms[0]
        if form.get('method','').lower()!='post' or urljoin(DSF,form.get('action',''))!=DSF+'/IdentityServer/Account/Login':raise ValueError('Formularziel')
        controls=form.select('input[name],button[name],select[name],textarea[name]')
        if len(controls)!=len(_FELDER) or {x['name'] for x in controls}!=_FELDER:raise ValueError('Formularfelder')
        daten={x['name']:x.get('value','') for x in controls}
        for name in ('ReturnUrl','CancelUrl'):
            if not daten[name].startswith('/IdentityServer/connect/authorize/callback?'):raise ValueError('Rücksprung')
            register.merke(daten[name])
        register.merke(daten['__RequestVerificationToken'])
        if not daten['__RequestVerificationToken']:raise ValueError('Token fehlt')
        return daten
    except (ValueError,SecretZuKurz,TypeError,AttributeError):
        raise PaulLoginFehler(Fehler.PAUL_LOGIN_FORMULAR) from None


def anmelden(umgebung):
    client=umgebung.client;kontext=umgebung.kontext;register=umgebung.register
    if kontext.abgebrochen or kontext.anzahl_gesendet('A3'):
        raise PaulLoginFehler(kontext.abgebrochen or Fehler.PAUL_LOGIN_KETTE)
    versuch=False
    try:
        with _antwort(client.senden('GET',LOGIN_ANFANG),'A1') as a1:
            if a1.status!=302:raise PaulLoginFehler(Fehler.PAUL_LOGIN_KETTE)
            a2=_antwort(client.redirect(a1),'A2')
        with a2:form=_formular(_text(a2),register)
        if umgebung.zugang is None:raise PaulLoginFehler(Fehler.ZUGANG_FEHLT)
        form.update({'Username':umgebung.zugang.benutzer,'Password':umgebung.zugang.passwort,'RememberLogin':'false','button':'login'})
        versuch=True
        with _antwort(client.senden('POST',DSF+'/IdentityServer/Account/Login',form=form),'A3') as a3:
            ziel=urljoin(a3.url,a3.kopf.get('location',''))
            if a3.status!=302 or normalisiere(ziel)!=kontext.a4_ziel:
                kontext.abbrechen(Fehler.LOGIN_FEHLGESCHLAGEN)
                raise PaulLoginFehler(Fehler.LOGIN_FEHLGESCHLAGEN)
            versuch=False
            a4=_antwort(client.redirect(a3),'A4')
        # Nach dem gebundenen A4 ist ein Fehler ein unvollständiger PAUL-Bereich.
        versuch=False
        with a4:
            if a4.status!=302:raise PaulLoginFehler(Fehler.PAUL_LOGIN_KETTE)
            ziel=urljoin(a4.url,a4.kopf.get('location',''));q=parse_qs(urlsplit(ziel).query)
            for name in ('code','session_state'):
                if len(q.get(name,()))!=1:raise PaulLoginFehler(Fehler.PAUL_LOGIN_KETTE)
                register.merke(q[name][0])
            c1=_antwort(client.redirect(a4),'C1')
        with c1:
            text=_text(c1);soup=BeautifulSoup(text,'html.parser')
            refresh=c1.kopf.get('refresh')
            if refresh is None:
                metas=[m for m in soup.select('meta[http-equiv]') if m['http-equiv'].casefold()=='refresh']
                if len(metas)!=1:raise PaulLoginFehler(Fehler.PAUL_LOGIN_KETTE)
                refresh=metas[0].get('content','')
            m=re.fullmatch(r'\s*[0-9]+\s*;\s*url\s*=\s*(.+)',refresh,re.I)
            if not m:raise PaulLoginFehler(Fehler.PAUL_LOGIN_KETTE)
            ziel=urljoin(c1.url,m[1].strip(' \"\''));query=parse_qs(urlsplit(ziel).query)
            args=query.get('ARGUMENTS',[])
            n=re.match(r'-N([0-9]{15})(?:,|$)',args[0]) if len(args)==1 else None
            if not n:raise PaulLoginFehler(Fehler.PAUL_LOGIN_KETTE)
            session=n[1];register.merke(session);kontext.setze_paul_sitzung(session)
            c2=_antwort(client.ziel(ziel,art='refresh',von=c1),'C2')
        with c2:
            text=_text(c2)
            m=re.search(r'window\.location\.href\s*=\s*([\'"])(.*?)\1\s*;',text,re.S)
            if not m:raise PaulLoginFehler(Fehler.PAUL_LOGIN_KETTE)
            mls=_antwort(client.ziel(urljoin(c2.url,m[2]),art='js',von=c2),'C2')
        with mls:
            soup=BeautifulSoup(_text(mls),'html.parser');ids=soup.select('#sessionId')
            if len(ids)!=1 or ids[0].get_text(strip=True)!=session:raise PaulLoginFehler(Fehler.PAUL_LOGIN_KETTE)
        return session
    except PaulLoginFehler:raise
    except (NetzFehler,AntwortZuGross,AntwortZurueckgehalten,PolicyAbgelehnt,SecretZuKurz,ValueError):
        if versuch:
            kontext.abbrechen(Fehler.LOGIN_FEHLGESCHLAGEN)
            raise PaulLoginFehler(Fehler.LOGIN_FEHLGESCHLAGEN) from None
        raise PaulLoginFehler(Fehler.PAUL_LOGIN_KETTE) from None
