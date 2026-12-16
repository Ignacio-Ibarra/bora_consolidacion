"""Pruebas del enfoque C con datos SINTÉTICOS (personas y empresa inventadas), sin LLM ni red."""
from consolidacion.ops import Registro, reproducir, vista_compacta, linea_de_tiempo

PUB = {"A1": "2011-05-24", "A2": "2013-08-08", "A3": "2013-10-01", "A4": "2014-02-10"}


def _nombres(est, pids):
    return sorted(est.personas[p]["name"] for p in pids)


def armar_historia(hasta: int) -> Registro:
    """La historia sintética de 4 avisos: constitución, cesiones con cambio de gerente, acto viejo publicado tarde, rectificación."""
    r = Registro()
    r.agregar({
        "personas_nuevas": [
            {"alias": "n1", "name": "Ana Pérez", "dni": 11111111, "profession": "empresaria"},
            {"alias": "n2", "name": "Luis Gómez", "dni": 22222222, "profession": "contador"}],
        "operaciones": [
            {"op": "constituir", "aviso": "A1", "fecha_acto": "2011-05-12", "capital": {"monto": 10000, "cuotas": 1000, "valor_nominal": 10},
             "sede": "Mariano Acha 3246, CABA", "objeto": "comercialización de productos ópticos", "plazo_anios": 99, "cierre": "30/04"},
            {"op": "suscribir", "aviso": "A1", "fecha_acto": "2011-05-12", "persona": "n1", "cantidad": 500},
            {"op": "suscribir", "aviso": "A1", "fecha_acto": "2011-05-12", "persona": "n2", "cantidad": 500},
            {"op": "designar", "aviso": "A1", "fecha_acto": "2011-05-12", "persona": "n1", "cargo": "gerente", "caracter": "titular",
             "domicilio_especial": "Mariano Acha 3246, CABA"}]}, PUB)
    if hasta >= 2:
        r.agregar({
            "personas_nuevas": [{"alias": "n1", "name": "Pedro Sosa", "dni": 33333333}, {"alias": "n2", "name": "María Ruiz"}],
            "operaciones": [
                {"op": "ceder", "aviso": "A2", "fecha_acto": "2012-08-02", "de": "p1", "a": "n1", "cantidad": 500},
                {"op": "ceder", "aviso": "A2", "fecha_acto": "2012-08-02", "de": "p2", "a": "n2", "cantidad": 500},
                {"op": "cesar", "aviso": "A2", "fecha_acto": "2012-08-02", "persona": "p1", "cargo": "gerente"},
                {"op": "designar", "aviso": "A2", "fecha_acto": "2012-08-02", "persona": "n2", "cargo": "gerente", "caracter": "titular",
                 "domicilio_especial": "Av. Cabildo 2244, CABA"},
                {"op": "cambiar_sede", "aviso": "A2", "fecha_acto": "2013-05-29", "sede": "Av. Cabildo 2244, CABA"}]}, PUB)
    if hasta >= 3:
        r.agregar({"operaciones": [
            {"op": "ratificar", "aviso": "A3", "fecha_acto": "2012-08-02", "persona": "p4", "cargo": "gerente",
             "domicilio_especial": "Av. Cabildo 2244, CABA"},
            {"op": "cambiar_sede", "aviso": "A3", "fecha_acto": "2012-09-01", "sede": "Av. Santa Fe 100, CABA"}]}, PUB)
    if hasta >= 4:
        r.agregar({"operaciones": [
            {"op": "ceder", "aviso": "A4", "rectifica": "A2", "de": "p2", "a": "p4", "cantidad": 400}]}, PUB)
    return r


def test_paso1_vista_compacta_es_la_del_ejemplo():
    est = reproducir(armar_historia(1))
    assert vista_compacta(est) == "\n".join([
        "PERSONAS: p1 Ana Pérez DNI 11111111; p2 Luis Gómez DNI 22222222",
        "CARGOS: p1 gerente titular",
        "SOCIOS: p1 [500]; p2 [500]",
        "SEDE: Mariano Acha 3246, CABA · CAPITAL: 10000 (1000 cuotas de 10)",
        "PLAZO: 99 años · CIERRE: 30/04 · SINDICATURA: desconocida",
        'OBJETO: [ref A1] "comercialización de productos ópticos"'])
    assert est.fecha_constitucion == "2011-05-12" and est.advertencias == []


