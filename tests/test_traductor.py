"""Enfoque A: traductor de actos a operaciones, con datos sintéticos."""
from consolidacion.reductor import linea_de_tiempo
from consolidacion.traductor import Identidades, actos_a_ops, consolidar, nombres_compatibles

CONST = {"aviso": "A1", "fecha": "2015-03-10", "parsed": {
    "incorporation_date": "2015-03-05",
    "partners": [{"name": "Ana Pérez", "dni": 11111111, "cuotas": 500}, {"name": "Luis Gómez", "dni": 22222222, "cuotas": 500}],
    "gerentes": [{"name": "Ana Pérez", "dni": 11111111, "role": "titular"}],
    "capital": {"total_amount": 10000, "total_cuotas": 1000, "cuota_nominal_value": 10},
    "company_address": "Mariano Acha 3246, CABA", "duration_years": 99, "fiscal_year_close": "30/04", "corporate_purpose": "Venta de ópticas"}}

MOD2 = {"actos": [{"fecha": "2019-08-12",
                   "cesiones": [{"cedentes": [{"persona": {"name": "LUIS GÓMEZ"}, "cantidad": 200}], "cesionarios": [{"persona": {"name": "Pedro Ruiz", "dni": 33333333}}]}],
                   "ceses": [{"persona": {"name": "Ana Pérez"}}],
                   "designaciones": [{"persona": {"name": "Pedro Ruiz", "dni": 33333333, "special_address": "Av. Corrientes 1234 piso 3, CABA"}, "cargo": "gerente"}],
                   "sede": {"sede_nueva": "Av. Corrientes 1234, piso 3, CABA"}}]}
MOD3 = {"actos": [{"fecha": "2021-02-01", "capital": {"capital_nuevo": 50000}, "plazo": {"anios": 50, "plazo_nuevo": "cincuenta años"},
                   "sindicatura": {"tiene_sindicatura": False}}]}


def test_nombres_compatibles():
    assert nombres_compatibles("Julio Fernando Sosa", "Julio Fernando Sosa Buera")
    assert nombres_compatibles("Jorge A Martinez", "MARTÍNEZ, Jorge Alberto")
    assert not nombres_compatibles("Juan Pérez", "Juan Gómez")
    assert not nombres_compatibles("Sosa", "Julio Sosa")            # un solo token no alcanza


def test_identidad_por_dni_y_cuit_y_nombre_ambiguo():
    i = Identidades()
    a = i.resolver({"name": "Ana Pérez", "dni": 11111111}, "A1")
    assert i.resolver({"name": "A. Perez Ana", "cuit": 27111111116}, "A2") == a          # el CUIT trae el DNI
    b = i.resolver({"name": "Juan Francisco Politi"}, "A3")
    c = i.resolver({"name": "Juan Ignacio Politi"}, "A3")
    assert b != c
    d = i.resolver({"name": "Juan Politi"}, "A4")                                         # compatible con ambos
    assert d not in (b, c) and any("podría ser" in x for x in i.advertencias)
    e = i.resolver({"name": "Juan Politi"}, "A4")
    assert e == d                                                                         # la misma mención no crea otra persona
    assert i.resolver({"name": "Juan Ignacio Politi", "dni": 1}, "A5") == c
    assert i.resolver({"name": "Juan Ignacio Politi", "dni": 2}, "A6") not in (c,)       # documentos distintos: otra persona


def test_consolidacion_completa():
    reg, est = consolidar(CONST, [{"aviso": "A3", "fecha": "2021-02-05", "resultado": MOD3}, {"aviso": "A2", "fecha": "2019-08-20", "resultado": MOD2}])
    nombre = lambda pid: est.personas[pid]["name"]
    assert {nombre(p): s["cantidad"] for p, s in est.socios.items()} == {"Ana Pérez": 500, "Luis Gómez": 300, "Pedro Ruiz": 200}   # Luis cedió una parte y sigue siendo titular
    assert [(nombre(c["persona"]), c["cargo"]) for c in est.cargos] == [("Pedro Ruiz", "gerente")]
    assert est.datos["sede"]["valor"] == "Av. Corrientes 1234, piso 3, CABA"
    assert est.datos["capital"]["valor"] == {"monto": 50000} and est.datos["plazo_anios"]["valor"] == 50 and est.datos["sindicatura"]["valor"] is False
    assert est.datos["cierre"]["valor"] == "30/04" and est.datos["objeto"]["valor"] == "Venta de ópticas"
    pedro = next(p for p in est.personas.values() if p["name"] == "Pedro Ruiz")
    assert pedro["special_address"] == "Av. Corrientes 1234 piso 3, CABA"
    assert [e[0] for e in est.eventos] == sorted(e[0] for e in est.eventos)


