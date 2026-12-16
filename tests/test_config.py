"""Pruebas para la carga y validación de la configuración JSON."""

import json
import tempfile
import unittest
from pathlib import Path

from src.config import ConfiguracionError, cargar_configuracion, parsear_hora_a_minutos


RAIZ_PROYECTO = Path(__file__).resolve().parent.parent


class TestConfiguracion(unittest.TestCase):
    def test_cargar_caso_distribucion_base(self) -> None:
        config = cargar_configuracion(RAIZ_PROYECTO / "caso_distribucion.json")
        self.assertEqual(config.hora_salida_minutos, 480)
        self.assertEqual(config.hora_limite_minutos, 720)
        self.assertEqual(config.dias, 10000)
        self.assertEqual(config.semilla_base, 2026)
        self.assertEqual(config.trabajadores, 2)
        self.assertEqual(config.tamano_lote, 100)
        self.assertEqual(len(config.rutas), 2)
        self.assertEqual(config.total_entregas_por_jornada, 12)

    def test_archivo_inexistente_lanza_error(self) -> None:
        with self.assertRaises(ConfiguracionError):
            cargar_configuracion(RAIZ_PROYECTO / "no_existe.json")

    def test_parseo_hora_invalida(self) -> None:
        with self.assertRaises(ConfiguracionError):
            parsear_hora_a_minutos("25:00", "hora_salida")
        with self.assertRaises(ConfiguracionError):
            parsear_hora_a_minutos("08-00", "hora_salida")

    def test_parametros_invalidos_en_json(self) -> None:
        datos_base = json.loads(
            (RAIZ_PROYECTO / "caso_distribucion.json").read_text(encoding="utf-8")
        )
        datos_base["probabilidad_incidente"] = 1.5

        with tempfile.TemporaryDirectory() as tmp_dir:
            ruta = Path(tmp_dir) / "invalido.json"
            ruta.write_text(json.dumps(datos_base), encoding="utf-8")
            with self.assertRaises(ConfiguracionError):
                cargar_configuracion(ruta)


if __name__ == "__main__":
    unittest.main()
