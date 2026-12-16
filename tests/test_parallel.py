"""Pruebas de validación para ejecución multiproceso, equivalencia, cancelación y errores."""

from __future__ import annotations

import multiprocessing
import os
import queue
import time
import unittest
from pathlib import Path
from typing import Any

from src.config import cargar_configuracion
from src.metrics import acumuladores_son_equivalentes
from src.models import AcumuladorGlobal, ConfiguracionCaso
from src.parallel import (
    CentinelaFin,
    CoordinadorMultiproceso,
    CoordinadorSecuencial,
    EstadoEjecucion,
    MensajeInicioTrabajador,
    MensajeResultadoLote,
    MensajeSalidaTrabajador,
    ModoEjecucion,
    TareaLote,
    ejecutar_multiproceso_completo,
    ejecutar_secuencial_completo,
    ejecutar_trabajador,
)
from src.simulation import SimuladorDistribucion


RAIZ_PROYECTO = Path(__file__).resolve().parent.parent
RUTA_JSON = RAIZ_PROYECTO / "caso_distribucion.json"


# ---------------------------------------------------------------------------
# Funciones trabajadoras auxiliares (nivel de módulo para compatibilidad spawn)
# ---------------------------------------------------------------------------


def trabajador_con_excepcion(
    trabajador_idx: int,
    config: ConfiguracionCaso,
    cola_tareas: Any,
    cola_resultados: Any,
    evento_cancelacion: Any,
) -> None:
    """Simula un trabajador que falla lanzando una excepción controlada."""
    # Pasa una configuración inválida al protocolo real de ejecutar_trabajador
    # para que falle al procesar el primer lote, sin depender de cuál worker lo tome.
    del config
    ejecutar_trabajador(
        trabajador_idx,
        None,  # type: ignore[arg-type]
        cola_tareas,
        cola_resultados,
        evento_cancelacion,
    )


def trabajador_salida_abrupta(
    trabajador_idx: int,
    config: ConfiguracionCaso,
    cola_tareas: Any,
    cola_resultados: Any,
    evento_cancelacion: Any,
) -> None:
    """Simula una terminación inesperada del trabajador con código != 0."""
    if trabajador_idx == 0:
        os._exit(2)
    ejecutar_trabajador(
        trabajador_idx,
        config,
        cola_tareas,
        cola_resultados,
        evento_cancelacion,
    )


def trabajador_duplica_lote(
    trabajador_idx: int,
    config: ConfiguracionCaso,
    cola_tareas: Any,
    cola_resultados: Any,
    evento_cancelacion: Any,
) -> None:
    """Envía dos veces el mismo lote para comprobar la detección de duplicados."""
    pid = os.getpid()
    cola_resultados.put(MensajeInicioTrabajador(trabajador_idx=trabajador_idx, pid=pid))
    simulador = SimuladorDistribucion(config)
    try:
        tarea = cola_tareas.get(timeout=2.0)
    except queue.Empty:
        tarea = CentinelaFin()

    if isinstance(tarea, TareaLote):
        acc = simulador.simular_lote(range(tarea.inicio_dia, tarea.fin_dia))
        msg = MensajeResultadoLote(
            lote_id=tarea.lote_id,
            trabajador_idx=trabajador_idx,
            pid=pid,
            inicio_dia=tarea.inicio_dia,
            fin_dia=tarea.fin_dia,
            acumulador=acc,
        )
        cola_resultados.put(msg)
        cola_resultados.put(msg)

    cola_resultados.put(
        MensajeSalidaTrabajador(
            trabajador_idx=trabajador_idx,
            pid=pid,
            lotes_procesados=1,
            dias_procesados=0,
            cancelado=evento_cancelacion.is_set(),
        )
    )
    cola_resultados.close()
    cola_resultados.join_thread()


