import io
import pytest
from panda_sync.ablage.ablage import Ablage, SecretInAusgabe
from panda_sync.geheim.register import SecretRegister
from panda_sync.ausgabe.log import Log


@pytest.mark.parametrize(
    "kodierung",
    [
        lambda s: s,
        lambda s: s.hex().encode(),
        lambda s: b"".join(b"%%%02x" % x for x in s),
        lambda s: b"".join(b"&#%d;" % x for x in s),
        lambda s: b"".join(b"\\u%04x" % x for x in s),
    ],
)
def test_resume_prueft_vollstaendigen_dekoderzustand(tmp_path, kodierung):
    r = SecretRegister()
    secret = b"Resumesecret!"
    r.merke(secret)
    log = Log.oeffne(tmp_path / "logs", r, streng=True, stderr=io.StringIO())
    a = Ablage(tmp_path, r, log)
    teil = tmp_path / "state/teile/x.teil"
    daten = kodierung(secret)
    grenze = len(daten) // 2
    from tests.geheim.test_kanaele import Scanner, _varianten

    with Scanner(tmp_path, _varianten(secret.decode())) as scanner:
        a.schreibe_teil(teil, [daten[:grenze]])
        with pytest.raises(SecretInAusgabe):
            a.schreibe_teil(teil, [daten[teil.stat().st_size :]], anhaengen=True)
    assert scanner.treffer == []
    assert not teil.exists()
    log.schliessen()