def test_renovacion_la_designacion_gana_sobre_el_cese():
    ident = Identidades()
    ops = actos_a_ops("A9", "2025-08-01", {"actos": [{"fecha": "2025-07-29",
                      "ceses": [{"persona": {"name": "Lucas Conti"}}], "designaciones": [{"persona": {"name": "Lucas Conti"}, "cargo": "gerente"}]}]}, ident)
    assert [o["op"] for o in ops] == ["designar"]


def test_cesion_varias_partes_sin_reparto_queda_sin_cantidad():
    ident = Identidades()
    ops = actos_a_ops("A9", "2016-11-10", {"actos": [{"fecha": "2016-11-07", "cesiones": [{
        "cedentes": [{"persona": {"name": "Pablo Rojas"}}, {"persona": {"name": "Oscar Ponzo"}}],
        "cesionarios": [{"persona": {"name": "Fernanda Silva"}}, {"persona": {"name": "Alejandro Romeo"}}], "cantidad_total": 1000}]}]}, ident)
    assert len(ops) == 4 and all(o["op"] == "ceder" and "cantidad" not in o for o in ops)


def test_cesion_un_cedente_varios_cesionarios_y_varios_cedentes_un_cesionario():
    ident = Identidades()
    ops = actos_a_ops("A9", "2022-08-10", {"actos": [{"fecha": "2022-08-09", "cesiones": [
        {"cedentes": [{"persona": {"name": "Guido Stefani"}, "cantidad": 100}, {"persona": {"name": "Gaston Stefani"}, "cantidad": 92}],
         "cesionarios": [{"persona": {"name": "Gustavo Divita"}}], "cantidad_total": 192},
        {"cedentes": [{"persona": {"name": "Elba Silva"}}], "cesionarios": [{"persona": {"name": "Agustin Cantero"}}], "cantidad_total": 300}]}]}, ident)
    assert [o["cantidad"] for o in ops] == [100, 92, 300]


def test_fechas_cierre_y_cargos_se_normalizan():
    from consolidacion.traductor import _cargo_norm, _cierre, _iso
    assert _iso("12/05/2011") == "2011-05-12" and _iso("2011-05-12") == "2011-05-12" and _iso(None) is None
    assert _cierre("30 de abril") == "30/04" and _cierre("30.11") == "30/11" and _cierre("31/12") == "31/12"
    assert _cargo_norm("Socio Gerente") == _cargo_norm("GERENCIA") == _cargo_norm("gerente") == "gerente"
    assert _cargo_norm("Director Titular") == "director titular"


def test_estado_a_una_fecha_y_domicilios_con_historia():
    from consolidacion.reductor import ficha, reproducir
    const = {**CONST, "parsed": {**CONST["parsed"], "partners": [{"name": "Ana Pérez", "dni": 11111111, "personal_address": "Calle 1, CABA"},
                                                                  {"name": "Luis Gómez", "dni": 22222222}]}}
    mod = {"actos": [{"fecha": "2019-08-12", "designaciones": [{"persona": {"name": "Ana Pérez", "special_address": "Estudio 5, CABA", "personal_address": "Calle 9, CABA"}, "cargo": "gerente"}]},
                     {"fecha": "2021-01-01", "designaciones": [{"persona": {"name": "Ana Pérez", "special_address": "Estudio 7, CABA"}, "cargo": "gerente"}]}]}
    reg, est = consolidar(const, [{"aviso": "A2", "fecha": "2021-02-01", "resultado": mod}])
    ana = next(p for p in est.personas.values() if p["name"] == "Ana Pérez")
    assert [d["valor"] for d in ana["domicilios_reales"]] == ["Calle 1, CABA", "Calle 9, CABA"] and ana["special_address"] == "Estudio 7, CABA"
    a2020 = reproducir(reg, hasta="2020-01-01")
    ana20 = next(p for p in a2020.personas.values() if p["name"] == "Ana Pérez")
    assert ana20["special_address"] == "Estudio 5, CABA" and ana20["personal_address"] == "Calle 9, CABA"
    assert reproducir(reg, hasta="2016-01-01").cargos and len(reproducir(reg, hasta="2016-01-01").personas) == 2
    assert "DNI 11111111" in ficha(a2020) and "especial: Estudio 5, CABA" in ficha(a2020)


