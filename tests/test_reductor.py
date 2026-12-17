"""Reductor con operaciones armadas a mano y personas INVENTADAS (sin traductor, sin LLM, sin red)."""
from consolidacion.reductor import Registro, linea_de_tiempo, misma_direccion, reproducir, ficha


def _registro() -> Registro:
    r = Registro(personas={
        "p1": {"name": "Ana Pérez", "dni": 11111111},
        "p2": {"name": "Luis Gómez", "dni": 22222222},
        "p3": {"name": "Pedro Sosa", "dni": 33333333},
    })
    return r


def _op(r: Registro, op: str, aviso: str, fecha: str, **campos) -> None:
    r.agregar({"op": op, "aviso": aviso, "fecha_efectiva": fecha, "fecha_acto": fecha, **campos})


def _constituida() -> Registro:
    r = _registro()
    _op(r, "constituir", "A1", "2011-05-12", sede="Calle Falsa 123, CABA", objeto="comercio de productos ópticos", plazo_anios=99, cierre="30/04",
        capital={"monto": 10000, "cuotas": 1000})
    _op(r, "suscribir", "A1", "2011-05-12", persona="p1", cantidad=500)
    _op(r, "suscribir", "A1", "2011-05-12", persona="p2", cantidad=500)
    _op(r, "designar", "A1", "2011-05-12", persona="p1", cargo="gerente", caracter="titular")
    return r


def _tenencias(est) -> dict:
    return {est.personas[i]["name"]: s["cantidad"] for i, s in est.socios.items()}


def test_constitucion():
    est = reproducir(_constituida())
    assert est.fecha_constitucion == "2011-05-12"
    assert _tenencias(est) == {"Ana Pérez": 500, "Luis Gómez": 500}
    assert [(c["persona"], c["cargo"]) for c in est.cargos] == [("p1", "gerente")]
    assert est.datos["sede"]["valor"] == "Calle Falsa 123, CABA" and est.advertencias == []


def test_cesion_parcial_el_cedente_sigue_siendo_titular():
    r = _constituida()
    _op(r, "ceder", "A2", "2012-01-10", de="p1", a="p3", cantidad=200)
    est = reproducir(r)
    assert _tenencias(est) == {"Ana Pérez": 300, "Luis Gómez": 500, "Pedro Sosa": 200}


def test_cesion_total_saca_al_cedente():
    r = _constituida()
    _op(r, "ceder", "A2", "2012-01-10", de="p1", a="p3", cantidad=500)
    assert _tenencias(reproducir(r)) == {"Luis Gómez": 500, "Pedro Sosa": 500}


def test_estado_a_una_fecha():
    r = _constituida()
    _op(r, "ceder", "A2", "2012-01-10", de="p1", a="p3", cantidad=500)
    _op(r, "cambiar_sede", "A2", "2012-01-10", sede="Otra 456, CABA")
    antes = reproducir(r, hasta="2011-12-31")
    assert _tenencias(antes) == {"Ana Pérez": 500, "Luis Gómez": 500} and antes.datos["sede"]["valor"] == "Calle Falsa 123, CABA"
    assert reproducir(r).datos["sede"]["valor"] == "Otra 456, CABA"


def test_un_acto_viejo_publicado_tarde_no_pisa_lo_vigente():
    r = _constituida()
    _op(r, "cambiar_sede", "A2", "2013-05-29", sede="Vigente 2, CABA")
    _op(r, "cambiar_sede", "A3", "2012-09-01", sede="Vieja 1, CABA")      # se publicó después pero es anterior
    est = reproducir(r)
    assert est.datos["sede"]["valor"] == "Vigente 2, CABA"
    historia = linea_de_tiempo(est)
    assert historia.index("Vieja 1") < historia.index("Vigente 2")


def test_el_orden_de_llegada_no_cambia_el_resultado():
    r = _constituida()
    _op(r, "ceder", "A2", "2012-01-10", de="p1", a="p3", cantidad=100)
    est1 = reproducir(r)
    r.ops.reverse()
    est2 = reproducir(r)
    assert est1.socios == est2.socios and est1.datos == est2.datos


