import pytest

from fincas.config import leer_ajustes


def test_valores_por_defecto(monkeypatch):
    for variable in ("CATASTRO_TIMEOUT_S", "CATASTRO_MAX_TESELAS", "CATASTRO_WFS_URL"):
        monkeypatch.delenv(variable, raising=False)
    ajustes = leer_ajustes()
    assert ajustes.catastro_timeout_s == 20.0
    assert ajustes.catastro_max_teselas == 400
    assert ajustes.catastro_wfs_url.startswith("http://ovc.catastro.meh.es/")


@pytest.mark.parametrize("texto", ["", "  ", "abc", "nan", "inf", "-inf"])
def test_un_valor_que_no_vale_usa_el_de_por_defecto(monkeypatch, texto):
    # Docker Compose pasa la variable vacía si no se define; «inf» haría fallar int().
    monkeypatch.setenv("CATASTRO_TIMEOUT_S", texto)
    monkeypatch.setenv("CATASTRO_MAX_TESELAS", texto)
    ajustes = leer_ajustes()
    assert ajustes.catastro_timeout_s == 20.0
    assert ajustes.catastro_max_teselas == 400


def test_se_respeta_el_minimo(monkeypatch):
    monkeypatch.setenv("CATASTRO_TESELA_M", "1")
    monkeypatch.setenv("CATASTRO_CONCURRENCIA", "0")
    ajustes = leer_ajustes()
    assert ajustes.catastro_tesela_m == 50.0
    assert ajustes.catastro_concurrencia == 1
