"""Enfoque A: extracción por aviso con un cliente falso (sin red). Datos sintéticos."""
import json
from types import SimpleNamespace

from consolidacion import extraer_actos
from consolidacion.actos import Modificacion

RESP = {"actos": [{"fecha": "2020-01-10", "ceses": [{"persona": {"name": "Ana Pérez"}}],
                   "designaciones": [{"persona": {"name": "Luis Gómez", "dni": 22222222, "special_address": "Calle 1 piso 2, CABA"}, "cargo": "gerente"}],
                   "plazo": {"anios": 99, "plazo_nuevo": "noventa y nueve años"}, "sindicatura": {"tiene_sindicatura": False}}]}


class ClienteFalso:
    def __init__(self):
        self.llamadas = 0
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kw):
        self.llamadas += 1
        assert kw["messages"][1]["content"].startswith("TEXTO")
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(RESP)))],
                               usage=SimpleNamespace(prompt_tokens=100, completion_tokens=40))


def test_esquema_acepta_la_respuesta():
    m = Modificacion.model_validate(RESP)
    assert m.actos[0].designaciones[0].persona.special_address == "Calle 1 piso 2, CABA"
    assert m.actos[0].ceses[0].cargo is None
    assert "oneOf" not in json.dumps(extraer_actos.esquema())


def test_correr_guarda_por_aviso_y_no_repite(tmp_path):
    c = ClienteFalso()
    avisos = [{"id": "A1", "texto": "TEXTO uno"}, {"id": "A2", "texto": "TEXTO dos"}]
    r = extraer_actos.correr(avisos, tmp_path, etiqueta="t", cliente=c)
    assert c.llamadas == 2 and r["tokens_in"] == 200 and set(r["resultados"]) == {"A1", "A2"}
    assert (tmp_path / "t" / "A1.json").exists()
    extraer_actos.correr(avisos, tmp_path, etiqueta="t", cliente=c)      # todo en caché
    assert c.llamadas == 2
    extraer_actos.correr(avisos, tmp_path, etiqueta="t", cliente=c, rehacer=True)
    assert c.llamadas == 4
