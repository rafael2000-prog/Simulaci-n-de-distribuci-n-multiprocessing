"""Pruebas de validación de entradas GUI y cierre seguro con trabajadores activos."""

from __future__ import annotations

import multiprocessing
import time
import tkinter as tk
import unittest
from pathlib import Path

from src.config import ConfiguracionError, cargar_configuracion
from src.experiments import generar_plan_experimentos
from src.gui import AplicacionSimulacionGUI, parsear_y_validar_parametros_gui
from src.parallel import EstadoEjecucion


RAIZ_PROYECTO = Path(__file__).resolve().parent.parent
RUTA_JSON = RAIZ_PROYECTO / "caso_distribucion.json"


def _display_tkinter_disponible() -> bool:
    try:
        root = tk.Tk()
        root.withdraw()
        root.update_idletasks()
        root.destroy()
        return True
    except tk.TclError:
        return False


class TestValidacionParametrosGUI(unittest.TestCase):
    def setUp(self) -> None:
        self.config_base = cargar_configuracion(RUTA_JSON)
        self.valores_validos = {
            "dias": "10000",
            "semilla_base": "2026",
            "trabajadores": "2",
            "tamano_lote": "100",
            "probabilidad_incidente": "0.1",
            "demora_incidente_minutos": "20",
        }

    def test_parametros_validos_incluyendo_extremos(self) -> None:
        cfg = parsear_y_validar_parametros_gui(
            self.config_base,
            {
                **self.valores_validos,
                "dias": "1",
                "semilla_base": "0",
                "trabajadores": "1",
                "tamano_lote": "1",
                "probabilidad_incidente": "0",
                "demora_incidente_minutos": "0",
            },
        )
        self.assertEqual(cfg.dias, 1)
        self.assertEqual(cfg.semilla_base, 0)
        self.assertEqual(cfg.probabilidad_incidente, 0.0)
        self.assertEqual(cfg.demora_incidente_minutos, 0)

        cfg_p1 = parsear_y_validar_parametros_gui(
            self.config_base,
            {**self.valores_validos, "probabilidad_incidente": "1,0"},
        )
        self.assertEqual(cfg_p1.probabilidad_incidente, 1.0)

    def test_entradas_invalidas_lanzan_error_descriptivo(self) -> None:
        casos_invalidos = [
            {"dias": "0"},
            {"dias": "-10"},
            {"dias": "mil"},
            {"dias": ""},
            {"semilla_base": "-1"},
            {"trabajadores": "0"},
            {"tamano_lote": "0"},
            {"probabilidad_incidente": "-0.01"},
            {"probabilidad_incidente": "1.01"},
            {"probabilidad_incidente": "alta"},
            {"demora_incidente_minutos": "-5"},
            {"demora_incidente_minutos": "12.5"},
        ]
        for cambio in casos_invalidos:
            with self.subTest(cambio=cambio):
                datos = {**self.valores_validos, **cambio}
                with self.assertRaises(ConfiguracionError):
                    parsear_y_validar_parametros_gui(self.config_base, datos)