def test_cesion_sin_cantidad_deja_tenencias_sin_determinar_y_avisa():
    r = _constituida()
    _op(r, "ceder", "A2", "2012-01-10", de="p1", a="p3")
    est = reproducir(r)
    assert est.socios["p1"]["cantidad"] is None and est.socios["p3"]["cantidad"] is None
    assert any("sin cantidad" in a for a in est.advertencias)


def test_operaciones_inconsistentes_avisan_y_no_rompen():
    r = _constituida()
    _op(r, "cesar", "A2", "2012-01-10", persona="p2", cargo="gerente")           # Luis no era gerente
    _op(r, "designar", "A2", "2012-01-10", persona="p9", cargo="gerente")        # persona inexistente
    _op(r, "ceder", "A2", "2012-01-11", de="p2", a="p1", cantidad=900)           # cede más de lo que tiene
    texto = " | ".join(reproducir(r).advertencias)
    assert "no tenía ese cargo" in texto and "persona desconocida (p9)" in texto and "solo tenía 500" in texto


def test_cese_sin_cargo_cierra_todos_los_cargos_de_la_persona():
    r = _constituida()
    _op(r, "designar", "A2", "2012-01-10", persona="p1", cargo="apoderado")
    _op(r, "cesar", "A3", "2013-01-10", persona="p1")
    assert reproducir(r).cargos == []


def test_cerrar_directorio_termina_los_cargos_de_directorio_no_renovados():
    r = _registro()
    _op(r, "constituir", "A1", "2011-05-12")
    _op(r, "designar", "A1", "2011-05-12", persona="p1", cargo="presidente")
    _op(r, "designar", "A1", "2011-05-12", persona="p2", cargo="director suplente")
    _op(r, "designar", "A1", "2011-05-12", persona="p3", cargo="síndico titular")
    _op(r, "cerrar_directorio", "A2", "2014-05-01")
    _op(r, "designar", "A2", "2014-05-01", persona="p2", cargo="presidente")
    est = reproducir(r)
    assert sorted((c["persona"], c["cargo"]) for c in est.cargos) == [("p2", "presidente"), ("p3", "síndico titular")]


def test_foto_de_titulares_manda_sobre_lo_calculado():
    r = _constituida()
    _op(r, "foto_titulares", "A2", "2015-01-01", titulares=[{"persona": "p2", "cantidad": 600}, {"persona": "p3", "cantidad": 400}])
    est = reproducir(r)
    assert _tenencias(est) == {"Luis Gómez": 600, "Pedro Sosa": 400}
    assert any("Ana Pérez" in a and "se lo quitó" in a for a in est.advertencias)


def test_objeto_agrega_amplia_y_reemplaza_pisa():
    r = _constituida()
    _op(r, "cambiar_objeto", "A2", "2014-01-01", objeto="También lentes.", objeto_modo="agrega")
    assert reproducir(r).datos["objeto"]["valor"] == "comercio de productos ópticos También lentes."
    _op(r, "cambiar_objeto", "A3", "2015-01-01", objeto="Servicios de consultoría.", objeto_modo="reemplaza")
    assert reproducir(r).datos["objeto"]["valor"] == "Servicios de consultoría."


def test_domicilios_con_historia_y_sin_duplicar_variantes_de_escritura():
    r = _constituida()
    _op(r, "domicilio_especial", "A2", "2012-01-10", persona="p1", domicilio_especial="Av. Corrientes 1234, 8º, C.A.B.A.")
    _op(r, "domicilio_especial", "A3", "2013-01-10", persona="p1", domicilio_especial="Avenida Corrientes 1234, 8°, CABA")   # el mismo
    _op(r, "domicilio_especial", "A4", "2014-01-10", persona="p1", domicilio_especial="Lavalle 50, CABA")
    hist = reproducir(r).personas["p1"]["domicilios_especiales"]
    assert [d["aviso"] for d in hist] == ["A2", "A4"]


def test_misma_direccion():
    assert misma_direccion("Av. Corrientes 1234 8o", "Avenida Corrientes 1234 8°")
    assert not misma_direccion("Corrientes 1234", "Corrientes 4321")


def test_ficha_lista_titulares_y_directivos():
    texto = ficha(reproducir(_constituida()))
    assert "TITULARES:" in texto and "Ana Pérez" in texto and "gerente" in texto
