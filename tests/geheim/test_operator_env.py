"""Operator-Eingabe ist Daten; nur die zwei IMT-Werte werden interpretiert."""

import pytest

from panda_sync.geheim.register import SecretRegister
from panda_sync.geheim.zugang import ZugangFehlt, lade_operator_env


def quoted(value):
    return '"'+value.replace('\\', '\\\\').replace('"', '\\"').replace('$', '$$')+'"'


@pytest.mark.parametrize('value', [
    'synthetic$HOME#hash"double\'single', 'synthetic\\middle', 'synthetic-end\\',
    'synthetic\\\'quote', 'synthetic\\\\middle', 'synthetic-end\\\\',
    'synthetic\\\'\\', 'synthetic${HOME}-$UNSET-$$-\\n-\\r-\\t', 'synthetic üñî = with space',
])
def test_operator_werte_exakt_und_registriert(tmp_path, value):
    p = tmp_path/'operator.env'
    p.write_text('IMT_USER="synthetic-user"\nIMT_PASS='+quoted(value)+'\nPANDA_QUELLE=paul\n# Kommentar\nUNBEKANNT=$(niemals-ausfuehren)\n')
    register = SecretRegister()
    z = lade_operator_env(p, register)
    assert z.benutzer == 'synthetic-user' and z.passwort == value
    assert register.enthaelt(value) and register.enthaelt(z.benutzer)
    assert value not in repr(z)


@pytest.mark.parametrize('content', [
    '', 'IMT_USER="synthetic-user"\n', 'IMT_USER="synthetic-user"\nIMT_PASS=""\n',
    'IMT_USER="ab"\nIMT_PASS="synthetic-pass"\n',
    'IMT_USER="synthetic-user"\nIMT_PASS="abc"\n',
    'IMT_USER="synthetic-user"\nIMT_PASS="one"\nIMT_PASS="two"\n',
    'IMT_USER="synthetic-user"\nIMT_PASS="${HOME}"\n',
    'IMT_USER="synthetic-user"\nIMT_PASS="synthetic\\npass"\n',
    'IMT_USER="synthetic-user"\nIMT_PASS="synthetic\n#break"\n',
    'IMT_USER="synthetic-user"\nIMT_PASS="synthetic\rpass"\n',
    'IMT_USER="synthetic-user"\nIMT_PASS=synthetic-pass\n',
    "IMT_USER=\"synthetic-user\"\nIMT_PASS='synthetic-pass'\n",
    'IMT_USER="synthetic-user"\nIMT_PASS="synthetic-pass" # ignored?\n',
    'export IMT_USER="synthetic-user"\nIMT_PASS="synthetic-pass"\n',
    ' IMT_USER="synthetic-user"\nIMT_PASS="synthetic-pass"\n',
    'IMT_USER="synthetic-user"\nIMT_PASS="synthetic-pass"\nexport IMT_PASS="another-pass"\n',
    'IMT_USER="synthetic-user"\nIMT_PASS="synthetic-pass"\n'+('# padding\n'*8000),
])
def test_operator_ungueltig_ohne_echo(tmp_path, content):
    p = tmp_path/'operator.env'; p.write_text(content)
    with pytest.raises(ZugangFehlt) as error:
        lade_operator_env(p, SecretRegister())
    assert not error.value.args


def test_operator_fehlt_oder_nicht_utf8(tmp_path):
    with pytest.raises(ZugangFehlt):
        lade_operator_env(tmp_path/'missing', SecretRegister())
    p=tmp_path/'operator.env'; p.write_bytes(b'\xff')
    with pytest.raises(ZugangFehlt):
        lade_operator_env(p, SecretRegister())
