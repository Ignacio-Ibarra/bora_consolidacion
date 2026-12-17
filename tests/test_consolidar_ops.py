"""Pruebas del ciclo del enfoque C con un cliente falso (sin red). Datos sintéticos."""
import json
from types import SimpleNamespace

from consolidacion import consolidar_ops, prompt_ops
from consolidacion.ops import vista_compacta, reproducir, Registro


class ClienteFalso:
    """Devuelve las respuestas ya preparadas, una por llamada, y guarda los mensajes recibidos."""
    def __init__(self, respuestas):
        self.respuestas, self.mensajes = list(respuestas), []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kw):
        self.mensajes.append(kw["messages"])
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(self.respuestas.pop(0))))],
                               usage=SimpleNamespace(prompt_tokens=100, completion_tokens=40))


AVISOS = [
    {"id": "A1", "fecha": "2011-05-24", "rubro": "CONTRATO SRL", "texto": "Constitución ... e. 24/05/2011 N° 60161/11 v. 24/05/2011"},
    {"id": "A2", "fecha": "2013-08-08", "rubro": "MODIFICACIONES SRL", "texto": "Cesión ... e. 08/08/2013 N° 59644/13 v. 08/08/2013"},
]
R1 = {"personas_nuevas": [{"alias": "n1", "name": "Ana Pérez", "dni": 11111111}, {"alias": "n2", "name": "Luis Gómez"}],
      "operaciones": [{"op": "constituir", "aviso": "A1", "fecha_acto": "2011-05-12", "sede": "Calle 1, CABA", "capital": {"monto": 1000, "cuotas": 100, "valor_nominal": 10}},
                      {"op": "suscribir", "aviso": "A1", "persona": "n1", "cantidad": 50}, {"op": "suscribir", "aviso": "A1", "persona": "n2", "cantidad": 50}]}
R2 = {"personas_nuevas": [{"alias": "n1", "name": "Pedro Sosa"}],
      "operaciones": [{"op": "ceder", "aviso": "A2", "fecha_acto": "2012-08-02", "de": "p1", "a": "n1", "cantidad": 50}]}


def test_numero_publicacion():
    assert prompt_ops.numero_publicacion("... e. 24/05/2022 N° 36513/22 v. 24/05/2022") == "36513/22"
    assert prompt_ops.numero_publicacion("sin pie") is None


def test_mensaje_de_usuario_lleva_estado_avisos_aplicados_y_texto_nuevo():
    est = reproducir(_registro_con_r1())
    msg = prompt_ops.armar_mensaje_usuario(vista_compacta(est), [{"id": "A1", "fecha": "2011-05-24", "rubro": "CONTRATO SRL", "nro": "60161/11"}], [AVISOS[1]])
    assert "=== ESTADO ACTUAL ===\nPERSONAS: p1 Ana Pérez DNI 11111111" in msg
    assert "A1 (publicado 24/05/2011, N° 60161/11)" in msg and "=== AVISO NUEVO | id A2 | rubro MODIFICACIONES SRL | publicado 08/08/2013 ===" in msg
    assert prompt_ops.armar_mensaje_usuario(None, [], [AVISOS[0]]).startswith("=== ESTADO ACTUAL ===\nVACIO")


def _registro_con_r1():
    r = Registro()
    r.agregar(R1, {"A1": "2011-05-24"})
    return r


def test_ciclo_completo_con_cliente_falso(tmp_path):
    cliente = ClienteFalso([R1, R2])
    res = consolidar_ops.correr(AVISOS, 1, tmp_path, etiqueta="prueba", cliente=cliente)
    est = res["estado"]
    assert {est.personas[i]["name"]: s["cantidad"] for i, s in est.socios.items()} == {"Luis Gómez": 50, "Pedro Sosa": 50}
    # el segundo llamado recibió el estado compacto del primero y el número de publicación del aviso ya aplicado
    segundo_usuario = cliente.mensajes[1][1]["content"]
    assert "p1 Ana Pérez DNI 11111111" in segundo_usuario and "N° 60161/11" in segundo_usuario
    # primer llamado: estado vacío
    assert "VACIO" in cliente.mensajes[0][1]["content"]
    carpeta = tmp_path / "prueba"
    assert {p.name for p in carpeta.glob("paso*")} >= {"paso1_prompt.txt", "paso1_respuesta.json", "paso1_estado.json", "paso2_estado.json", "paso2_avisos.json"}
    assert json.loads((carpeta / "registro.json").read_text(encoding="utf-8"))["personas"]["p3"]["name"] == "Pedro Sosa"
    assert res["tokens_in"] == 200 and res["tokens_out"] == 80 and len(res["estados"]) == 2


def test_una_corrida_nueva_borra_los_pasos_de_la_anterior(tmp_path):
    consolidar_ops.correr(AVISOS, 1, tmp_path, etiqueta="x", cliente=ClienteFalso([R1, R2]))
    consolidar_ops.correr(AVISOS, 2, tmp_path, etiqueta="x", cliente=ClienteFalso([{"personas_nuevas": [], "operaciones": [{"op": "sin_efecto", "aviso": "A1"}]}]))
    assert not (tmp_path / "x" / "paso2_estado.json").exists()


def test_el_esquema_se_puede_mandar_a_gemini():
    e = consolidar_ops.esquema()
    assert "discriminator" not in json.dumps(e) and "oneOf" not in json.dumps(e)
    assert "ceder" in json.dumps(e)
