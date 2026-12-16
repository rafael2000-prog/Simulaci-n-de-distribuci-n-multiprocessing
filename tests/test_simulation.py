"""Pruebas de validación para la simulación secuencial y métricas."""

import unittest
from pathlib import Path

from src.config import cargar_configuracion
from src.metrics import calcular_resumen
from src.models import AcumuladorGlobal, ConfiguracionCaso, Parada, RutaVehiculo
from src.simulation import SimuladorDistribucion, generar_lotes


RAIZ_PROYECTO = Path(__file__).resolve().parent.parent


class TestSimulacionSecuencial(unittest.TestCase):
    def test_ruta_pequena_predeterminada_con_limite_exacto_y_tardanza(self) -> None:
        """Verifica reloj, puntualidad exacta a las 12:00, retraso y costo diario."""
        # Salida 08:00 (480), límite 12:00 (720).
        # V1: parada 1 -> 100 viaje + 140 descarga = 240 min -> termina 12:00 (puntual).
        # V1: parada 2 -> 10 viaje + 10 descarga = 20 min -> termina 12:20 (tardía, 20 min retraso).
        config = ConfiguracionCaso(
            descripcion="Caso controlado",
            hora_salida_minutos=480,
            hora_limite_minutos=720,
            descarga_min_minutos=10,
            descarga_max_minutos=10,
            probabilidad_incidente=0.0,
            demora_incidente_minutos=20,
            costo_vehiculo_usd=60.0,
            penalizacion_entrega_tardia_usd=15.0,
            meta_jornadas_puntuales=0.95,
            dias=1,
            semilla_base=100,
            trabajadores=1,
            tamano_lote=1,
            rutas=(
                RutaVehiculo(
                    vehiculo_id="V1",
                    paradas=(
                        Parada("C1", "DEP", 230, 230),
                        Parada("C2", "C1", 10, 10),
                    ),
                ),
            ),
        )
        simulador = SimuladorDistribucion(config)
        jornada = simulador.simular_jornada(0)

        self.assertEqual(jornada.entregas_puntuales, 1)
        self.assertEqual(jornada.entregas_tardias, 1)
        self.assertEqual(jornada.retraso_total_minutos, 20)
        self.assertEqual(jornada.costo_total_usd, 75.0)
        self.assertFalse(jornada.jornada_puntual)

    def test_ruta_pequena_con_incidente_forzado_y_dos_vehiculos(self) -> None:
        """Verifica manualmente reloj, incidente (p=1), retraso y costo con dos vehículos."""
        # Salida 08:00 (480), límite 12:00 (720), descarga fija 10, demora incidente 20 (p=1).
        # V1: parada 1 -> 210 viaje + 20 incidente + 10 descarga = 240 min -> 12:00 (puntual, retraso 0).
        # V1: parada 2 -> 5 viaje + 20 incidente + 10 descarga = 35 min -> 12:35 (tardía, retraso 35).
        # V2: parada 1 -> 100 viaje + 20 incidente + 10 descarga = 130 min -> 10:10 (puntual, retraso 0).
        # Costo diario = 2 * 60 + 1 * 15 = 135 USD.
        config = ConfiguracionCaso(
            descripcion="Caso controlado con incidente",
            hora_salida_minutos=480,
            hora_limite_minutos=720,
            descarga_min_minutos=10,
            descarga_max_minutos=10,
            probabilidad_incidente=1.0,
            demora_incidente_minutos=20,
            costo_vehiculo_usd=60.0,
            penalizacion_entrega_tardia_usd=15.0,
            meta_jornadas_puntuales=0.95,
            dias=1,
            semilla_base=2026,
            trabajadores=1,
            tamano_lote=1,
            rutas=(
                RutaVehiculo(
                    vehiculo_id="V1",
                    paradas=(
                        Parada("C1", "DEP", 210, 210),
                        Parada("C2", "C1", 5, 5),
                    ),
                ),
                RutaVehiculo(
                    vehiculo_id="V2",
                    paradas=(Parada("C3", "DEP", 100, 100),),
                ),
            ),
        )
        jornada = SimuladorDistribucion(config).simular_jornada(0)

        self.assertEqual(jornada.entregas_puntuales, 2)
        self.assertEqual(jornada.entregas_tardias, 1)
        self.assertEqual(jornada.retraso_total_minutos, 35)
        self.assertEqual(jornada.costo_total_usd, 135.0)
        self.assertFalse(jornada.jornada_puntual)
        self.assertEqual(jornada.por_ruta[0].entregas_tardias, 1)
        self.assertEqual(jornada.por_ruta[1].entregas_tardias, 0)

    def test_dias_no_divisibles_por_lote(self) -> None:
        """23 días con lotes de 10 deben producir 23 jornadas y 276 entregas."""
        config = cargar_configuracion(RAIZ_PROYECTO / "caso_distribucion.json").con_parametros(
            dias=23,
            tamano_lote=10,
        )
        lotes = generar_lotes(config.dias, config.tamano_lote)
        self.assertEqual(lotes, [(0, 10), (10, 20), (20, 23)])

        acumulador = SimuladorDistribucion(config).ejecutar_secuencial()
        self.assertEqual(acumulador.dias_completados, 23)
        self.assertEqual(
            acumulador.entregas_puntuales + acumulador.entregas_tardias,
            276,
        )

    def test_reproducibilidad_independiente_del_lote(self) -> None:
        """Cambiar el tamaño de lote no debe alterar los resultados para la misma semilla."""
        base = cargar_configuracion(RAIZ_PROYECTO / "caso_distribucion.json").con_parametros(
            dias=50,
            semilla_base=2026,
        )
        res_lote_10 = SimuladorDistribucion(base.con_parametros(tamano_lote=10)).ejecutar_secuencial()
        res_lote_17 = SimuladorDistribucion(base.con_parametros(tamano_lote=17)).ejecutar_secuencial()

        self.assertEqual(res_lote_10, res_lote_17)

    def test_probabilidades_extremas_y_resumen_sin_datos(self) -> None:
        base = cargar_configuracion(RAIZ_PROYECTO / "caso_distribucion.json").con_parametros(
            dias=10,
            tamano_lote=5,
        )
        res_p0 = SimuladorDistribucion(
            base.con_parametros(probabilidad_incidente=0.0)
        ).ejecutar_secuencial()
        res_p1 = SimuladorDistribucion(
            base.con_parametros(probabilidad_incidente=1.0)
        ).ejecutar_secuencial()
        self.assertGreaterEqual(res_p1.retraso_total_minutos, res_p0.retraso_total_minutos)

        vacio = AcumuladorGlobal.vacio(base.rutas)
        resumen_vacio = calcular_resumen(vacio, base)
        self.assertTrue(resumen_vacio.sin_datos)
        self.assertIsNone(resumen_vacio.entregas_puntuales_pct)
        self.assertIsNone(resumen_vacio.cumple_meta)

        resumen_cancelado = calcular_resumen(res_p0, base, cancelada=True)
        self.assertFalse(resumen_cancelado.sin_datos)
        self.assertIsNone(resumen_cancelado.cumple_meta)

    def test_simular_jornada_detallada_coincide_exactamente_con_simular_jornada(self) -> None:
        """El detalle parada por parada debe coincidir exactamente con simular_jornada."""
        cfg = cargar_configuracion(RAIZ_PROYECTO / "caso_distribucion.json").con_parametros(
            dias=30,
            semilla_base=2026,
        )
        sim = SimuladorDistribucion(cfg)
        for id_dia in range(30):
            resumen_dia = sim.simular_jornada(id_dia)
            detalle_dia = sim.simular_jornada_detallada(id_dia)

            self.assertEqual(detalle_dia.id_dia, resumen_dia.id_dia)
            self.assertEqual(detalle_dia.entregas_puntuales, resumen_dia.entregas_puntuales)
            self.assertEqual(detalle_dia.entregas_tardias, resumen_dia.entregas_tardias)
            self.assertEqual(detalle_dia.retraso_total_min, resumen_dia.retraso_total_minutos)
            self.assertEqual(detalle_dia.costo_total_usd, resumen_dia.costo_total_usd)
            self.assertEqual(detalle_dia.jornada_puntual, resumen_dia.jornada_puntual)
            self.assertEqual(len(detalle_dia.rutas), len(resumen_dia.por_ruta))
            for det_r, acc_r in zip(detalle_dia.rutas, resumen_dia.por_ruta):
                self.assertEqual(det_r.vehiculo_id, acc_r.vehiculo_id)
                self.assertEqual(det_r.entregas_puntuales, acc_r.entregas_puntuales)
                self.assertEqual(det_r.entregas_tardias, acc_r.entregas_tardias)
                self.assertEqual(det_r.retraso_total_min, acc_r.retraso_total_minutos)


if __name__ == "__main__":
    unittest.main()
