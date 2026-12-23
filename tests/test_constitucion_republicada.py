"""Elección de la constitución cuando hay una republicada, con datos SINTÉTICOS."""
from consolidacion.traductor import consolidar, elegir_constitucion


def _const(aviso, fecha, instrumento, objeto):
    return {"aviso": aviso, "fecha": fecha, "parsed": {
        "nro_aviso_interno": f"{aviso[1:]}/26", "incorporation_date": instrumento, "company_address": "Calle Uno 100, CABA",
        "corporate_purpose": objeto, "partners": [], "gerentes": []}}


PRIMERA = _const("A1000", "2026-08-07", "01/06/2026", "Objeto con un error.")
SEGUNDA = _const("A2000", "2026-10-01", "01/09/2026", "Objeto corregido.")


def test_sin_constituciones_no_elige_nada():
    assert elegir_constitucion([]) == (None, [])


def test_con_una_sola_no_hay_advertencia():
    assert elegir_constitucion([PRIMERA]) == (PRIMERA, [])


def test_con_una_republicada_vale_la_ultima_publicada_aunque_vengan_desordenadas():
    elegida, adv = elegir_constitucion([SEGUNDA, PRIMERA])
    assert elegida is SEGUNDA
    assert adv == ["A1000: constitución republicada; se usa A2000, la última publicada, y esta se descarta"]


def test_a_igual_fecha_de_publicacion_gana_el_id_mayor():
    mismo_dia = _const("A3000", "2026-08-07", "05/06/2026", "Otra.")
    assert elegir_constitucion([PRIMERA, mismo_dia])[0] is mismo_dia


def test_la_consolidacion_usa_la_elegida_y_muestra_la_advertencia():
    elegida, adv = elegir_constitucion([PRIMERA, SEGUNDA])
    reg, est = consolidar(elegida, [], advertencias=adv)
    assert est.datos["objeto"]["valor"] == "Objeto corregido."
    assert "A1000: constitución republicada" in " ".join(reg.advertencias)
