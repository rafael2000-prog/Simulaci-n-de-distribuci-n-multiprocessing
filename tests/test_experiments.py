"""Pruebas para generación del plan experimental, métricas y exportación CSV."""

from __future__ import annotations

import csv
import tempfile
import unittest
from pathlib import Path

from src.config import cargar_configuracion
from src.experiments import (
    COLUMNAS_CSV_EXPERIMENTOS,
    construir_registro_experimento,
    exportar_registros_csv,
    generar_plan_experimentos,
    obtener_info_entorno,
    resumir_resultados_experimentales,
)
from src.metrics import calcular_comparacion_rendimiento
from src.parallel import (
    EstadoEjecucion,
    ModoEjecucion,
    ejecutar_multiproceso_completo,
    ejecutar_secuencial_completo,
)


RAIZ_PROYECTO = Path(__file__).resolve().parent.parent
RUTA_JSON = RAIZ_PROYECTO / "caso_distribucion.json"


class TestExperimentos(unittest.TestCase):
    def test_plan_oficial_tiene_18_ejecuciones_exactas(self) -> None:
        plan = generar_plan_experimentos()
        self.assertEqual(len(plan), 18)

        conteos = {}
        for caso in plan:
            clave = (caso.dias, caso.modo, caso.trabajadores)
            conteos[clave] = conteos.get(clave, 0) + 1
            self.assertEqual(caso.semilla, 2026)
            self.assertEqual(caso.lote, 100)
            self.assertEqual(caso.probabilidad, 0.10)
            self.assertEqual(caso.demora, 20)

        esperado = {
            (10_000, ModoEjecucion.SECUENCIAL, None): 3,
            (10_000, ModoEjecucion.MULTIPROCESO, 1): 3,
            (10_000, ModoEjecucion.MULTIPROCESO, 2): 3,
            (100_000, ModoEjecucion.SECUENCIAL, None): 3,
            (100_000, ModoEjecucion.MULTIPROCESO, 1): 3,
            (100_000, ModoEjecucion.MULTIPROCESO, 2): 3,
        }
        self.assertEqual(conteos, esperado)

    def test_exportar_csv_y_resumen_estadistico(self) -> None:
        cfg = cargar_configuracion(RUTA_JSON).con_parametros(
            dias=100,
            tamano_lote=50,
            semilla_base=2026,
        )
        res_seq = ejecutar_secuencial_completo(cfg)
        res_mp2 = ejecutar_multiproceso_completo(cfg.con_parametros(trabajadores=2))

        reg_seq = construir_registro_experimento(res_seq, repeticion=1)
        reg_mp2 = construir_registro_experimento(res_mp2, repeticion=1)

        with tempfile.TemporaryDirectory() as tmp_dir:
            ruta_csv = Path(tmp_dir) / "experimentos.csv"
            exportar_registros_csv([reg_seq, reg_mp2], ruta_csv)
            self.assertTrue(ruta_csv.exists())

            with ruta_csv.open("r", encoding="utf-8", newline="") as f:
                lector = csv.DictReader(f)
                self.assertEqual(tuple(lector.fieldnames or ()), COLUMNAS_CSV_EXPERIMENTOS)
                filas = list(lector)

        self.assertEqual(len(filas), 2)
        self.assertEqual(filas[0]["modo"], "secuencial")
        self.assertEqual(filas[0]["trabajadores"], "N/A")
        self.assertEqual(filas[1]["modo"], "multiproceso")
        self.assertEqual(filas[1]["trabajadores"], "2")
        # Indicadores empresariales idénticos entre secuencial y paralelo.
        self.assertEqual(
            filas[0]["entregas_puntuales_total"],
            filas[1]["entregas_puntuales_total"],
        )
        self.assertEqual(
            filas[0]["jornadas_puntuales_total"],
            filas[1]["jornadas_puntuales_total"],
        )

        resumen = resumir_resultados_experimentales([reg_seq, reg_mp2])
        self.assertEqual(len(resumen), 2)
        self.assertIsNone(resumen[0].aceleramiento)
        self.assertIsNotNone(resumen[1].aceleramiento)
        self.assertIsNotNone(resumen[1].eficiencia)

    def test_calculo_rendimiento_aceleramiento_y_eficiencia(self) -> None:
        comp = calcular_comparacion_rendimiento(
            dias=10_000,
            tiempo_secuencial=2.0,
            tiempo_paralelo=1.25,
            trabajadores=2,
        )
        self.assertAlmostEqual(comp.rendimiento_secuencial_dias_s or 0.0, 5000.0)
        self.assertAlmostEqual(comp.rendimiento_paralelo_dias_s or 0.0, 8000.0)
        self.assertAlmostEqual(comp.aceleramiento or 0.0, 1.6)
        self.assertAlmostEqual(comp.eficiencia or 0.0, 0.8)

    def test_info_entorno_contiene_campos_requeridos(self) -> None:
        info = obtener_info_entorno()
        for clave in (
            "sistema_operativo",
            "cpu",
            "nucleos_fisicos",
            "nucleos_logicos",
            "ram_gb",
            "python",
            "biblioteca_gui",
            "metodo_inicio_mp",
        ):
            self.assertIn(clave, info)
            self.assertTrue(bool(info[clave]))
        self.assertEqual(info["metodo_inicio_mp"], "spawn")


if __name__ == "__main__":
    unittest.main()