def test_paso2_cesiones_y_cambio_de_gerente():
    est = reproducir(armar_historia(2))
    assert {est.personas[i]["name"]: s["cantidad"] for i, s in est.socios.items()} == {"Pedro Sosa": 500, "María Ruiz": 500}
    assert _nombres(est, [c["persona"] for c in est.cargos]) == ["María Ruiz"]
    assert est.datos["sede"]["valor"] == "Av. Cabildo 2244, CABA" and est.datos["sede"]["fecha_acto"] == "2013-05-29"
    assert len(est.personas) == 4 and est.personas["p1"]["profession"] == "empresaria"   # Ana sigue registrada con sus datos
    assert est.advertencias == []


def test_paso3_un_acto_viejo_publicado_tarde_no_pisa_lo_vigente():
    est = reproducir(armar_historia(3))
    assert est.datos["sede"]["valor"] == "Av. Cabildo 2244, CABA"            # Santa Fe es de 2012, la sede vigente es de 2013
    historia = linea_de_tiempo(est)
    assert "Santa Fe 100" in historia                                      # pero queda en la historia por fecha de acto
    assert historia.index("Santa Fe 100") < historia.index("sede: Av. Cabildo 2244")


def test_paso4_rectificacion_reemplaza_la_cesion_y_se_rehace_todo():
    est = reproducir(armar_historia(4))
    assert {est.personas[i]["name"]: s["cantidad"] for i, s in est.socios.items()} == {"Luis Gómez": 100, "Pedro Sosa": 500, "María Ruiz": 400}
    assert est.advertencias == []                                         # suma 1000 = cuotas del capital


def test_la_misma_persona_por_dni_no_se_duplica():
    r = armar_historia(1)
    r.agregar({"personas_nuevas": [{"alias": "n1", "name": "A. Pérez", "dni": 11111111, "nationality": "argentina"}],
               "operaciones": [{"op": "designar", "aviso": "A2", "fecha_acto": "2012-01-01", "persona": "n1", "cargo": "apoderado"}]}, PUB)
    assert len(r.personas) == 2 and r.personas["p1"]["nationality"] == "argentina"


def test_cesion_sin_cantidad_deja_tenencias_sin_determinar_y_avisa():
    r = armar_historia(1)
    r.agregar({"personas_nuevas": [{"alias": "n1", "name": "Pedro Sosa"}],
               "operaciones": [{"op": "ceder", "aviso": "A2", "fecha_acto": "2012-08-02", "de": "p1", "a": "n1"}]}, PUB)
    est = reproducir(r)
    assert est.socios["p1"]["cantidad"] is None and est.socios["p3"]["cantidad"] is None
    assert any("sin cantidad" in a for a in est.advertencias)


def test_operaciones_inconsistentes_se_avisan_y_no_rompen():
    r = armar_historia(1)
    r.agregar({"operaciones": [
        {"op": "cesar", "aviso": "A2", "fecha_acto": "2012-08-02", "persona": "p2", "cargo": "gerente"},          # Luis no era gerente
        {"op": "designar", "aviso": "A2", "fecha_acto": "2012-08-02", "persona": "p9", "cargo": "gerente"},       # persona inexistente
        {"op": "ceder", "aviso": "A2", "fecha_acto": "2012-08-03", "de": "p2", "a": "p1", "cantidad": 900}]}, PUB)   # cede más de lo que tiene
    est = reproducir(r)
    texto = " | ".join(est.advertencias)
    assert "no tenía ese cargo" in texto and "persona desconocida (p9)" in texto and "solo tenía 500" in texto


def test_rectificacion_sin_operacion_equivalente_avisa_y_agrega():
    r = armar_historia(2)
    r.agregar({"operaciones": [{"op": "cambiar_plazo", "aviso": "A4", "rectifica": "A2", "plazo_anios": 50, "fecha_acto": "2012-08-02"}]}, PUB)
    assert any("no hay una operación equivalente" in a for a in reproducir(r).advertencias)


def test_objeto_agrega_y_sin_efecto_no_cambia_nada():
    r = armar_historia(1)
    r.agregar({"operaciones": [{"op": "cambiar_objeto", "aviso": "A2", "fecha_acto": "2014-01-01", "objeto": "También lentes.", "objeto_modo": "agrega"},
                               {"op": "sin_efecto", "aviso": "A3"}]}, PUB)
    est = reproducir(r)
    assert est.datos["objeto"]["valor"] == "comercialización de productos ópticos También lentes." and est.datos["objeto"]["aviso"] == "A2"


def test_se_reproduce_siempre_igual_aunque_los_avisos_lleguen_en_otro_orden():
    a = armar_historia(3)
    est1 = reproducir(a)
    a.ops.reverse()                                                        # el orden de llegada no cambia el resultado si las fechas difieren
    est2 = reproducir(a)
    assert est1.datos == est2.datos and est1.socios == est2.socios