@unittest.skipUnless(_display_tkinter_disponible(), "No hay servidor gráfico disponible para Tkinter")
class TestInterfazGraficaTkinter(unittest.TestCase):
    def tearDown(self) -> None:
        self.assertEqual(multiprocessing.active_children(), [])

    def test_cierre_ventana_con_trabajadores_activos_no_deja_procesos_vivos(self) -> None:
        """Sección 7.4: cerrar la ventana con workers activos cierra todo limpiamente."""
        root = tk.Tk()
        root.withdraw()
        app = AplicacionSimulacionGUI(root, ruta_json=RUTA_JSON)

        app._vars_parametros["dias"].set("200000")
        app._vars_parametros["tamano_lote"].set("100")
        app._vars_parametros["trabajadores"].set("2")

        app._iniciar_multiproceso()
        self.assertTrue(app.esta_ejecutando)

        # Permitir que el bucle procese algunos eventos mientras los workers arrancan.
        t_inicio = time.perf_counter()
        while time.perf_counter() - t_inicio < 0.35 and app.esta_ejecutando:
            root.update()
            time.sleep(0.01)

        # Simular cierre de ventana con trabajadores activos.
        app._al_cerrar_ventana()

        self.assertEqual(multiprocessing.active_children(), [])

    def test_ejecucion_secuencial_y_multiproceso_en_gui_actualiza_comparacion(self) -> None:
        """Ejecuta ambos modos desde la GUI y comprueba equivalencia y bloqueo de controles."""
        root = tk.Tk()
        root.withdraw()
        app = AplicacionSimulacionGUI(root, ruta_json=RUTA_JSON)

        try:
            app._vars_parametros["dias"].set("150")
            app._vars_parametros["tamano_lote"].set("50")
            app._vars_parametros["trabajadores"].set("2")

            app._iniciar_secuencial()
            # Mientras corre, los controles de ejecución deben estar bloqueados.
            self.assertEqual(str(app._btn_secuencial["state"]), "disabled")
            self.assertEqual(str(app._btn_multiproceso["state"]), "disabled")
            self.assertEqual(str(app._btn_cancelar["state"]), "normal")

            limite = time.perf_counter() + 10.0
            while app.esta_ejecutando and time.perf_counter() < limite:
                root.update()
                time.sleep(0.005)
            root.update()

            self.assertFalse(app.esta_ejecutando)
            self.assertIsNotNone(app._ultimo_secuencial)
            assert app._ultimo_secuencial is not None
            self.assertEqual(app._ultimo_secuencial.estado, EstadoEjecucion.COMPLETADA)

            app._iniciar_multiproceso()
            limite = time.perf_counter() + 10.0
            while app.esta_ejecutando and time.perf_counter() < limite:
                root.update()
                time.sleep(0.005)
            root.update()

            self.assertFalse(app.esta_ejecutando)
            self.assertIsNotNone(app._ultimo_multiproceso)
            assert app._ultimo_multiproceso is not None
            self.assertEqual(app._ultimo_multiproceso.estado, EstadoEjecucion.COMPLETADA)
            self.assertEqual(
                app._ultimo_secuencial.acumulador,
                app._ultimo_multiproceso.acumulador,
            )
            self.assertEqual(len(app.historial), 2)
        finally:
            app._al_cerrar_ventana()

    def test_cancelacion_en_gui_y_plan_experimentos_pequeno(self) -> None:
        """Verifica cancelación desde la GUI (sin sobrescribir referencia) y mini batería."""
        root = tk.Tk()
        root.withdraw()
        app = AplicacionSimulacionGUI(root, ruta_json=RUTA_JSON)

        try:
            # 1) Cancelación en vivo en multiproceso
            app._vars_parametros["dias"].set("150000")
            app._vars_parametros["tamano_lote"].set("100")
            app._vars_parametros["trabajadores"].set("2")
            app._iniciar_multiproceso()

            # Intentar iniciar secuencial superpuesto debe ignorarse.
            coordinador_original = app.coordinador_activo
            app._iniciar_secuencial()
            self.assertIs(app.coordinador_activo, coordinador_original)

            t0 = time.perf_counter()
            while time.perf_counter() - t0 < 0.25 and app.esta_ejecutando:
                root.update()
                time.sleep(0.01)

            app._solicitar_cancelacion()
            limite = time.perf_counter() + 8.0
            while app.esta_ejecutando and time.perf_counter() < limite:
                root.update()
                time.sleep(0.01)
            root.update()

            self.assertFalse(app.esta_ejecutando)
            self.assertIsNotNone(app._ultimo_resultado)
            assert app._ultimo_resultado is not None
            self.assertEqual(app._ultimo_resultado.estado, EstadoEjecucion.CANCELADA)
            self.assertIsNone(app._ultimo_multiproceso)
            self.assertEqual(multiprocessing.active_children(), [])

            # 2) Mini batería experimental usando el mismo mecanismo de la GUI
            mini_plan = generar_plan_experimentos(tamanos=(50,), repeticiones=1, lote=25)
            app.iniciar_plan_experimentos(mini_plan)
            limite = time.perf_counter() + 15.0
            while (app.esta_ejecutando or app._cola_experimentos) and time.perf_counter() < limite:
                root.update()
                time.sleep(0.01)
            root.update()

            # 1 cancelada previa + 3 corridas completas del mini plan
            self.assertEqual(len(app.historial), 4)
            self.assertIsNotNone(app._ultimo_secuencial)
            self.assertIsNotNone(app._ultimo_multiproceso)

            # 3) Inspección al seleccionar una corrida del historial y validación en vivo
            app._inspeccionar_corrida(1)
            self.assertIsNotNone(app._detalle_jornada_actual)
            assert app._detalle_jornada_actual is not None
            self.assertEqual(len(app._detalle_jornada_actual.rutas), 2)

            # Validación en campo: al introducir dato inválido se bloquea ejecución
            app._vars_parametros["dias"].set("0")
            root.update()
            self.assertEqual(str(app._btn_secuencial["state"]), "disabled")
            self.assertEqual(str(app._btn_multiproceso["state"]), "disabled")
            self.assertIn("dias", app._campos_invalidos)

            # Al restaurar un dato válido, vuelve a habilitarse
            app._vars_parametros["dias"].set("100")
            root.update()
            self.assertEqual(str(app._btn_secuencial["state"]), "normal")
            self.assertEqual(str(app._btn_multiproceso["state"]), "normal")
            self.assertEqual(app._campos_invalidos, {})
        finally:
            app._al_cerrar_ventana()


if __name__ == "__main__":
    unittest.main()
