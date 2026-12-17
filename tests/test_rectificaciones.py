"""Rectificaciones y complementos con datos SINTÉTICOS (empresa y personas inventadas)."""
from consolidacion.rectificaciones import aplicar_a_constitucion, nro_normalizado
from consolidacion.reductor import linea_de_tiempo
from consolidacion.traductor import consolidar, nombres_compatibles

CONST = {"aviso": "A1", "fecha": "2020-03-02", "parsed": {
    "nro_aviso_interno": "1000/20", "incorporation_date": "01/03/2020", "company_address": "Calle Uno 100, CABA",
    "corporate_purpose": "Venta de zapatos.", "duration_years": 99, "fiscal_year_close": "31/12",
    "partners": [{"type": "individual", "name": "Ana Pérez", "dni": 11111111, "personal_address": "Calle Vieja 1, CABA", "cuotas": 60},
                 {"type": "individual", "name": "Luis Gómez", "dni": 22222222, "personal_address": "Calle Dos 2, CABA", "cuotas": 40}],
    "gerentes": [{"name": "Ana Pérez", "dni": 11111111, "role": "titular"}]}}


def _rect(aviso, fecha, cita, cambios, desc="se rectifica"):
    return {"aviso": aviso, "fecha": fecha, "resultado": {"nro_aviso_interno": f"{aviso[1:]}/20", "rectifica_nro_aviso_interno": cita,
                                                           "descripcion_cambio": desc, "cambios": cambios}}


def test_nro_normalizado():
    assert nro_normalizado("149041/2011") == "149041/11" and nro_normalizado(" 52146 / 16 ") == "52146/16" and nro_normalizado("sin número") is None


def test_rectificacion_de_la_constitucion_corrige_el_objeto():
    r = _rect("A2", "2020-03-20", "1000/20", {"partners": [], "gerentes": [], "corporate_purpose": "Venta de zapatos y carteras."})
    _, est = consolidar(CONST, [], [r])
    assert est.datos["objeto"]["valor"] == "Venta de zapatos y carteras." and est.datos["sede"]["valor"] == "Calle Uno 100, CABA"
    assert len(est.socios) == 2 and len(est.cargos) == 1                       # las listas vacías no borran nada
    assert any("rectificación: se rectifica" in linea for linea in linea_de_tiempo(est).splitlines())


def test_rectificacion_del_domicilio_de_un_socio_no_duplica_personas_ni_pisa_otros_datos():
    r = _rect("A2", "2020-03-20", "1000/20", {"partners": [{"type": "individual", "name": "Ana Pérez", "personal_address": "Calle Nueva 9, CABA"}], "gerentes": []})
    reg, est = consolidar(CONST, [], [r])
    assert len(est.personas) == 2
    ana = next(p for p in est.personas.values() if p["name"] == "Ana Pérez")
    assert ana["dni"] == 11111111 and ana["personal_address"] == "Calle Nueva 9, CABA"
    assert sorted(s["cantidad"] for s in est.socios.values()) == [40, 60]


def test_rectificacion_cuyo_aviso_no_esta_no_se_aplica_y_avisa():
    r = _rect("A2", "2020-03-20", "999/20", {"company_address": "Otra 5, CABA"})
    _, est = consolidar(CONST, [], [r])
    assert est.datos["sede"]["valor"] == "Calle Uno 100, CABA" and any("no está entre los avisos" in a for a in est.advertencias)


def test_rectificacion_que_no_cambia_datos_solo_deja_la_nota():
    r = _rect("A2", "2020-03-20", "1000/20", {"partners": [], "gerentes": []}, desc="Se corrige la denominación del título.")
    _, est = consolidar(CONST, [], [r])
    assert est.datos["objeto"]["valor"] == "Venta de zapatos." and "Se corrige la denominación del título." in linea_de_tiempo(est)


def test_persona_corregida_que_no_figuraba_se_agrega_con_advertencia():
    nuevo, adv = aplicar_a_constitucion(CONST["parsed"], {"partners": [{"name": "Pedro Sosa Díaz", "dni": 33333333}]}, nombres_compatibles)
    assert len(nuevo["partners"]) == 3 and adv and len(CONST["parsed"]["partners"]) == 2      # no modifica la entrada


MOD = {"aviso": "A3", "fecha": "2021-05-10", "resultado": {"nro_aviso_interno": "3000/21", "actos": [{
    "fecha": "2021-05-05",
    "cesiones": [{"cedentes": [{"persona": {"name": "Luis Gómez", "dni": 22222222}, "cantidad": 100}],
                  "cesionarios": [{"persona": {"name": "Pedro Sosa Díaz", "dni": 33333333}}]}],
    "sede": {"sede_nueva": "Calle Tres 3, CABA"}}]}}


def test_rectificacion_de_una_modificacion_reemplaza_la_operacion_y_no_la_duplica():
    r = _rect("A4", "2021-05-20", "3000/21", {"actos": [{"cesiones": [{"cedentes": [{"persona": {"name": "Luis Gómez", "dni": 22222222}, "cantidad": 30}],
                                                                       "cesionarios": [{"persona": {"name": "Pedro Sosa Díaz", "dni": 33333333}}]}],
                                                         "sede": {"sede_nueva": "Calle Cuatro 4, CABA"}}]}, desc="Se corrige la cesión y la sede.")
    _, est = consolidar(CONST, [MOD], [r])
    tenencias = {est.personas[i]["name"]: s["cantidad"] for i, s in est.socios.items()}
    assert tenencias == {"Ana Pérez": 60, "Luis Gómez": 10, "Pedro Sosa Díaz": 30}          # cedió 30, no 100 ni 130
    assert est.datos["sede"]["valor"] == "Calle Cuatro 4, CABA" and est.datos["sede"]["fecha_acto"] == "2021-05-05"
    assert not any("sin equivalente" in a for a in est.advertencias)


def test_operacion_de_la_rectificacion_sin_equivalente_se_agrega_con_advertencia():
    r = _rect("A4", "2021-05-20", "3000/21", {"actos": [{"fecha": "2021-05-05", "plazo": {"anios": 50, "plazo_nuevo": "cincuenta años"}}]})
    _, est = consolidar(CONST, [MOD], [r])
    assert est.datos["plazo_anios"]["valor"] == 50 and any("sin equivalente" in a for a in est.advertencias)