def test_domicilio_del_gerente_igual_a_la_sede_es_especial_no_real():
    const = {"aviso": "A1", "fecha": "2016-07-26", "parsed": {
        "incorporation_date": "18/07/2016", "company_address": "Calle Larga 559, Piso 4, Of 401, CABA",
        "partners": [{"name": "Ana Pérez", "dni": 11111111, "personal_address": "Arce 570, CABA"}],
        "gerentes": [{"name": "Ana Pérez", "dni": 11111111, "personal_address": "Calle Larga 559, Piso 4, Of 401, CABA"}]}}
    _, est = consolidar(const, [])
    ana = next(iter(est.personas.values()))
    assert [d["valor"] for d in ana["domicilios_reales"]] == ["Arce 570, CABA"]
    assert ana["special_address"] == "Calle Larga 559, Piso 4, Of 401, CABA"


def test_directorio_completo_cierra_los_cargos_no_renovados_y_direcciones_equivalentes_no_suman():
    from consolidacion.reductor import misma_direccion
    assert misma_direccion("Víctor Martínez 498, CABA", "Victor Martinez 498 CABA")
    assert misma_direccion("Av. Santa Fe 1924 piso 8o depto. 46 - CABA", "Avda. Santa Fe 1924, piso 8° depto. 46- CABA")
    assert not misma_direccion("Lavalle 1634, CABA", "Corrientes 960, CABA")
    const = {"aviso": "A1", "fecha": "2017-01-20", "parsed": {"incorporation_date": "17/01/2017", "company_address": "X 1, CABA",
             "partners": [{"name": "Ana Pérez", "dni": 1}], "directors": [{"name": "Ana Pérez", "dni": 1, "role": "Presidente"},
             {"name": "Luis Gómez", "dni": 2, "role": "Vicepresidente"}, {"name": "Pedro Ruiz", "dni": 3, "role": "Director suplente"}]}}
    mod = {"actos": [{"fecha": "2022-01-21", "directorio_completo": True, "designaciones": [
        {"persona": {"name": "Ana Pérez"}, "cargo": "Presidente"}, {"persona": {"name": "Paula Soto"}, "cargo": "Director suplente"}]}]}
    _, est = consolidar(const, [{"aviso": "A2", "fecha": "2022-04-07", "resultado": mod}])
    assert sorted((est.personas[c["persona"]]["name"], c["cargo"]) for c in est.cargos) == [("Ana Pérez", "presidente"), ("Paula Soto", "director suplente")]
    _, antes = consolidar(const, [{"aviso": "A2", "fecha": "2022-04-07", "resultado": {"actos": [{**mod["actos"][0], "directorio_completo": None}]}}])
    assert len(antes.cargos) == 4                                       # sin la marca, nadie cesa por omisión


def test_composicion_declarada_es_una_foto_que_reemplaza_lo_calculado():
    const = {"aviso": "A1", "fecha": "2017-05-10", "parsed": {"incorporation_date": "04/05/2017", "company_address": "X 1, CABA",
             "partners": [{"name": "Ana Pérez", "dni": 1, "shares": 50}, {"name": "Luis Gómez", "dni": 2, "shares": 50}]}}
    mod = {"actos": [{"fecha": "2026-03-30", "capital": {"capital_nuevo": 45788000}, "composicion_declarada": [
        {"persona": {"name": "Ana Pérez"}, "cantidad": 20}, {"persona": {"name": "Paula Soto"}, "cantidad": 45768}]}]}
    _, est = consolidar(const, [{"aviso": "A2", "fecha": "2026-05-22", "resultado": mod}])
    assert {est.personas[p]["name"]: s["cantidad"] for p, s in est.socios.items()} == {"Ana Pérez": 20, "Paula Soto": 45768}
    assert any("Luis Gómez" in w and "ya no lo incluye" in w for w in est.advertencias)
    assert any("Ana Pérez tenía 50" in w for w in est.advertencias)
    _, antes = consolidar(const, [])
    assert len(antes.socios) == 2 and not antes.advertencias