class TestMultiprocessingValidacion(unittest.TestCase):
    def setUp(self) -> None:
        self.config_base = cargar_configuracion(RUTA_JSON)

    def tearDown(self) -> None:
        # Garantizar que ninguna prueba deje procesos trabajadores huérfanos.
        self.assertEqual(multiprocessing.active_children(), [])

    def test_equivalencia_exacta_secuencial_vs_multiproceso_1_y_2_trabajadores(self) -> None:
        """Sección 7.2: conteos exactos y medias equivalentes para 1 y 2 trabajadores."""
        cfg_base = self.config_base.con_parametros(
            dias=600,
            semilla_base=2026,
            tamano_lote=75,
        )
        res_seq = ejecutar_secuencial_completo(cfg_base)
        res_mp1 = ejecutar_multiproceso_completo(cfg_base.con_parametros(trabajadores=1))
        res_mp2 = ejecutar_multiproceso_completo(cfg_base.con_parametros(trabajadores=2))

        self.assertEqual(res_seq.estado, EstadoEjecucion.COMPLETADA)
        self.assertEqual(res_mp1.estado, EstadoEjecucion.COMPLETADA)
        self.assertEqual(res_mp2.estado, EstadoEjecucion.COMPLETADA)

        # Evidencia de ejecución en procesos independientes.
        pid_principal = os.getpid()
        self.assertEqual(len(res_mp1.pids_trabajadores), 1)
        self.assertEqual(len(res_mp2.pids_trabajadores), 2)
        self.assertEqual(len(set(res_mp2.pids_trabajadores)), 2)
        for pid in res_mp1.pids_trabajadores + res_mp2.pids_trabajadores:
            self.assertNotEqual(pid, pid_principal)

        for res_par in (res_mp1, res_mp2):
            self.assertTrue(
                acumuladores_son_equivalentes(res_seq.acumulador, res_par.acumulador)
            )
            # Conteos y acumuladores enteros idénticos.
            self.assertEqual(
                res_seq.acumulador.dias_completados,
                res_par.acumulador.dias_completados,
            )
            self.assertEqual(
                res_seq.acumulador.entregas_puntuales,
                res_par.acumulador.entregas_puntuales,
            )
            self.assertEqual(
                res_seq.acumulador.entregas_tardias,
                res_par.acumulador.entregas_tardias,
            )
            self.assertEqual(
                res_seq.acumulador.jornadas_completamente_puntuales,
                res_par.acumulador.jornadas_completamente_puntuales,
            )
            self.assertEqual(
                res_seq.acumulador.retraso_total_minutos,
                res_par.acumulador.retraso_total_minutos,
            )
            self.assertEqual(res_seq.acumulador.por_ruta, res_par.acumulador.por_ruta)

            # Medias equivalentes dentro de tolerancia explícita (1e-9).
            assert res_seq.resumen.entregas_puntuales_pct is not None
            assert res_par.resumen.entregas_puntuales_pct is not None
            assert res_seq.resumen.jornadas_puntuales_pct is not None
            assert res_par.resumen.jornadas_puntuales_pct is not None
            assert res_seq.resumen.retraso_promedio_minutos is not None
            assert res_par.resumen.retraso_promedio_minutos is not None
            assert res_seq.resumen.costo_promedio_diario_usd is not None
            assert res_par.resumen.costo_promedio_diario_usd is not None

            self.assertAlmostEqual(
                res_seq.resumen.entregas_puntuales_pct,
                res_par.resumen.entregas_puntuales_pct,
                delta=1e-9,
            )
            self.assertAlmostEqual(
                res_seq.resumen.jornadas_puntuales_pct,
                res_par.resumen.jornadas_puntuales_pct,
                delta=1e-9,
            )
            self.assertAlmostEqual(
                res_seq.resumen.retraso_promedio_minutos,
                res_par.resumen.retraso_promedio_minutos,
                delta=1e-9,
            )
            self.assertAlmostEqual(
                res_seq.resumen.costo_promedio_diario_usd,
                res_par.resumen.costo_promedio_diario_usd,
                delta=1e-9,
            )

    def test_dias_no_divisibles_por_lote_en_multiproceso(self) -> None:
        """Sección 7.3: 23 días con lotes de 10 -> 23 jornadas y 276 entregas exactas."""
        cfg = self.config_base.con_parametros(
            dias=23,
            tamano_lote=10,
            semilla_base=2026,
            trabajadores=2,
        )
        res_seq = ejecutar_secuencial_completo(cfg)
        res_mp = ejecutar_multiproceso_completo(cfg)

        self.assertEqual(res_mp.estado, EstadoEjecucion.COMPLETADA)
        self.assertEqual(res_mp.lotes_totales, 3)
        self.assertEqual(res_mp.lotes_completados, 3)
        self.assertEqual(res_mp.acumulador.dias_completados, 23)
        self.assertEqual(
            res_mp.acumulador.entregas_puntuales + res_mp.acumulador.entregas_tardias,
            276,
        )
        self.assertEqual(res_seq.acumulador, res_mp.acumulador)

    def test_probabilidades_cero_y_uno_equivalentes_y_mismos_sorteos(self) -> None:
        """Sección 7.4: p=0 y p=1 equivalentes en ambos modos y manteniendo 3 sorteos."""
        for prob in (0.0, 1.0):
            cfg = self.config_base.con_parametros(
                dias=120,
                tamano_lote=30,
                trabajadores=2,
                probabilidad_incidente=prob,
            )
            res_seq = ejecutar_secuencial_completo(cfg)
            res_mp = ejecutar_multiproceso_completo(cfg)
            self.assertEqual(res_seq.acumulador, res_mp.acumulador)

        # Con demora=0, p=0 y p=1 deben producir resultados exactamente iguales,
        # confirmando que los tres sorteos se realizan siempre por parada.
        cfg_p0_d0 = self.config_base.con_parametros(
            dias=100,
            tamano_lote=25,
            probabilidad_incidente=0.0,
            demora_incidente_minutos=0,
        )
        cfg_p1_d0 = cfg_p0_d0.con_parametros(probabilidad_incidente=1.0)
        self.assertEqual(
            ejecutar_secuencial_completo(cfg_p0_d0).acumulador,
            ejecutar_secuencial_completo(cfg_p1_d0).acumulador,
        )

    def test_cancelacion_cooperativa_multiproceso_sin_procesos_vivos(self) -> None:
        """Sección 7.4: cancelar en curso recupera avance y cierra todos los procesos."""
        cfg = self.config_base.con_parametros(
            dias=200_000,
            tamano_lote=100,
            trabajadores=2,
        )
        coord = CoordinadorMultiproceso(cfg)
        coord.iniciar()

        # Esperar brevemente hasta observar avance parcial o al menos arranque de workers.
        t_limite = time.perf_counter() + 5.0
        while time.perf_counter() < t_limite:
            sigue = coord.paso()
            progreso = coord.obtener_progreso()
            if not sigue or progreso.dias_completados > 0:
                break
            time.sleep(0.005)

        coord.solicitar_cancelacion()
        resultado = coord.cerrar_ordenadamente(timeout_segundos=5.0)

        self.assertIsNotNone(resultado)
        assert resultado is not None
        self.assertEqual(resultado.estado, EstadoEjecucion.CANCELADA)
        self.assertEqual(resultado.modo, ModoEjecucion.MULTIPROCESO)
        self.assertLess(resultado.acumulador.dias_completados, cfg.dias)
        self.assertIsNone(resultado.resumen.cumple_meta)
        self.assertEqual(coord.procesos_activos, 0)
        self.assertEqual(multiprocessing.active_children(), [])

    def test_cancelacion_cooperativa_secuencial(self) -> None:
        """Cancela ejecución secuencial por bloques preservando jornadas completadas."""
        cfg = self.config_base.con_parametros(dias=50_000, tamano_lote=100)
        coord = CoordinadorSecuencial(cfg)
        coord.iniciar()

        sigue = coord.paso(presupuesto_segundos=0.01)
        self.assertTrue(sigue)
        coord.solicitar_cancelacion()
        resultado = coord.cerrar_ordenadamente()

        self.assertIsNotNone(resultado)
        assert resultado is not None
        self.assertEqual(resultado.estado, EstadoEjecucion.CANCELADA)
        self.assertGreater(resultado.acumulador.dias_completados, 0)
        self.assertLess(resultado.acumulador.dias_completados, cfg.dias)
        self.assertIsNone(resultado.resumen.cumple_meta)

    def test_deteccion_error_en_trabajador(self) -> None:
        """Una excepción en un trabajador marca estado ERROR y cierra todo limpiamente."""
        cfg = self.config_base.con_parametros(dias=200, tamano_lote=50, trabajadores=2)
        res = ejecutar_multiproceso_completo(
            cfg,
            _funcion_trabajador=trabajador_con_excepcion,
        )
        self.assertEqual(res.estado, EstadoEjecucion.ERROR)
        self.assertIsNotNone(res.error_mensaje)
        self.assertIsNone(res.resumen.cumple_meta)
        self.assertEqual(multiprocessing.active_children(), [])

    def test_deteccion_salida_inesperada_trabajador(self) -> None:
        """Una salida abrupta con exitcode != 0 nunca puede mostrarse como completada."""
        cfg = self.config_base.con_parametros(dias=200, tamano_lote=50, trabajadores=2)
        res = ejecutar_multiproceso_completo(
            cfg,
            _funcion_trabajador=trabajador_salida_abrupta,
        )
        self.assertEqual(res.estado, EstadoEjecucion.ERROR)
        self.assertIsNotNone(res.error_mensaje)
        self.assertIn("2", res.error_mensaje or "")
        self.assertIsNone(res.resumen.cumple_meta)
        self.assertEqual(multiprocessing.active_children(), [])

    def test_deteccion_lote_duplicado(self) -> None:
        """El coordinador detecta lotes duplicados y rechaza la ejecución como error."""
        cfg = self.config_base.con_parametros(dias=40, tamano_lote=20, trabajadores=1)
        res = ejecutar_multiproceso_completo(
            cfg,
            _funcion_trabajador=trabajador_duplica_lote,
        )
        self.assertEqual(res.estado, EstadoEjecucion.ERROR)
        self.assertIn("duplicado", (res.error_mensaje or "").lower())
        self.assertEqual(multiprocessing.active_children(), [])


if __name__ == "__main__":
    unittest.main()
