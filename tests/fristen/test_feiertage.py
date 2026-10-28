from datetime import date
import pytest
from panda_sync.fristen.feiertage import feiertage, naechster_werktag

@pytest.mark.parametrize('jahr,beweglich',[(2024,['03-29','04-01','05-09','05-20','05-30']),(2026,['04-03','04-06','05-14','05-25','06-04']),(2027,['03-26','03-29','05-06','05-17','05-27'])])
def test_nrw_vollstaendige_liste(jahr,beweglich):
    erwartet={date.fromisoformat(f'{jahr}-{m}') for m in beweglich+['01-01','05-01','10-03','11-01','12-25','12-26']}
    assert feiertage(jahr)==erwartet

@pytest.mark.parametrize('start,ziel',[('2026-08-15','2026-08-17'),('2026-08-16','2026-08-17'),('2024-04-01','2024-04-02'),('2026-12-25','2026-12-28'),('2026-08-17','2026-08-17')])
def test_naechster_werktag(start,ziel):
    assert naechster_werktag(date.fromisoformat(start))==date.fromisoformat(ziel)