def test_titulares_sin_cantidad_en_la_composicion_declarada():
    const = {"aviso": "A1", "fecha": "2017-05-10", "parsed": {"incorporation_date": "04/05/2017", "partners": [{"name": "Ana Pérez", "dni": 1}]}}
    mod = {"actos": [{"fecha": "2020-09-02", "composicion_declarada": [{"persona": {"name": "Ana Pérez"}}, {"persona": {"name": "Pedro Ruiz"}}]}]}
    _, est = consolidar(const, [{"aviso": "A2", "fecha": "2020-10-01", "resultado": mod}])
    assert sorted(est.personas[p]["name"] for p in est.socios) == ["Ana Pérez", "Pedro Ruiz"] and not est.advertencias


def test_la_foto_resuelve_las_dudas_de_las_cesiones_de_su_mismo_aviso():
    const = {"aviso": "A1", "fecha": "2016-07-26", "parsed": {"incorporation_date": "18/07/2016", "partners": [{"name": "Ana Pérez", "dni": 1}]}}
    mod = {"actos": [{"fecha": "2022-08-09",
                      "cesiones": [{"cedentes": [{"persona": {"name": "Guido Stefani"}, "cantidad": 80}], "cesionarios": [{"persona": {"name": "Pedro Ruiz"}}]}],
                      "composicion_declarada": [{"persona": {"name": "Ana Pérez"}, "cantidad": 128}, {"persona": {"name": "Pedro Ruiz"}, "cantidad": 80}]}]}
    _, est = consolidar(const, [{"aviso": "A2", "fecha": "2022-08-17", "resultado": mod}])
    assert not [w for w in est.advertencias if "Stefani" in w]


def test_objeto_que_amplia_se_agrega_y_el_directorio_completo_no_duplica_ceses():
    const = {"aviso": "A1", "fecha": "2012-03-01", "parsed": {"incorporation_date": "28/02/2012", "corporate_purpose": "Inmobiliaria.",
             "partners": [{"name": "Ana Pérez", "dni": 1}], "directors": [{"name": "Ana Pérez", "dni": 1, "role": "Presidente"}]}}
    mod = {"actos": [{"fecha": "2024-12-19", "objeto": {"objeto_nuevo": "Hotelería.", "modo": "agrega"}},
                     {"fecha": "2025-01-10", "directorio_completo": True, "designaciones": [{"persona": {"name": "Luis Gómez"}, "cargo": "Presidente"}],
                      "ceses": [{"persona": {"name": "Ana Pérez"}, "cargo": "Director Titular"}]}]}
    _, est = consolidar(const, [{"aviso": "A2", "fecha": "2025-02-01", "resultado": mod}])
    assert est.datos["objeto"]["valor"] == "Inmobiliaria. Hotelería."
    assert [est.personas[c["persona"]]["name"] for c in est.cargos] == ["Luis Gómez"] and not est.advertencias


def test_direcciones_con_puntos_en_caba_son_la_misma():
    from consolidacion.reductor import misma_direccion
    assert misma_direccion("25 de Mayo 277 piso 12o CABA", "25 de mayo 277, piso 12°, C.A.B.A.")


def test_cargo_con_caracter_y_direcciones_con_abreviaturas():
    from consolidacion.reductor import misma_direccion
    from consolidacion.traductor import _cargo_norm
    assert _cargo_norm("Director", "suplente") == _cargo_norm("Director Suplente") == _cargo_norm("Directora Suplente") == "director suplente"
    assert _cargo_norm("Presidente", "titular") == "presidente" and _cargo_norm("Director", "titular") == "director titular"
    assert misma_direccion("Souto 2855, Quilmes, prov. Bs. As.", "Souto 2855, Quilmes, Prov. Bs.As.")
    assert misma_direccion('Av. de Mayo 982, 3° "B", CABA', 'Av.de Mayo 982, 3° "B", CABA')
    assert not misma_direccion("Lavalle 1634, CABA", "Corrientes 960, CABA")
