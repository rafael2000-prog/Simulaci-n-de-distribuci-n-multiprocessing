"""Interfaz gráfica Tkinter (ttk) minimalista para la simulación de distribución urbana."""

from __future__ import annotations

import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Any

from src.config import ConfiguracionError, cargar_configuracion, validar_configuracion
from src.experiments import (
    CasoExperimento,
    RegistroExperimento,
    construir_registro_experimento,
    exportar_registros_csv,
    generar_plan_experimentos,
)
from src.icons import GestorIconos
from src.metrics import (
    acumuladores_son_equivalentes,
    calcular_comparacion_rendimiento,
    calcular_rendimiento,
    configuraciones_son_equivalentes,
)
from src.models import ConfiguracionCaso
from src.parallel import (
    CoordinadorEjecucion,
    CoordinadorMultiproceso,
    CoordinadorSecuencial,
    EstadoEjecucion,
    ModoEjecucion,
    ProgresoEjecucion,
    ResultadoEjecucion,
)
from src.simulation import DetalleJornada, SimuladorDistribucion

# Parámetros de temporización de la interfaz (documentados para experimentos).
INTERVALO_SONDEO_SECUENCIAL_MS = 1
PRESUPUESTO_BLOQUE_SECUENCIAL_S = 0.035
INTERVALO_SONDEO_MULTIPROCESO_MS = 5
INTERVALO_ACTUALIZACION_UI_MS = 50


# Paleta minimalista inspirada en interfaces modernas (Vercel / Google).
COLOR_FONDO = "#F8FAFC"
COLOR_TARJETA = "#FFFFFF"
COLOR_BORDE = "#E2E8F0"
COLOR_TEXTO = "#0F172A"
COLOR_TEXTO_SEC = "#64748B"

COLOR_PRIMARIO = "#2563EB"
COLOR_PRIMARIO_HOVER = "#1D4ED8"
COLOR_INK = "#0F172A"
COLOR_INK_HOVER = "#1E293B"
COLOR_NEUTRO_BTN = "#F1F5F9"
COLOR_NEUTRO_HOVER = "#E2E8F0"

COLOR_PELIGRO = "#DC2626"
COLOR_PELIGRO_HOVER = "#B91C1C"
COLOR_ERROR_FONDO = "#FEF2F2"

COLOR_EXITO = "#15803D"
COLOR_EXITO_NODO = "#16A34A"
COLOR_EXITO_FONDO = "#F0FDF4"

COLOR_ADVERTENCIA = "#B45309"
COLOR_ADVERTENCIA_FONDO = "#FFFBEB"
COLOR_INCIDENTE = "#D97706"

COLOR_INFO = "#1D4ED8"
COLOR_INFO_FONDO = "#EFF6FF"
COLOR_NEUTRO_FONDO = "#F1F5F9"


def formatear_hora_minutos(minutos: int) -> str:
    """Convierte minutos desde medianoche a formato 'HH:MM'."""
    horas, mins = divmod(minutos, 60)
    return f"{horas:02d}:{mins:02d}"


def validar_campos_gui(valores: dict[str, str]) -> dict[str, str]:
    """Valida individualmente cada campo de entrada y devuelve un mapa clave -> error."""
    errores: dict[str, str] = {}

    reglas_enteros = (
        ("dias", "Días", 1),
        ("semilla_base", "Semilla", 0),
        ("trabajadores", "Trabajadores", 1),
        ("tamano_lote", "Días por lote", 1),
        ("demora_incidente_minutos", "Demora por incidente", 0),
    )
    for clave, etiqueta, minimo in reglas_enteros:
        texto = valores.get(clave, "").strip()
        if not texto:
            errores[clave] = f"'{etiqueta}' es obligatorio."
            continue
        try:
            numero = int(texto)
        except ValueError:
            errores[clave] = f"'{etiqueta}' debe ser un número entero válido."
            continue
        if numero < minimo:
            errores[clave] = f"'{etiqueta}' debe ser un entero >= {minimo}."

    texto_prob = valores.get("probabilidad_incidente", "").strip().replace(",", ".")
    if not texto_prob:
        errores["probabilidad_incidente"] = "'Prob. incidente' es obligatoria."
    else:
        try:
            prob = float(texto_prob)
        except ValueError:
            errores["probabilidad_incidente"] = (
                "'Prob. incidente' debe ser un número entre 0 y 1."
            )
        else:
            if not (0.0 <= prob <= 1.0):
                errores["probabilidad_incidente"] = (
                    "'Prob. incidente' debe estar entre 0 y 1."
                )

    return errores


def parsear_y_validar_parametros_gui(
    config_base: ConfiguracionCaso,
    valores: dict[str, str],
) -> ConfiguracionCaso:
    """Parsea los textos ingresados en la GUI y devuelve una configuración válida."""
    errores = validar_campos_gui(valores)
    if errores:
        primer_mensaje = next(iter(errores.values()))
        raise ConfiguracionError(primer_mensaje)

    config_nueva = config_base.con_parametros(
        dias=int(valores["dias"].strip()),
        semilla_base=int(valores["semilla_base"].strip()),
        trabajadores=int(valores["trabajadores"].strip()),
        tamano_lote=int(valores["tamano_lote"].strip()),
        probabilidad_incidente=float(
            valores["probabilidad_incidente"].strip().replace(",", ".")
        ),
        demora_incidente_minutos=int(valores["demora_incidente_minutos"].strip()),
    )
    validar_configuracion(config_nueva)
    return config_nueva


class AplicacionSimulacionGUI:
    """Ventana principal de la aplicación de simulación de distribución urbana."""

    def __init__(
        self,
        root: tk.Tk,
        ruta_json: str | Path = "caso_distribucion.json",
    ) -> None:
        self.root = root
        self._ruta_json = Path(ruta_json)
        self._iconos = GestorIconos(root)
        self._config_base: ConfiguracionCaso | None = None
        self._coordinador: CoordinadorEjecucion | None = None
        self._after_id: str | None = None
        self._ultima_actualizacion_ui_s: float = 0.0
        self._validacion_en_curso: bool = False
        self._campos_invalidos: dict[str, str] = {}

        # Últimos resultados completos conservados para comparación equivalente.
        self._ultimo_secuencial: ResultadoEjecucion | None = None
        self._ultimo_multiproceso: ResultadoEjecucion | None = None
        self._ultimo_resultado: ResultadoEjecucion | None = None

        # Historial sincronizado entre filas CSV y objetos completos.
        self._historial: list[RegistroExperimento] = []
        self._resultados_historial: list[ResultadoEjecucion] = []
        self._conteo_repeticiones: dict[tuple[int, str, str, int, int, float, int], int] = {}

        # Corrida y día actualmente seleccionados para inspección.
        self._resultado_inspeccionado: ResultadoEjecucion | None = None
        self._indice_inspeccionado: int | None = None
        self._dia_inspeccionado: int = 0
        self._detalle_jornada_actual: DetalleJornada | None = None

        # Estado para batería oficial de 18 corridas.
        self._cola_experimentos: list[CasoExperimento] = []
        self._experimento_actual: CasoExperimento | None = None
        self._total_experimentos_lote: int = 0
        self._cancelando_bateria: bool = False

        # Variables de los 6 parámetros editables.
        self._vars_parametros: dict[str, tk.StringVar] = {
            "dias": tk.StringVar(),
            "semilla_base": tk.StringVar(),
            "trabajadores": tk.StringVar(),
            "tamano_lote": tk.StringVar(),
            "probabilidad_incidente": tk.StringVar(),
            "demora_incidente_minutos": tk.StringVar(),
        }
        self._entradas_parametros: dict[str, ttk.Entry] = {}

        self._configurar_ventana()
        self._configurar_estilos()
        self._construir_interfaz()

        for var in self._vars_parametros.values():
            var.trace_add("write", self._al_cambiar_parametro)

        self._cargar_archivo_json(self._ruta_json, mostrar_popup_error=False)
        self.root.protocol("WM_DELETE_WINDOW", self._al_cerrar_ventana)

    # ------------------------------------------------------------------
    # Propiedades auxiliares
    # ------------------------------------------------------------------

    @property
    def esta_ejecutando(self) -> bool:
        """Indica si existe una ejecución activa en el coordinador."""
        return self._coordinador is not None and self._coordinador.esta_activo

    @property
    def historial(self) -> list[RegistroExperimento]:
        """Lista de registros acumulados en la sesión actual."""
        return list(self._historial)

    @property
    def coordinador_activo(self) -> CoordinadorEjecucion | None:
        """Referencia al coordinador en curso o último utilizado."""
        return self._coordinador

    # ------------------------------------------------------------------
    # Configuración visual y estilos
    # ------------------------------------------------------------------

    def _configurar_ventana(self) -> None:
        self.root.title("Distribución Urbana — Simulación Monte Carlo & Multiprocessing")
        self.root.geometry("1220x760")
        self.root.minsize(1060, 680)
        self.root.configure(bg=COLOR_FONDO)
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(1, weight=1)

    def _configurar_estilos(self) -> None:
        estilo = ttk.Style(self.root)
        if "clam" in estilo.theme_names():
            estilo.theme_use("clam")

        estilo.configure(
            ".",
            background=COLOR_FONDO,
            foreground=COLOR_TEXTO,
            font=("DejaVu Sans", 9),
        )
        estilo.configure("Card.TFrame", background=COLOR_TARJETA, relief="flat")
        estilo.configure("App.TFrame", background=COLOR_FONDO)
        estilo.configure("Header.TFrame", background=COLOR_TARJETA)

        estilo.configure(
            "Title.TLabel",
            background=COLOR_TARJETA,
            foreground=COLOR_TEXTO,
            font=("DejaVu Sans", 14, "bold"),
        )
        estilo.configure(
            "Subtitle.TLabel",
            background=COLOR_TARJETA,
            foreground=COLOR_TEXTO_SEC,
            font=("DejaVu Sans", 9),
        )
        estilo.configure(
            "Section.TLabel",
            background=COLOR_TARJETA,
            foreground=COLOR_TEXTO,
            font=("DejaVu Sans", 10, "bold"),
        )
        estilo.configure(
            "Field.TLabel",
            background=COLOR_TARJETA,
            foreground=COLOR_TEXTO,
            font=("DejaVu Sans", 9),
        )
        estilo.configure(
            "Hint.TLabel",
            background=COLOR_TARJETA,
            foreground=COLOR_TEXTO_SEC,
            font=("DejaVu Sans", 9),
        )
        estilo.configure(
            "HintApp.TLabel",
            background=COLOR_FONDO,
            foreground=COLOR_TEXTO_SEC,
            font=("DejaVu Sans", 9),
        )
        estilo.configure(
            "Value.TLabel",
            background=COLOR_TARJETA,
            foreground=COLOR_TEXTO,
            font=("DejaVu Sans", 9, "bold"),
        )
        estilo.configure(
            "KpiTitle.TLabel",
            background=COLOR_TARJETA,
            foreground=COLOR_TEXTO_SEC,
            font=("DejaVu Sans", 8, "bold"),
        )
        estilo.configure(
            "KpiValue.TLabel",
            background=COLOR_TARJETA,
            foreground=COLOR_TEXTO,
            font=("DejaVu Sans", 18, "bold"),
        )
        estilo.configure(
            "KpiSub.TLabel",
            background=COLOR_TARJETA,
            foreground=COLOR_TEXTO_SEC,
            font=("DejaVu Sans", 9),
        )

        # Entradas limpias con borde sutil y foco azul estilo Google/Vercel.
        estilo.configure(
            "Valid.TEntry",
            fieldbackground="#FFFFFF",
            foreground=COLOR_TEXTO,
            bordercolor=COLOR_BORDE,
            lightcolor="#FFFFFF",
            darkcolor=COLOR_BORDE,
            padding=(8, 5),
            font=("DejaVu Sans", 9),
        )
        estilo.map(
            "Valid.TEntry",
            bordercolor=[("focus", COLOR_PRIMARIO), ("!focus", COLOR_BORDE)],
            lightcolor=[("focus", COLOR_PRIMARIO), ("!focus", "#FFFFFF")],
        )
        estilo.configure(
            "Invalid.TEntry",
            fieldbackground=COLOR_ERROR_FONDO,
            foreground=COLOR_PELIGRO,
            bordercolor=COLOR_PELIGRO,
            lightcolor=COLOR_PELIGRO,
            darkcolor=COLOR_PELIGRO,
            padding=(8, 5),
            font=("DejaVu Sans", 9, "bold"),
        )

        # Botones minimalistas estilo Vercel / Google.
        estilo.configure(
            "Primary.TButton",
            background=COLOR_PRIMARIO,
            foreground="#FFFFFF",
            font=("DejaVu Sans", 9, "bold"),
            padding=(12, 8),
            borderwidth=0,
        )
        estilo.map(
            "Primary.TButton",
            background=[("active", COLOR_PRIMARIO_HOVER), ("disabled", "#94A3B8")],
            foreground=[("disabled", "#F8FAFC")],
        )

        estilo.configure(
            "Ink.TButton",
            background=COLOR_INK,
            foreground="#FFFFFF",
            font=("DejaVu Sans", 9, "bold"),
            padding=(12, 8),
            borderwidth=0,
        )
        estilo.map(
            "Ink.TButton",
            background=[("active", COLOR_INK_HOVER), ("disabled", "#94A3B8")],
            foreground=[("disabled", "#F8FAFC")],
        )

        estilo.configure(
            "Danger.TButton",
            background=COLOR_PELIGRO,
            foreground="#FFFFFF",
            font=("DejaVu Sans", 9, "bold"),
            padding=(12, 8),
            borderwidth=0,
        )
        estilo.map(
            "Danger.TButton",
            background=[("active", COLOR_PELIGRO_HOVER), ("disabled", "#E2E8F0")],
            foreground=[("disabled", "#94A3B8")],
        )

        estilo.configure(
            "Neutral.TButton",
            background=COLOR_NEUTRO_BTN,
            foreground=COLOR_TEXTO,
            font=("DejaVu Sans", 9, "bold"),
            padding=(10, 7),
            borderwidth=0,
        )
        estilo.map(
            "Neutral.TButton",
            background=[("active", COLOR_NEUTRO_HOVER), ("disabled", "#F8FAFC")],
            foreground=[("disabled", "#94A3B8")],
        )

        estilo.configure(
            "Small.TButton",
            background=COLOR_NEUTRO_BTN,
            foreground=COLOR_TEXTO,
            font=("DejaVu Sans", 9),
            padding=(9, 5),
            borderwidth=0,
        )
        estilo.map(
            "Small.TButton",
            background=[("active", COLOR_NEUTRO_HOVER), ("disabled", "#F8FAFC")],
            foreground=[("disabled", "#94A3B8")],
        )

        estilo.configure(
            "Modern.Horizontal.TProgressbar",
            troughcolor="#E2E8F0",
            background=COLOR_PRIMARIO,
            thickness=10,
            borderwidth=0,
        )

        estilo.configure(
            "Treeview",
            background=COLOR_TARJETA,
            fieldbackground=COLOR_TARJETA,
            foreground=COLOR_TEXTO,
            rowheight=29,
            borderwidth=0,
            font=("DejaVu Sans", 9),
        )
        estilo.configure(
            "Treeview.Heading",
            background="#F8FAFC",
            foreground=COLOR_TEXTO_SEC,
            font=("DejaVu Sans", 9, "bold"),
            relief="flat",
            padding=(6, 7),
        )
        estilo.map(
            "Treeview",
            background=[("selected", "#EFF6FF")],
            foreground=[("selected", COLOR_TEXTO)],
        )

        estilo.configure(
            "TNotebook",
            background=COLOR_FONDO,
            borderwidth=0,
            tabmargins=(0, 0, 0, 0),
        )
        estilo.configure(
            "TNotebook.Tab",
            background="#E2E8F0",
            foreground=COLOR_TEXTO_SEC,
            padding=(16, 8),
            font=("DejaVu Sans", 9, "bold"),
            borderwidth=0,
        )
        estilo.map(
            "TNotebook.Tab",
            background=[("selected", COLOR_TARJETA)],
            foreground=[("selected", COLOR_TEXTO)],
        )

    def _crear_tarjeta(self, padre: tk.Widget) -> tk.Frame:
        return tk.Frame(
            padre,
            bg=COLOR_TARJETA,
            highlightbackground=COLOR_BORDE,
            highlightthickness=1,
            bd=0,
        )

    def _crear_boton(
        self,
        padre: tk.Widget,
        texto: str,
        *,
        estilo: str,
        comando: Any,
        icono: str | None = None,
        estado: str = "normal",
    ) -> ttk.Button:
        img = self._iconos.obtener(icono) if icono else None
        kwargs: dict[str, Any] = {
            "text": f" {texto}" if img is not None else texto,
            "style": estilo,
            "command": comando,
            "state": estado,
        }
        if img is not None:
            kwargs["image"] = img
            kwargs["compound"] = "left"
        return ttk.Button(padre, **kwargs)

    # ------------------------------------------------------------------
    # Construcción del layout principal
    # ------------------------------------------------------------------

    def _construir_interfaz(self) -> None:
        self._construir_cabecera()

        cuerpo = ttk.Frame(self.root, style="App.TFrame", padding=(16, 12, 16, 14))
        cuerpo.grid(row=1, column=0, sticky="nsew")
        cuerpo.columnconfigure(0, weight=0, minsize=318)
        cuerpo.columnconfigure(1, weight=1)
        cuerpo.rowconfigure(0, weight=1)

        self._construir_panel_izquierdo(cuerpo)
        self._construir_panel_derecho(cuerpo)

    def _construir_cabecera(self) -> None:
        cabecera = tk.Frame(
            self.root,
            bg=COLOR_TARJETA,
            highlightbackground=COLOR_BORDE,
            highlightthickness=1,
            bd=0,
        )
        cabecera.grid(row=0, column=0, sticky="ew")
        cabecera.columnconfigure(0, weight=1)

        interno = ttk.Frame(cabecera, style="Header.TFrame", padding=(18, 10))
        interno.grid(row=0, column=0, sticky="ew")
        interno.columnconfigure(0, weight=1)

        izq = ttk.Frame(interno, style="Header.TFrame")
        izq.grid(row=0, column=0, sticky="w")
        ttk.Label(
            izq,
            text="Distribución Urbana · Cuenca",
            style="Title.TLabel",
        ).grid(row=0, column=0, sticky="w")
        self._lbl_archivo_json = ttk.Label(
            izq,
            text="caso_distribucion.json",
            style="Subtitle.TLabel",
        )
        self._lbl_archivo_json.grid(row=0, column=1, sticky="w", padx=(12, 0))

        der = ttk.Frame(interno, style="Header.TFrame")
        der.grid(row=0, column=1, sticky="e")

        self._btn_cargar_json = self._crear_boton(
            der,
            "Cambiar Caso de Distribución",
            estilo="Small.TButton",
            comando=self._seleccionar_archivo_json,
            icono="folder_dark",
        )
        self._btn_cargar_json.grid(row=0, column=0, padx=(0, 10))

        self._badge_estado = tk.Label(
            der,
            text="LISTO",
            bg=COLOR_NEUTRO_FONDO,
            fg=COLOR_TEXTO_SEC,
            font=("DejaVu Sans", 9, "bold"),
            padx=12,
            pady=4,
        )
        self._badge_estado.grid(row=0, column=1)

    def _construir_panel_izquierdo(self, padre: ttk.Frame) -> None:
        columna = ttk.Frame(padre, style="App.TFrame")
        columna.grid(row=0, column=0, sticky="nsew", padx=(0, 14))
        columna.columnconfigure(0, weight=1)

        # --- Tarjeta 1: Parámetros (limpia, sin subtítulos) ---
        tarjeta_params = self._crear_tarjeta(columna)
        tarjeta_params.grid(row=0, column=0, sticky="ew")
        tarjeta_params.columnconfigure(0, weight=1)

        p_int = ttk.Frame(tarjeta_params, style="Card.TFrame", padding=(14, 12))
        p_int.grid(row=0, column=0, sticky="ew")
        p_int.columnconfigure(1, weight=1)

        ttk.Label(p_int, text="Parámetros", style="Section.TLabel").grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 8)
        )

        campos = (
            ("dias", "Días a simular"),
            ("semilla_base", "Semilla"),
            ("trabajadores", "Trabajadores (MP)"),
            ("tamano_lote", "Días por lote"),
            ("probabilidad_incidente", "Prob. incidente (0–1)"),
            ("demora_incidente_minutos", "Demora incidente (min)"),
        )
        for fila_idx, (clave, etiqueta) in enumerate(campos, start=1):
            ttk.Label(p_int, text=etiqueta, style="Field.TLabel").grid(
                row=fila_idx, column=0, sticky="w", pady=4, padx=(0, 10)
            )
            entrada = ttk.Entry(
                p_int,
                textvariable=self._vars_parametros[clave],
                width=12,
                justify="right",
                style="Valid.TEntry",
            )
            entrada.grid(row=fila_idx, column=1, sticky="ew", pady=4)
            self._entradas_parametros[clave] = entrada

        self._alerta_row = len(campos) + 1
        self._lbl_error_validacion = tk.Label(
            p_int,
            text="",
            bg=COLOR_ERROR_FONDO,
            fg=COLOR_PELIGRO,
            font=("DejaVu Sans", 8, "bold"),
            wraplength=275,
            justify="left",
            anchor="w",
            padx=10,
            pady=6,
        )

        # --- Tarjeta 2: Acciones ---
        tarjeta_ctrl = self._crear_tarjeta(columna)
        tarjeta_ctrl.grid(row=1, column=0, sticky="ew", pady=(10, 0))
        tarjeta_ctrl.columnconfigure(0, weight=1)

        c_int = ttk.Frame(tarjeta_ctrl, style="Card.TFrame", padding=(14, 12))
        c_int.grid(row=0, column=0, sticky="ew")
        c_int.columnconfigure(0, weight=1)
        c_int.columnconfigure(1, weight=1)

        ttk.Label(c_int, text="Ejecución", style="Section.TLabel").grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 8)
        )

        self._btn_secuencial = self._crear_boton(
            c_int,
            "Secuencial",
            estilo="Ink.TButton",
            comando=self._iniciar_secuencial,
            icono="play_white",
        )
        self._btn_secuencial.grid(row=1, column=0, sticky="ew", padx=(0, 4), pady=(0, 6))

        self._btn_multiproceso = self._crear_boton(
            c_int,
            "Multiproceso",
            estilo="Primary.TButton",
            comando=self._iniciar_multiproceso,
            icono="cpu_white",
        )
        self._btn_multiproceso.grid(row=1, column=1, sticky="ew", padx=(4, 0), pady=(0, 6))

        self._btn_cancelar = self._crear_boton(
            c_int,
            "Detener",
            estilo="Danger.TButton",
            comando=self._solicitar_cancelacion,
            icono="stop_muted",
            estado="disabled",
        )
        self._btn_cancelar.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(0, 6))

        self._btn_bateria = self._crear_boton(
            c_int,
            "Batería oficial (18 corridas)",
            estilo="Neutral.TButton",
            comando=self._iniciar_bateria_oficial,
            icono="layers_dark",
        )
        self._btn_bateria.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(0, 6))

        self._btn_restaurar = self._crear_boton(
            c_int,
            "Restaurar valores del JSON",
            estilo="Small.TButton",
            comando=self._restaurar_valores_json,
            icono="rotate_ccw_dark",
        )
        self._btn_restaurar.grid(row=4, column=0, columnspan=2, sticky="ew")

        # --- Tarjeta 3: Reglas base del caso (concisa) ---
        tarjeta_modelo = self._crear_tarjeta(columna)
        tarjeta_modelo.grid(row=2, column=0, sticky="ew", pady=(10, 0))
        tarjeta_modelo.columnconfigure(0, weight=1)

        m_int = ttk.Frame(tarjeta_modelo, style="Card.TFrame", padding=(14, 12))
        m_int.grid(row=0, column=0, sticky="ew")
        m_int.columnconfigure(0, weight=1)

        ttk.Label(m_int, text="Reglas del Caso", style="Section.TLabel").grid(
            row=0, column=0, sticky="w", pady=(0, 6)
        )
        self._lbl_resumen_json = ttk.Label(
            m_int,
            text="Sin archivo cargado.",
            style="Hint.TLabel",
            wraplength=280,
            justify="left",
        )
        self._lbl_resumen_json.grid(row=1, column=0, sticky="w")

    def _construir_panel_derecho(self, padre: ttk.Frame) -> None:
        columna = ttk.Frame(padre, style="App.TFrame")
        columna.grid(row=0, column=1, sticky="nsew")
        columna.columnconfigure(0, weight=1)
        columna.rowconfigure(1, weight=1)

        # --- Franja compacta de seguimiento en vivo (1 sola fila limpia) ---
        tarjeta_prog = self._crear_tarjeta(columna)
        tarjeta_prog.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        tarjeta_prog.columnconfigure(0, weight=1)

        pr_int = ttk.Frame(tarjeta_prog, style="Card.TFrame", padding=(14, 9))
        pr_int.grid(row=0, column=0, sticky="ew")
        pr_int.columnconfigure(1, weight=1)

        self._lbl_estado_mensaje = ttk.Label(
            pr_int,
            text="Listo para iniciar una simulación.",
            style="Value.TLabel",
        )
        self._lbl_estado_mensaje.grid(row=0, column=0, sticky="w", padx=(0, 12))

        self._progreso_var = tk.DoubleVar(value=0.0)
        self._barra_progreso = ttk.Progressbar(
            pr_int,
            orient="horizontal",
            mode="determinate",
            maximum=100.0,
            variable=self._progreso_var,
            style="Modern.Horizontal.TProgressbar",
        )
        self._barra_progreso.grid(row=0, column=1, sticky="ew", padx=(0, 12))

        self._lbl_porcentaje = ttk.Label(
            pr_int,
            text="0.0 %  (0 / 0)",
            style="Hint.TLabel",
        )
        self._lbl_porcentaje.grid(row=0, column=2, sticky="e")

        # --- 4 Pestañas enfocadas (Historial primero) ---
        self._notebook = ttk.Notebook(columna)
        self._notebook.grid(row=1, column=0, sticky="nsew")

        self._construir_tab_historial()
        self._construir_tab_resumen()
        self._construir_tab_recorrido()
        self._construir_tab_comparacion()

    # ------------------------------------------------------------------
    # Pestaña 1: Historial (vista principal)
    # ------------------------------------------------------------------

    def _construir_tab_historial(self) -> None:
        tab = ttk.Frame(self._notebook, style="App.TFrame", padding=(0, 10, 0, 0))
        tab.columnconfigure(0, weight=1)
        tab.rowconfigure(0, weight=1)
        self._notebook.add(tab, text="Historial")

        tarjeta = self._crear_tarjeta(tab)
        tarjeta.grid(row=0, column=0, sticky="nsew")
        tarjeta.columnconfigure(0, weight=1)
        tarjeta.rowconfigure(1, weight=1)

        interno = ttk.Frame(tarjeta, style="Card.TFrame", padding=14)
        interno.grid(row=0, column=0, sticky="nsew")
        interno.columnconfigure(0, weight=1)
        interno.rowconfigure(1, weight=1)

        # Barra superior limpia.
        barra = ttk.Frame(interno, style="Card.TFrame")
        barra.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 10))
        barra.columnconfigure(0, weight=1)

        self._lbl_conteo_historial = ttk.Label(
            barra,
            text="0 corridas · doble clic → resumen",
            style="Hint.TLabel",
        )
        self._lbl_conteo_historial.grid(row=0, column=0, sticky="w")

        self._btn_ver_resumen = self._crear_boton(
            barra,
            "Resumen",
            estilo="Small.TButton",
            comando=lambda: self._abrir_pestana_seleccionada(1),
            icono="chart_dark",
            estado="disabled",
        )
        self._btn_ver_resumen.grid(row=0, column=1, padx=(8, 6))

        self._btn_ver_recorrido = self._crear_boton(
            barra,
            "Recorrido",
            estilo="Small.TButton",
            comando=lambda: self._abrir_pestana_seleccionada(2),
            icono="route_dark",
            estado="disabled",
        )
        self._btn_ver_recorrido.grid(row=0, column=2, padx=(0, 6))

        self._btn_limpiar_historial = self._crear_boton(
            barra,
            "Limpiar",
            estilo="Small.TButton",
            comando=self._limpiar_historial,
            icono="trash_dark",
        )
        self._btn_limpiar_historial.grid(row=0, column=3, padx=(0, 8))

        self._btn_exportar_csv = self._crear_boton(
            barra,
            "Descargar CSV",
            estilo="Primary.TButton",
            comando=self._exportar_historial_csv,
            icono="download_white",
        )
        self._btn_exportar_csv.grid(row=0, column=4)

        # Tabla de historial (incluye rendimiento en días/s).
        cols = (
            "num",
            "tamano",
            "modo",
            "trab",
            "rep",
            "segundos",
            "rendimiento",
            "estado",
            "entregas_pct",
            "jornadas_pct",
            "costo",
        )
        self._tabla_historial = ttk.Treeview(
            interno,
            columns=cols,
            show="headings",
            selectmode="browse",
        )
        headers = {
            "num": "#",
            "tamano": "Días",
            "modo": "Modo",
            "trab": "Proc.",
            "rep": "Rep.",
            "segundos": "Tiempo",
            "rendimiento": "Rend. (d/s)",
            "estado": "Estado",
            "entregas_pct": "Entregas %",
            "jornadas_pct": "Días 100%",
            "costo": "Costo/día",
        }
        anchos = {
            "num": 32,
            "tamano": 70,
            "modo": 90,
            "trab": 46,
            "rep": 40,
            "segundos": 76,
            "rendimiento": 86,
            "estado": 84,
            "entregas_pct": 88,
            "jornadas_pct": 82,
            "costo": 76,
        }
        for col_id in cols:
            self._tabla_historial.heading(col_id, text=headers[col_id])
            self._tabla_historial.column(col_id, anchor="center", width=anchos[col_id])

        scroll_y = ttk.Scrollbar(interno, orient="vertical", command=self._tabla_historial.yview)
        self._tabla_historial.configure(yscrollcommand=scroll_y.set)
        self._tabla_historial.grid(row=1, column=0, sticky="nsew")
        scroll_y.grid(row=1, column=1, sticky="ns")

        self._tabla_historial.bind("<<TreeviewSelect>>", self._al_seleccionar_historial)
        self._tabla_historial.bind("<Double-1>", self._al_doble_clic_historial)

        # Franja limpia de vista previa de la fila seleccionada.
        self._lbl_preview_texto = tk.Label(
            interno,
            text="Ejecuta una simulación y haz clic en una corrida para ver su resumen o recorrido.",
            bg=COLOR_NEUTRO_FONDO,
            fg=COLOR_TEXTO_SEC,
            font=("DejaVu Sans", 9),
            anchor="w",
            justify="left",
            padx=12,
            pady=8,
        )
        self._lbl_preview_texto.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(10, 0))

    # ------------------------------------------------------------------
    # Pestaña 2: Resumen (vista ejecutiva y empresarial)
    # ------------------------------------------------------------------

    def _construir_tab_resumen(self) -> None:
        tab = ttk.Frame(self._notebook, style="App.TFrame", padding=(0, 10, 0, 0))
        tab.columnconfigure(0, weight=1)
        tab.rowconfigure(3, weight=1)
        self._notebook.add(tab, text="Resumen")

        # Encabezado de la corrida inspeccionada.
        barra_top = ttk.Frame(tab, style="App.TFrame")
        barra_top.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        barra_top.columnconfigure(0, weight=1)

        self._lbl_corrida_actual = ttk.Label(
            barra_top,
            text="Selecciona o ejecuta una corrida para ver sus indicadores.",
            style="HintApp.TLabel",
        )
        self._lbl_corrida_actual.grid(row=0, column=0, sticky="w")

        self._btn_ir_recorrido_desde_resumen = self._crear_boton(
            barra_top,
            "Ver recorrido de vehículos",
            estilo="Small.TButton",
            comando=lambda: self._notebook.select(2),
            icono="route_dark",
            estado="disabled",
        )
        self._btn_ir_recorrido_desde_resumen.grid(row=0, column=1, sticky="e")

        # 4 tarjetas KPI amplias.
        kpi_frame = ttk.Frame(tab, style="App.TFrame")
        kpi_frame.grid(row=1, column=0, sticky="ew", pady=(0, 10))
        for col in range(4):
            kpi_frame.columnconfigure(col, weight=1, uniform="kpi_res")

        self._kpi_entregas = self._crear_tarjeta_kpi(
            kpi_frame, 0, "ENTREGAS A TIEMPO", "—", "antes de las 12:00"
        )
        self._kpi_jornadas = self._crear_tarjeta_kpi(
            kpi_frame, 1, "DÍAS SIN RETRASO", "—", "meta: 95 %"
        )
        self._kpi_retraso = self._crear_tarjeta_kpi(
            kpi_frame, 2, "RETRASO PROMEDIO", "—", "min por entrega"
        )
        self._kpi_costo = self._crear_tarjeta_kpi(
            kpi_frame, 3, "COSTO DIARIO", "—", "$120 fijos + multas"
        )

        # Banner claro de evaluación de la meta del 95 %.
        self._banner_meta = tk.Label(
            tab,
            text="Meta operativa (95 %): sin ejecución evaluada todavía.",
            bg=COLOR_NEUTRO_FONDO,
            fg=COLOR_TEXTO_SEC,
            font=("DejaVu Sans", 9, "bold"),
            anchor="w",
            justify="left",
            wraplength=800,
            padx=14,
            pady=10,
        )
        self._banner_meta.grid(row=2, column=0, sticky="ew", pady=(0, 10))

        # Tarjeta inferior: desempeño por vehículo + metadatos de corrida.
        tarjeta_rutas = self._crear_tarjeta(tab)
        tarjeta_rutas.grid(row=3, column=0, sticky="nsew")
        tarjeta_rutas.columnconfigure(0, weight=1)
        tarjeta_rutas.rowconfigure(0, weight=1)

        r_int = ttk.Frame(tarjeta_rutas, style="Card.TFrame", padding=14)
        r_int.grid(row=0, column=0, sticky="nsew")
        r_int.columnconfigure(0, weight=1)
        r_int.rowconfigure(1, weight=1)

        ttk.Label(r_int, text="Desempeño por Vehículo", style="Section.TLabel").grid(
            row=0, column=0, sticky="w", pady=(0, 8)
        )

        columnas_ruta = (
            "vehiculo",
            "puntuales",
            "tardias",
            "pct_puntuales",
            "aporte_atrasos",
            "retraso_prom",
        )
        self._tabla_rutas = ttk.Treeview(
            r_int,
            columns=columnas_ruta,
            show="headings",
            height=3,
        )
        encabezados = {
            "vehiculo": "Vehículo",
            "puntuales": "A tiempo",
            "tardias": "Tardías",
            "pct_puntuales": "Puntualidad",
            "aporte_atrasos": "% de atrasos",
            "retraso_prom": "Retraso prom.",
        }
        for col_id, texto in encabezados.items():
            self._tabla_rutas.heading(col_id, text=texto)
            self._tabla_rutas.column(col_id, anchor="center", width=130)
        self._tabla_rutas.grid(row=1, column=0, sticky="nsew")

        self._lbl_detalle_ejecucion = ttk.Label(
            r_int,
            text="Sin ejecución seleccionada.",
            style="Hint.TLabel",
            justify="left",
            wraplength=800,
        )
        self._lbl_detalle_ejecucion.grid(row=2, column=0, sticky="w", pady=(10, 0))

    # ------------------------------------------------------------------
    # Pestaña 3: Recorrido (100 % dedicado al trayecto de ida de V1 y V2)
    # ------------------------------------------------------------------

    def _construir_tab_recorrido(self) -> None:
        tab = ttk.Frame(self._notebook, style="App.TFrame", padding=(0, 10, 0, 0))
        tab.columnconfigure(0, weight=1)
        tab.rowconfigure(0, weight=1)
        self._notebook.add(tab, text="Recorrido")

        tarjeta = self._crear_tarjeta(tab)
        tarjeta.grid(row=0, column=0, sticky="nsew")
        tarjeta.columnconfigure(0, weight=1)
        tarjeta.rowconfigure(0, weight=1)

        interno = ttk.Frame(tarjeta, style="Card.TFrame", padding=14)
        interno.grid(row=0, column=0, sticky="nsew")
        interno.columnconfigure(0, weight=1)
        interno.rowconfigure(2, weight=1)

        # Fila 1: título del día + badge de resultado del día (sin colisiones).
        fila_titulo = ttk.Frame(interno, style="Card.TFrame")
        fila_titulo.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        fila_titulo.columnconfigure(0, weight=1)

        self._lbl_titulo_recorrido = ttk.Label(
            fila_titulo,
            text="Recorrido de ida por vehículo (V1 y V2)",
            style="Section.TLabel",
        )
        self._lbl_titulo_recorrido.grid(row=0, column=0, sticky="w")

        self._badge_dia = tk.Label(
            fila_titulo,
            text="Sin corrida seleccionada",
            bg=COLOR_NEUTRO_FONDO,
            fg=COLOR_TEXTO_SEC,
            font=("DejaVu Sans", 9, "bold"),
            padx=12,
            pady=4,
        )
        self._badge_dia.grid(row=0, column=1, sticky="e")

        # Fila 2: navegación clara de días simulados.
        fila_ctrl = ttk.Frame(interno, style="Card.TFrame")
        fila_ctrl.grid(row=1, column=0, sticky="ew", pady=(0, 10))
        fila_ctrl.columnconfigure(4, weight=1)

        self._btn_dia_prev = self._crear_boton(
            fila_ctrl,
            "Anterior",
            estilo="Small.TButton",
            comando=lambda: self._cambiar_dia_inspeccionado(-1),
            icono="chevron_left_dark",
            estado="disabled",
        )
        self._btn_dia_prev.grid(row=0, column=0, padx=(0, 6))

        self._btn_dia_tardio = self._crear_boton(
            fila_ctrl,
            "Día con retraso",
            estilo="Small.TButton",
            comando=lambda: self._ir_a_dia_ejemplo(con_retraso=True),
            icono="alert_amber",
            estado="disabled",
        )
        self._btn_dia_tardio.grid(row=0, column=1, padx=(0, 6))

        self._btn_dia_puntual = self._crear_boton(
            fila_ctrl,
            "Día puntual",
            estilo="Small.TButton",
            comando=lambda: self._ir_a_dia_ejemplo(con_retraso=False),
            icono="check_green",
            estado="disabled",
        )
        self._btn_dia_puntual.grid(row=0, column=2, padx=(0, 6))

        self._btn_dia_sig = self._crear_boton(
            fila_ctrl,
            "Siguiente",
            estilo="Small.TButton",
            comando=lambda: self._cambiar_dia_inspeccionado(1),
            icono="chevron_right_dark",
            estado="disabled",
        )
        self._btn_dia_sig.grid(row=0, column=3)

        self._lbl_recorrido_corrida = ttk.Label(
            fila_ctrl,
            text="",
            style="Hint.TLabel",
        )
        self._lbl_recorrido_corrida.grid(row=0, column=4, sticky="e")

        # Fila 3: Canvas amplio dedicado por completo a V1 y V2.
        self._canvas_rutas = tk.Canvas(
            interno,
            bg="#F8FAFC",
            highlightbackground=COLOR_BORDE,
            highlightthickness=1,
            height=340,
        )
        self._canvas_rutas.grid(row=2, column=0, sticky="nsew", pady=(0, 10))
        self._canvas_rutas.bind("<Configure>", self._redibujar_canvas_rutas)

        # Fila 4: explicación clara en lenguaje cotidiano del día mostrado.
        self._lbl_explicacion_dia = tk.Label(
            interno,
            text="Ejecuta una simulación y selecciona una corrida para explorar el recorrido paso a paso de ambos vehículos.",
            bg=COLOR_NEUTRO_FONDO,
            fg=COLOR_TEXTO,
            font=("DejaVu Sans", 9),
            anchor="w",
            justify="left",
            wraplength=820,
            padx=12,
            pady=8,
        )
        self._lbl_explicacion_dia.grid(row=3, column=0, sticky="ew")

    # ------------------------------------------------------------------
    # Pestaña 4: Comparación (Rendimiento, Aceleramiento S y Eficiencia E)
    # ------------------------------------------------------------------

    def _construir_tab_comparacion(self) -> None:
        tab = ttk.Frame(self._notebook, style="App.TFrame", padding=(0, 10, 0, 0))
        tab.columnconfigure(0, weight=1)
        tab.rowconfigure(2, weight=1)
        self._notebook.add(tab, text="Comparación")

        # 4 tarjetas KPI grandes dedicadas a Ts, Tp, Aceleramiento (S) y Eficiencia (E).
        kpi_comp = ttk.Frame(tab, style="App.TFrame")
        kpi_comp.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        for col in range(4):
            kpi_comp.columnconfigure(col, weight=1, uniform="kpi_comp")

        self._kpi_ts = self._crear_tarjeta_kpi(
            kpi_comp, 0, "SECUENCIAL (Ts)", "—", "rendimiento: —"
        )
        self._kpi_tp = self._crear_tarjeta_kpi(
            kpi_comp, 1, "MULTIPROCESO (Tp)", "—", "rendimiento: —"
        )
        self._kpi_speedup = self._crear_tarjeta_kpi(
            kpi_comp, 2, "ACELERAMIENTO (S)", "—", "S = Ts / Tp"
        )
        self._kpi_eficiencia = self._crear_tarjeta_kpi(
            kpi_comp, 3, "EFICIENCIA (E)", "—", "E = S / p"
        )

        # Banner de equivalencia exacta.
        self._banner_equivalencia = tk.Label(
            tab,
            text="Ejecuta Secuencial y Multiproceso con la misma configuración para comparar tiempos y equivalencia.",
            bg=COLOR_NEUTRO_FONDO,
            fg=COLOR_TEXTO_SEC,
            font=("DejaVu Sans", 9, "bold"),
            anchor="w",
            padx=14,
            pady=9,
        )
        self._banner_equivalencia.grid(row=1, column=0, sticky="ew", pady=(0, 10))

        # Tabla de verificación exacta y detalles.
        tarjeta = self._crear_tarjeta(tab)
        tarjeta.grid(row=2, column=0, sticky="nsew")
        tarjeta.columnconfigure(0, weight=1)
        tarjeta.rowconfigure(0, weight=1)

        interno = ttk.Frame(tarjeta, style="Card.TFrame", padding=14)
        interno.grid(row=0, column=0, sticky="nsew")
        interno.columnconfigure(0, weight=1)
        interno.rowconfigure(0, weight=1)

        cols = ("metrica", "secuencial", "multiproceso", "comparacion")
        self._tabla_comparacion = ttk.Treeview(
            interno,
            columns=cols,
            show="headings",
            height=9,
        )
        self._tabla_comparacion.heading("metrica", text="Indicador")
        self._tabla_comparacion.heading("secuencial", text="Secuencial")
        self._tabla_comparacion.heading("multiproceso", text="Multiproceso")
        self._tabla_comparacion.heading("comparacion", text="Verificación")

        self._tabla_comparacion.column("metrica", anchor="w", width=220)
        self._tabla_comparacion.column("secuencial", anchor="center", width=170)
        self._tabla_comparacion.column("multiproceso", anchor="center", width=170)
        self._tabla_comparacion.column("comparacion", anchor="w", width=210)
        self._tabla_comparacion.grid(row=0, column=0, sticky="nsew")

    def _crear_tarjeta_kpi(
        self,
        padre: ttk.Frame,
        col: int,
        titulo: str,
        valor: str,
        subtitulo: str,
    ) -> tuple[ttk.Label, ttk.Label]:
        tarjeta = self._crear_tarjeta(padre)
        pad_izq = 0 if col == 0 else 8
        tarjeta.grid(row=0, column=col, sticky="nsew", padx=(pad_izq, 0))
        tarjeta.columnconfigure(0, weight=1)
        tarjeta.rowconfigure(0, weight=1)
        interno = ttk.Frame(tarjeta, style="Card.TFrame", padding=(14, 11))
        interno.grid(row=0, column=0, sticky="nsew")
        ttk.Label(interno, text=titulo, style="KpiTitle.TLabel").grid(row=0, column=0, sticky="w")
        lbl_val = ttk.Label(interno, text=valor, style="KpiValue.TLabel")
        lbl_val.grid(row=1, column=0, sticky="w", pady=(4, 2))
        lbl_sub = ttk.Label(interno, text=subtitulo, style="KpiSub.TLabel")
        lbl_sub.grid(row=2, column=0, sticky="w")
        return lbl_val, lbl_sub

    # ------------------------------------------------------------------
    # Validación en vivo por campo y carga del JSON
    # ------------------------------------------------------------------

    def _al_cambiar_parametro(self, *_args: Any) -> None:
        if self._validacion_en_curso:
            return
        self._validar_formulario_en_vivo()

    def _validar_formulario_en_vivo(self) -> bool:
        valores = {k: var.get() for k, var in self._vars_parametros.items()}
        errores = validar_campos_gui(valores)
        self._campos_invalidos = errores

        for clave, entrada in self._entradas_parametros.items():
            entrada.configure(style="Invalid.TEntry" if clave in errores else "Valid.TEntry")

        if self._config_base is None:
            self._mostrar_alerta_campos("No hay un archivo JSON válido cargado.")
            valido = False
        elif errores:
            primer_error = next(iter(errores.values()))
            self._mostrar_alerta_campos(primer_error)
            valido = False
        else:
            self._ocultar_alerta_campos()
            valido = True

        if not self.esta_ejecutando:
            estado_run = "normal" if valido else "disabled"
            self._btn_secuencial.configure(state=estado_run)
            self._btn_multiproceso.configure(state=estado_run)

        return valido

    def _mostrar_alerta_campos(self, mensaje: str) -> None:
        self._lbl_error_validacion.configure(text=mensaje)
        self._lbl_error_validacion.grid(
            row=self._alerta_row, column=0, columnspan=2, sticky="ew", pady=(8, 0)
        )

    def _ocultar_alerta_campos(self) -> None:
        self._lbl_error_validacion.configure(text="")
        self._lbl_error_validacion.grid_remove()

    def _cargar_archivo_json(
        self, ruta: Path, *, mostrar_popup_error: bool = True
    ) -> bool:
        try:
            config = cargar_configuracion(ruta)
        except ConfiguracionError as exc:
            self._config_base = None
            self._lbl_archivo_json.configure(text=f"Error en {ruta.name}")
            self._lbl_resumen_json.configure(text=str(exc))
            self._actualizar_badge(EstadoEjecucion.ERROR)
            self._validar_formulario_en_vivo()
            if mostrar_popup_error:
                messagebox.showerror("Error en archivo JSON", str(exc), parent=self.root)
            return False

        self._ruta_json = ruta
        self._config_base = config
        self._lbl_archivo_json.configure(text=ruta.name)
        self._aplicar_config_a_entradas(config)
        self._mostrar_resumen_json(config)
        self._actualizar_badge(EstadoEjecucion.LISTO)
        self._validar_formulario_en_vivo()
        return True

    def _seleccionar_archivo_json(self) -> None:
        if self.esta_ejecutando:
            return
        seleccion = filedialog.askopenfilename(
            parent=self.root,
            title="Seleccionar archivo JSON del caso",
            filetypes=[("Archivos JSON", "*.json"), ("Todos los archivos", "*.*")],
        )
        if seleccion:
            self._cargar_archivo_json(Path(seleccion), mostrar_popup_error=True)

    def _aplicar_config_a_entradas(self, config: ConfiguracionCaso) -> None:
        self._validacion_en_curso = True
        try:
            self._vars_parametros["dias"].set(str(config.dias))
            self._vars_parametros["semilla_base"].set(str(config.semilla_base))
            self._vars_parametros["trabajadores"].set(str(config.trabajadores))
            self._vars_parametros["tamano_lote"].set(str(config.tamano_lote))
            self._vars_parametros["probabilidad_incidente"].set(
                f"{config.probabilidad_incidente:g}"
            )
            self._vars_parametros["demora_incidente_minutos"].set(
                str(config.demora_incidente_minutos)
            )
        finally:
            self._validacion_en_curso = False
        self._validar_formulario_en_vivo()

    def _restaurar_valores_json(self) -> None:
        if self.esta_ejecutando or self._config_base is None:
            return
        self._aplicar_config_a_entradas(self._config_base)

    def _mostrar_resumen_json(self, config: ConfiguracionCaso) -> None:
        costo_fijo = len(config.rutas) * config.costo_vehiculo_usd
        texto = (
            f"Horario: {formatear_hora_minutos(config.hora_salida_minutos)}–"
            f"{formatear_hora_minutos(config.hora_limite_minutos)} "
            f"· {len(config.rutas)} vehículos ({config.total_entregas_por_jornada} entregas/día)\n"
            f"Descarga: {config.descarga_min_minutos}–{config.descarga_max_minutos} min "
            f"· Costo: ${costo_fijo:.0f}/día + ${config.penalizacion_entrega_tardia_usd:.0f}/tardía\n"
            f"Meta operativa: {config.meta_jornadas_puntuales * 100:.0f} % de días sin retraso"
        )
        self._lbl_resumen_json.configure(text=texto)

    def _leer_configuracion_actual(self) -> ConfiguracionCaso | None:
        if self._config_base is None:
            msg = "No hay un archivo JSON válido cargado."
            self._mostrar_alerta_campos(msg)
            messagebox.showerror("Configuración no cargada", msg, parent=self.root)
            return None

        valores = {k: var.get() for k, var in self._vars_parametros.items()}
        try:
            config = parsear_y_validar_parametros_gui(self._config_base, valores)
        except ConfiguracionError as exc:
            self._validar_formulario_en_vivo()
            messagebox.showwarning("Parámetro inválido", str(exc), parent=self.root)
            return None

        self._ocultar_alerta_campos()
        return config

    # ------------------------------------------------------------------
    # Ciclo de ejecución
    # ------------------------------------------------------------------

    def _iniciar_secuencial(self) -> None:
        if self.esta_ejecutando:
            return
        config = self._leer_configuracion_actual()
        if config is None:
            return
        self._experimento_actual = None
        self._cola_experimentos.clear()
        self._lanzar_coordinador(CoordinadorSecuencial(config))

    def _iniciar_multiproceso(self) -> None:
        if self.esta_ejecutando:
            return
        config = self._leer_configuracion_actual()
        if config is None:
            return
        self._experimento_actual = None
        self._cola_experimentos.clear()
        self._lanzar_coordinador(CoordinadorMultiproceso(config))

    def _iniciar_bateria_oficial(self) -> None:
        if self.esta_ejecutando:
            return
        if self._config_base is None:
            messagebox.showerror(
                "JSON requerido",
                "Cargue primero el archivo 'caso_distribucion.json' original.",
                parent=self.root,
            )
            return

        confirmar = messagebox.askyesno(
            "Batería oficial (18 corridas)",
            (
                "Se ejecutarán las 18 corridas oficiales:\n"
                "• 10 000 y 100 000 días (3 repeticiones por modo)\n"
                "• Secuencial, Multiproceso (1) y Multiproceso (2)\n"
                "• Semilla 2026, lote 100, prob. 0.10, demora 20 min\n\n"
                "¿Deseas iniciar ahora?"
            ),
            parent=self.root,
        )
        if not confirmar:
            return

        self._notebook.select(0)
        self.iniciar_plan_experimentos(generar_plan_experimentos())

    def iniciar_plan_experimentos(self, plan: list[CasoExperimento]) -> None:
        """Inicia secuencialmente una lista de experimentos dentro del bucle GUI."""
        if self.esta_ejecutando or self._config_base is None or not plan:
            return
        self._cola_experimentos = list(plan)
        self._total_experimentos_lote = len(plan)
        self._cancelando_bateria = False
        self._lanzar_siguiente_experimento()

    def _lanzar_siguiente_experimento(self) -> None:
        if self._cancelando_bateria or not self._cola_experimentos or self._config_base is None:
            finalizo_todo = (
                not self._cancelando_bateria
                and self._total_experimentos_lote > 0
                and not self._cola_experimentos
            )
            self._experimento_actual = None
            self._total_experimentos_lote = 0
            self._establecer_controles_ejecutando(False)
            if finalizo_todo:
                self._lbl_estado_mensaje.configure(
                    text="Batería oficial completada (18 corridas)."
                )
            return

        caso = self._cola_experimentos.pop(0)
        self._experimento_actual = caso
        config = caso.aplicar_a_config(self._config_base)
        self._aplicar_config_a_entradas(config)
        coordinador: CoordinadorEjecucion = (
            CoordinadorSecuencial(config)
            if caso.modo == ModoEjecucion.SECUENCIAL
            else CoordinadorMultiproceso(config)
        )
        self._lanzar_coordinador(coordinador)

    def _lanzar_coordinador(self, coordinador: CoordinadorEjecucion) -> None:
        self._coordinador = coordinador
        self._ultima_actualizacion_ui_s = 0.0
        self._establecer_controles_ejecutando(True)
        self._actualizar_badge(EstadoEjecucion.EJECUTANDO)

        try:
            self._coordinador.iniciar()
        except Exception as exc:
            self._establecer_controles_ejecutando(False)
            self._actualizar_badge(EstadoEjecucion.ERROR)
            messagebox.showerror(
                "Error al iniciar ejecución",
                f"No fue posible iniciar la simulación: {exc}",
                parent=self.root,
            )
            return

        self._refrescar_progreso_ui(self._coordinador.obtener_progreso(), forzar=True)
        self._programar_siguiente_paso()

    def _programar_siguiente_paso(self) -> None:
        if self._coordinador is None:
            return
        intervalo = (
            INTERVALO_SONDEO_SECUENCIAL_MS
            if self._coordinador.modo == ModoEjecucion.SECUENCIAL
            else INTERVALO_SONDEO_MULTIPROCESO_MS
        )
        self._after_id = self.root.after(intervalo, self._tick_ejecucion)

    def _tick_ejecucion(self) -> None:
        self._after_id = None
        if self._coordinador is None:
            return

        sigue_activo = self._coordinador.paso(
            presupuesto_segundos=PRESUPUESTO_BLOQUE_SECUENCIAL_S
        )
        progreso = self._coordinador.obtener_progreso()

        if sigue_activo:
            self._refrescar_progreso_ui(progreso, forzar=False)
            self._programar_siguiente_paso()
        else:
            self._refrescar_progreso_ui(progreso, forzar=True)
            resultado = self._coordinador.resultado
            if resultado is not None:
                self._procesar_resultado_final(resultado)

    def _solicitar_cancelacion(self) -> None:
        if self._coordinador is None or not self._coordinador.esta_activo:
            return
        self._cancelando_bateria = True
        self._cola_experimentos.clear()
        self._coordinador.solicitar_cancelacion()
        self._btn_cancelar.configure(state="disabled")
        self._actualizar_badge(EstadoEjecucion.CANCELANDO)
        self._refrescar_progreso_ui(self._coordinador.obtener_progreso(), forzar=True)

    # ------------------------------------------------------------------
    # Controles y progreso
    # ------------------------------------------------------------------

    def _establecer_controles_ejecutando(self, ejecutando: bool) -> None:
        estado_entradas = "disabled" if ejecutando else "normal"
        for entrada in self._entradas_parametros.values():
            entrada.configure(state=estado_entradas)

        if ejecutando:
            self._btn_secuencial.configure(state="disabled")
            self._btn_multiproceso.configure(state="disabled")
        else:
            valido = self._config_base is not None and not self._campos_invalidos
            estado_run = "normal" if valido else "disabled"
            self._btn_secuencial.configure(state=estado_run)
            self._btn_multiproceso.configure(state=estado_run)

        self._btn_restaurar.configure(state=estado_entradas)
        self._btn_cargar_json.configure(state=estado_entradas)
        self._btn_bateria.configure(state=estado_entradas)
        self._btn_exportar_csv.configure(state=estado_entradas)
        self._btn_limpiar_historial.configure(state=estado_entradas)
        self._btn_cancelar.configure(state="normal" if ejecutando else "disabled")
        icono_stop = self._iconos.obtener("stop_white" if ejecutando else "stop_muted")
        if icono_stop is not None:
            self._btn_cancelar.configure(image=icono_stop)

    def _actualizar_badge(self, estado: EstadoEjecucion) -> None:
        estilos_badge = {
            EstadoEjecucion.LISTO: ("LISTO", COLOR_NEUTRO_FONDO, COLOR_TEXTO_SEC),
            EstadoEjecucion.EJECUTANDO: ("EJECUTANDO", COLOR_INFO_FONDO, COLOR_INFO),
            EstadoEjecucion.CANCELANDO: ("CANCELANDO", COLOR_ADVERTENCIA_FONDO, COLOR_ADVERTENCIA),
            EstadoEjecucion.COMPLETADA: ("COMPLETADA", COLOR_EXITO_FONDO, COLOR_EXITO),
            EstadoEjecucion.CANCELADA: ("CANCELADA", COLOR_ADVERTENCIA_FONDO, COLOR_ADVERTENCIA),
            EstadoEjecucion.ERROR: ("ERROR", COLOR_ERROR_FONDO, COLOR_PELIGRO),
        }
        texto, fondo, fg = estilos_badge[estado]
        self._badge_estado.configure(text=texto, bg=fondo, fg=fg)

    def _refrescar_progreso_ui(
        self, progreso: ProgresoEjecucion, *, forzar: bool
    ) -> None:
        ahora = time.perf_counter()
        if not forzar and (ahora - self._ultima_actualizacion_ui_s) < (
            INTERVALO_ACTUALIZACION_UI_MS / 1000.0
        ):
            return
        self._ultima_actualizacion_ui_s = ahora

        prefijo = ""
        if self._experimento_actual is not None and self._total_experimentos_lote > 0:
            prefijo = f"[{self._experimento_actual.indice}/{self._total_experimentos_lote}] "

        if progreso.modo == ModoEjecucion.SECUENCIAL:
            modo_info = "Secuencial"
        else:
            pids_txt = (
                f" · PIDs {', '.join(map(str, progreso.pids_trabajadores))}"
                if progreso.pids_trabajadores
                else ""
            )
            modo_info = f"Multiproceso ({progreso.trabajadores_configurados}p{pids_txt})"

        self._lbl_estado_mensaje.configure(
            text=f"{prefijo}{modo_info} · {progreso.tiempo_transcurrido_s:.3f} s"
        )
        self._progreso_var.set(progreso.porcentaje)
        self._lbl_porcentaje.configure(
            text=f"{progreso.porcentaje:.1f} % ({progreso.dias_completados:,} / {progreso.dias_solicitados:,})"
        )

    def _procesar_resultado_final(self, resultado: ResultadoEjecucion) -> None:
        self._ultimo_resultado = resultado
        self._actualizar_badge(resultado.estado)

        if resultado.estado == EstadoEjecucion.COMPLETADA:
            if resultado.modo == ModoEjecucion.SECUENCIAL:
                self._ultimo_secuencial = resultado
            else:
                self._ultimo_multiproceso = resultado
        self._actualizar_comparacion()

        repeticion = self._asignar_numero_repeticion(resultado)
        registro = construir_registro_experimento(resultado, repeticion=repeticion)
        indice_nuevo = self._agregar_al_historial(registro, resultado)
        self._inspeccionar_corrida(indice_nuevo)

        if resultado.estado == EstadoEjecucion.ERROR:
            self._cancelando_bateria = True
            self._cola_experimentos.clear()
            self._establecer_controles_ejecutando(False)
            detalle = resultado.error_mensaje or "Error inesperado durante la ejecución."
            messagebox.showerror("Error en la ejecución", detalle, parent=self.root)
            return

        if self._cola_experimentos and not self._cancelando_bateria:
            self.root.after(20, self._lanzar_siguiente_experimento)
        else:
            termino_bateria = (
                self._experimento_actual is not None
                and not self._cancelando_bateria
                and not self._cola_experimentos
            )
            self._experimento_actual = None
            self._total_experimentos_lote = 0
            self._establecer_controles_ejecutando(False)
            if termino_bateria:
                self._lbl_estado_mensaje.configure(
                    text="Batería oficial completada (18 corridas)."
                )

    def _asignar_numero_repeticion(self, resultado: ResultadoEjecucion) -> int:
        if self._experimento_actual is not None:
            return self._experimento_actual.repeticion
        trab_txt = (
            "N/A"
            if resultado.trabajadores_usados is None
            else str(resultado.trabajadores_usados)
        )
        clave = (
            resultado.config.dias,
            resultado.modo.value,
            trab_txt,
            resultado.config.tamano_lote,
            resultado.config.semilla_base,
            resultado.config.probabilidad_incidente,
            resultado.config.demora_incidente_minutos,
        )
        actual = self._conteo_repeticiones.get(clave, 0) + 1
        self._conteo_repeticiones[clave] = actual
        return actual

    # ------------------------------------------------------------------
    # Historial e inspección de corridas
    # ------------------------------------------------------------------

    def _agregar_al_historial(
        self, registro: RegistroExperimento, resultado: ResultadoEjecucion
    ) -> int:
        indice = len(self._historial)
        self._historial.append(registro)
        self._resultados_historial.append(resultado)

        entr_txt = (
            "Sin datos"
            if registro.entregas_puntuales_pct == "sin datos"
            else f"{float(registro.entregas_puntuales_pct):.2f} %"
        )
        jorn_txt = (
            "Sin datos"
            if registro.jornadas_puntuales_pct == "sin datos"
            else f"{float(registro.jornadas_puntuales_pct):.2f} %"
        )
        costo_txt = (
            "Sin datos"
            if registro.costo_promedio_diario_usd == "sin datos"
            else f"${float(registro.costo_promedio_diario_usd):.2f}"
        )
        rend = calcular_rendimiento(registro.dias_completados, registro.segundos)
        rend_txt = "—" if rend is None else f"{rend:,.0f}"

        item_id = str(indice)
        self._tabla_historial.insert(
            "",
            "end",
            iid=item_id,
            values=(
                indice + 1,
                f"{registro.tamano:,}",
                registro.modo.capitalize(),
                registro.trabajadores,
                registro.repeticion,
                f"{registro.segundos:.4f} s",
                rend_txt,
                registro.estado.capitalize(),
                entr_txt,
                jorn_txt,
                costo_txt,
            ),
        )
        self._tabla_historial.selection_set(item_id)
        self._tabla_historial.see(item_id)

        n = len(self._historial)
        self._lbl_conteo_historial.configure(
            text=f"{n} {'corrida' if n == 1 else 'corridas'} · doble clic → resumen"
        )
        return indice

    def _al_seleccionar_historial(self, _evento: Any = None) -> None:
        seleccion = self._tabla_historial.selection()
        if not seleccion:
            self._btn_ver_resumen.configure(state="disabled")
            self._btn_ver_recorrido.configure(state="disabled")
            self._btn_ir_recorrido_desde_resumen.configure(state="disabled")
            return
        try:
            indice = int(seleccion[0])
        except ValueError:
            return
        if 0 <= indice < len(self._resultados_historial):
            self._inspeccionar_corrida(indice)

    def _al_doble_clic_historial(self, _evento: Any = None) -> None:
        if self._resultado_inspeccionado is not None:
            self._notebook.select(1)

    def _abrir_pestana_seleccionada(self, pestana_idx: int) -> None:
        if self._resultado_inspeccionado is not None:
            self._notebook.select(pestana_idx)

    def _inspeccionar_corrida(self, indice: int) -> None:
        if not (0 <= indice < len(self._resultados_historial)):
            return
        resultado = self._resultados_historial[indice]
        self._resultado_inspeccionado = resultado
        self._indice_inspeccionado = indice
        self._btn_ver_resumen.configure(state="normal")
        self._btn_ver_recorrido.configure(state="normal")
        self._btn_ir_recorrido_desde_resumen.configure(state="normal")

        self._mostrar_resumen(resultado, numero_corrida=indice + 1)
        self._actualizar_preview_historial(resultado, numero_corrida=indice + 1)

        if resultado.acumulador.dias_completados > 0:
            simulador = SimuladorDistribucion(resultado.config)
            hubo_retrasos = resultado.acumulador.entregas_tardias > 0
            self._dia_inspeccionado = simulador.buscar_dia_ejemplo(
                con_retraso=hubo_retrasos,
                max_dias_revisar=min(resultado.acumulador.dias_completados, 300),
            )
            self._actualizar_vista_recorrido_dia()
        else:
            self._detalle_jornada_actual = None
            self._actualizar_controles_dia(habilitados=False)
            self._redibujar_canvas_rutas()

    def _actualizar_preview_historial(
        self, resultado: ResultadoEjecucion, *, numero_corrida: int
    ) -> None:
        res = resultado.resumen
        acc = resultado.acumulador
        if res.sin_datos:
            self._lbl_preview_texto.configure(
                text=f"Corrida #{numero_corrida}: sin jornadas completadas.",
                bg=COLOR_NEUTRO_FONDO,
                fg=COLOR_TEXTO_SEC,
            )
            return

        assert res.jornadas_puntuales_pct is not None
        assert res.costo_promedio_diario_usd is not None
        ruta_critica = max(res.por_ruta, key=lambda r: r.entregas_tardias, default=None)
        extra = ""
        if ruta_critica is not None and acc.entregas_tardias > 0:
            share = 100.0 * ruta_critica.entregas_tardias / acc.entregas_tardias
            extra = f" · {ruta_critica.vehiculo_id} concentra {share:.1f} % de los atrasos"

        if resultado.estado == EstadoEjecucion.CANCELADA:
            msg = f"Corrida #{numero_corrida} cancelada ({acc.dias_completados:,}/{resultado.config.dias:,} días) · No concluyente para meta del 95 %"
            bg, fg = COLOR_ADVERTENCIA_FONDO, COLOR_ADVERTENCIA
        elif res.cumple_meta:
            msg = f"Corrida #{numero_corrida} · Cumple la meta ({res.jornadas_puntuales_pct:.2f} % >= 95 %){extra} · Costo ${res.costo_promedio_diario_usd:.2f}/día"
            bg, fg = COLOR_EXITO_FONDO, COLOR_EXITO
        else:
            msg = f"Corrida #{numero_corrida} · No alcanza la meta ({res.jornadas_puntuales_pct:.2f} % < 95 %){extra} · Costo ${res.costo_promedio_diario_usd:.2f}/día"
            bg, fg = COLOR_ERROR_FONDO, COLOR_PELIGRO

        self._lbl_preview_texto.configure(text=msg, bg=bg, fg=fg)

    # ------------------------------------------------------------------
    # Presentación de Resumen y Recorrido
    # ------------------------------------------------------------------

    def _mostrar_resumen(
        self, resultado: ResultadoEjecucion, *, numero_corrida: int | None = None
    ) -> None:
        res = resultado.resumen
        acc = resultado.acumulador
        prefijo = f"Corrida #{numero_corrida} · " if numero_corrida is not None else ""
        modo_txt = (
            "Secuencial"
            if resultado.trabajadores_usados is None
            else f"Multiproceso ({resultado.trabajadores_usados} proc.)"
        )
        rend = calcular_rendimiento(acc.dias_completados, resultado.duracion_segundos)
        rend_txt = f" · {rend:,.0f} días/s" if rend is not None else ""
        self._lbl_corrida_actual.configure(
            text=(
                f"{prefijo}{acc.dias_completados:,} / {resultado.config.dias:,} días · "
                f"{modo_txt} · {resultado.duracion_segundos:.4f} s{rend_txt}"
            )
        )

        if res.sin_datos:
            self._kpi_entregas[0].configure(text="Sin datos")
            self._kpi_entregas[1].configure(text="0 entregas")
            self._kpi_jornadas[0].configure(text="Sin datos")
            self._kpi_jornadas[1].configure(text="meta: 95 %")
            self._kpi_retraso[0].configure(text="Sin datos")
            self._kpi_retraso[1].configure(text="sin jornadas")
            self._kpi_costo[0].configure(text="Sin datos")
            self._kpi_costo[1].configure(text="sin jornadas")
        else:
            assert res.entregas_puntuales_pct is not None
            assert res.jornadas_puntuales_pct is not None
            assert res.retraso_promedio_minutos is not None
            assert res.costo_promedio_diario_usd is not None

            total_entregas = acc.entregas_puntuales + acc.entregas_tardias
            costo_fijo = len(resultado.config.rutas) * resultado.config.costo_vehiculo_usd
            multa_prom = max(0.0, res.costo_promedio_diario_usd - costo_fijo)

            self._kpi_entregas[0].configure(text=f"{res.entregas_puntuales_pct:.2f} %")
            self._kpi_entregas[1].configure(
                text=f"{acc.entregas_puntuales:,} de {total_entregas:,}"
            )
            self._kpi_jornadas[0].configure(text=f"{res.jornadas_puntuales_pct:.2f} %")
            self._kpi_jornadas[1].configure(
                text=f"~{round(res.jornadas_puntuales_pct)} de cada 100 días"
            )
            self._kpi_retraso[0].configure(text=f"{res.retraso_promedio_minutos:.2f} min")
            self._kpi_retraso[1].configure(text=f"{acc.entregas_tardias:,} entregas tardías")
            self._kpi_costo[0].configure(text=f"${res.costo_promedio_diario_usd:.2f}")
            self._kpi_costo[1].configure(
                text=f"${costo_fijo:.0f} fijos + ${multa_prom:.2f} multas"
            )

        meta_pct = resultado.config.meta_jornadas_puntuales * 100.0
        ruta_critica = max(res.por_ruta, key=lambda r: r.entregas_tardias, default=None)
        detalle_critica = ""
        if ruta_critica is not None and acc.entregas_tardias > 0:
            pct_share = 100.0 * ruta_critica.entregas_tardias / acc.entregas_tardias
            detalle_critica = (
                f" {ruta_critica.vehiculo_id} concentra el {pct_share:.1f} % "
                f"de los retrasos ({ruta_critica.entregas_tardias:,} entregas tardías)."
            )

        if resultado.estado == EstadoEjecucion.ERROR:
            self._banner_meta.configure(
                text=f"Ejecución con error: {resultado.error_mensaje}",
                bg=COLOR_ERROR_FONDO,
                fg=COLOR_PELIGRO,
            )
        elif res.sin_datos:
            self._banner_meta.configure(
                text="Sin datos: no se completó ninguna jornada para evaluar la meta del 95 %.",
                bg=COLOR_NEUTRO_FONDO,
                fg=COLOR_TEXTO_SEC,
            )
        elif resultado.estado == EstadoEjecucion.CANCELADA or res.cumple_meta is None:
            self._banner_meta.configure(
                text=(
                    f"Ejecución cancelada ({acc.dias_completados:,} de {resultado.config.dias:,} días): "
                    f"no se utiliza para concluir cumplimiento de la meta del {meta_pct:.0f} %."
                ),
                bg=COLOR_ADVERTENCIA_FONDO,
                fg=COLOR_ADVERTENCIA,
            )
        elif res.cumple_meta:
            self._banner_meta.configure(
                text=(
                    f"Cumple la meta del {meta_pct:.0f} % ({res.jornadas_puntuales_pct:.2f} % de días completos a tiempo)."
                    f"{detalle_critica}"
                ),
                bg=COLOR_EXITO_FONDO,
                fg=COLOR_EXITO,
            )
        else:
            self._banner_meta.configure(
                text=(
                    f"No alcanza la meta del {meta_pct:.0f} % ({res.jornadas_puntuales_pct:.2f} % de días completos a tiempo)."
                    f"{detalle_critica}"
                ),
                bg=COLOR_ERROR_FONDO,
                fg=COLOR_PELIGRO,
            )

        for item in self._tabla_rutas.get_children():
            self._tabla_rutas.delete(item)
        for ruta in res.por_ruta:
            pct_txt = (
                "Sin datos"
                if ruta.porcentaje_puntuales is None
                else f"{ruta.porcentaje_puntuales:.2f} %"
            )
            ret_txt = (
                "Sin datos"
                if ruta.retraso_promedio_minutos is None
                else f"{ruta.retraso_promedio_minutos:.2f} min"
            )
            if res.sin_datos:
                aporte_txt = "Sin datos"
            elif acc.entregas_tardias == 0:
                aporte_txt = "0.0 %"
            else:
                aporte_txt = f"{100.0 * ruta.entregas_tardias / acc.entregas_tardias:.1f} %"

            self._tabla_rutas.insert(
                "",
                "end",
                values=(
                    ruta.vehiculo_id,
                    f"{ruta.entregas_puntuales:,}",
                    f"{ruta.entregas_tardias:,}",
                    pct_txt,
                    aporte_txt,
                    ret_txt,
                ),
            )

        pids_txt = (
            ", ".join(str(p) for p in resultado.pids_trabajadores)
            if resultado.pids_trabajadores
            else "N/A"
        )
        self._lbl_detalle_ejecucion.configure(
            text=(
                f"Semilla: {resultado.config.semilla_base} · Lote: {resultado.config.tamano_lote} · "
                f"Prob. incidente: {resultado.config.probabilidad_incidente:g} · "
                f"Demora: {resultado.config.demora_incidente_minutos} min · "
                f"PIDs: {pids_txt} · Estimación bajo supuestos del modelo."
            )
        )

    def _actualizar_controles_dia(self, *, habilitados: bool) -> None:
        estado = "normal" if habilitados else "disabled"
        self._btn_dia_prev.configure(state=estado)
        self._btn_dia_sig.configure(state=estado)
        self._btn_dia_tardio.configure(state=estado)
        self._btn_dia_puntual.configure(state=estado)

    def _cambiar_dia_inspeccionado(self, delta: int) -> None:
        if self._resultado_inspeccionado is None:
            return
        max_dias = self._resultado_inspeccionado.acumulador.dias_completados
        if max_dias <= 0:
            return
        self._dia_inspeccionado = max(0, min(max_dias - 1, self._dia_inspeccionado + delta))
        self._actualizar_vista_recorrido_dia()

    def _ir_a_dia_ejemplo(self, *, con_retraso: bool) -> None:
        if self._resultado_inspeccionado is None:
            return
        max_dias = self._resultado_inspeccionado.acumulador.dias_completados
        if max_dias <= 0:
            return
        sim = SimuladorDistribucion(self._resultado_inspeccionado.config)
        limite = min(max_dias, 500)
        for offset in range(1, limite + 1):
            candidato = (self._dia_inspeccionado + offset) % max_dias
            jornada = sim.simular_jornada(candidato)
            if con_retraso and not jornada.jornada_puntual:
                self._dia_inspeccionado = candidato
                self._actualizar_vista_recorrido_dia()
                return
            if not con_retraso and jornada.jornada_puntual:
                self._dia_inspeccionado = candidato
                self._actualizar_vista_recorrido_dia()
                return
        self._actualizar_vista_recorrido_dia()

    def _actualizar_vista_recorrido_dia(self) -> None:
        if self._resultado_inspeccionado is None:
            self._detalle_jornada_actual = None
            self._actualizar_controles_dia(habilitados=False)
            self._redibujar_canvas_rutas()
            return

        sim = SimuladorDistribucion(self._resultado_inspeccionado.config)
        detalle = sim.simular_jornada_detallada(self._dia_inspeccionado)
        self._detalle_jornada_actual = detalle
        self._actualizar_controles_dia(habilitados=True)

        corrida_num = (self._indice_inspeccionado or 0) + 1
        self._lbl_titulo_recorrido.configure(
            text=f"Día simulado #{detalle.id_dia + 1:,} de {self._resultado_inspeccionado.acumulador.dias_completados:,}"
        )
        self._lbl_recorrido_corrida.configure(
            text=f"Corrida #{corrida_num} · Semilla día {self._resultado_inspeccionado.config.semilla_base + detalle.id_dia}"
        )

        if detalle.jornada_puntual:
            self._badge_dia.configure(
                text=f"12/12 a tiempo · Costo ${detalle.costo_total_usd:.0f}",
                bg=COLOR_EXITO_FONDO,
                fg=COLOR_EXITO,
            )
        else:
            self._badge_dia.configure(
                text=(
                    f"{detalle.entregas_tardias} entrega(s) tardía(s) "
                    f"(+{detalle.retraso_total_min} min) · Costo ${detalle.costo_total_usd:.0f}"
                ),
                bg=COLOR_ERROR_FONDO,
                fg=COLOR_PELIGRO,
            )

        self._lbl_explicacion_dia.configure(text=self._construir_explicacion_dia(detalle))
        self._redibujar_canvas_rutas()

    def _construir_explicacion_dia(self, detalle: DetalleJornada) -> str:
        partes: list[str] = []
        for ruta in detalle.rutas:
            fin_txt = formatear_hora_minutos(ruta.hora_fin_min)
            inc_tramos = [
                f"{p.origen_id}→{p.cliente_id}" for p in ruta.paradas if p.hay_incidente
            ]
            inc_txt = (
                f" con {len(inc_tramos)} incidente(s) ({', '.join(inc_tramos)})"
                if inc_tramos
                else " sin incidentes"
            )
            if ruta.entregas_tardias == 0:
                partes.append(f"{ruta.vehiculo_id} terminó a las {fin_txt}{inc_txt} (todas a tiempo).")
            else:
                tardias_ids = ", ".join(p.cliente_id for p in ruta.paradas if not p.puntual)
                partes.append(
                    f"{ruta.vehiculo_id} terminó a las {fin_txt}{inc_txt} y llegó tarde a {tardias_ids} "
                    f"(+{ruta.retraso_total_min} min de retraso)."
                )
        return "  ".join(partes)

    def _redibujar_canvas_rutas(self, _evento: Any = None) -> None:
        canvas = self._canvas_rutas
        canvas.delete("all")

        ancho = max(canvas.winfo_width(), 720)
        alto = max(canvas.winfo_height(), 300)

        if self._detalle_jornada_actual is None or self._resultado_inspeccionado is None:
            canvas.create_text(
                ancho / 2,
                alto / 2,
                text="Selecciona una corrida del historial para visualizar el recorrido de ida de V1 y V2.",
                fill=COLOR_TEXTO_SEC,
                font=("DejaVu Sans", 10),
            )
            return

        detalle = self._detalle_jornada_actual
        cfg = self._resultado_inspeccionado.config
        hora_salida_txt = formatear_hora_minutos(cfg.hora_salida_minutos)
        hora_limite_txt = formatear_hora_minutos(cfg.hora_limite_minutos)

        n_rutas = max(1, len(detalle.rutas))
        margen_izq = 122
        margen_der = 46
        margen_sup = 24
        margen_inf = 38
        alto_util = max(210, alto - margen_sup - margen_inf)
        espacio_carril = alto_util / n_rutas

        for idx_ruta, ruta in enumerate(detalle.rutas):
            cy = margen_sup + espacio_carril * idx_ruta + espacio_carril * 0.48

            # Tarjeta compacta del vehículo a la izquierda.
            color_veh = COLOR_EXITO if ruta.entregas_tardias == 0 else COLOR_PELIGRO
            fondo_veh = COLOR_EXITO_FONDO if ruta.entregas_tardias == 0 else COLOR_ERROR_FONDO
            canvas.create_rectangle(
                16,
                cy - 32,
                98,
                cy + 32,
                fill=fondo_veh,
                outline=color_veh,
                width=1.5,
            )
            canvas.create_text(
                57,
                cy - 11,
                text=ruta.vehiculo_id,
                fill=color_veh,
                font=("DejaVu Sans", 12, "bold"),
            )
            canvas.create_text(
                57,
                cy + 11,
                text=f"Fin {formatear_hora_minutos(ruta.hora_fin_min)}",
                fill=COLOR_TEXTO,
                font=("DejaVu Sans", 8, "bold"),
            )

            n_nodos = 1 + len(ruta.paradas)
            ancho_linea = max(420, ancho - margen_izq - margen_der)
            paso_x = ancho_linea / max(1, n_nodos - 1)

            # Nodo depósito (DEP).
            x_dep = margen_izq
            r_dep = 19
            canvas.create_oval(
                x_dep - r_dep,
                cy - r_dep,
                x_dep + r_dep,
                cy + r_dep,
                fill=COLOR_INK,
                outline=COLOR_INK,
            )
            canvas.create_text(
                x_dep,
                cy,
                text="DEP",
                fill="#FFFFFF",
                font=("DejaVu Sans", 8, "bold"),
            )
            canvas.create_text(
                x_dep,
                cy + r_dep + 14,
                text=hora_salida_txt,
                fill=COLOR_TEXTO_SEC,
                font=("DejaVu Sans", 8, "bold"),
            )

            x_prev = x_dep
            for idx_p, parada in enumerate(ruta.paradas, start=1):
                x_curr = margen_izq + paso_x * idx_p
                color_tramo = COLOR_INCIDENTE if parada.hay_incidente else "#94A3B8"
                grosor_tramo = 3 if parada.hay_incidente else 2

                canvas.create_line(
                    x_prev + 20,
                    cy,
                    x_curr - 21,
                    cy,
                    fill=color_tramo,
                    width=grosor_tramo,
                    arrow=tk.LAST,
                    arrowshape=(8, 10, 4),
                )

                xm = (x_prev + x_curr) / 2
                canvas.create_text(
                    xm,
                    cy - 14,
                    text=f"{parada.viaje_min}m",
                    fill=COLOR_TEXTO_SEC,
                    font=("DejaVu Sans", 8),
                )
                if parada.hay_incidente:
                    canvas.create_text(
                        xm,
                        cy - 28,
                        text=f"+{parada.demora_incidente_min}m inc.",
                        fill=COLOR_INCIDENTE,
                        font=("DejaVu Sans", 8, "bold"),
                    )

                r_nodo = 20
                color_nodo = COLOR_EXITO_NODO if parada.puntual else COLOR_PELIGRO
                canvas.create_oval(
                    x_curr - r_nodo,
                    cy - r_nodo,
                    x_curr + r_nodo,
                    cy + r_nodo,
                    fill=color_nodo,
                    outline="#FFFFFF",
                    width=2,
                )
                canvas.create_text(
                    x_curr,
                    cy,
                    text=parada.cliente_id,
                    fill="#FFFFFF",
                    font=("DejaVu Sans", 8, "bold"),
                )

                canvas.create_text(
                    x_curr,
                    cy + r_nodo + 13,
                    text=formatear_hora_minutos(parada.hora_fin_min),
                    fill=COLOR_TEXTO if parada.puntual else COLOR_PELIGRO,
                    font=("DejaVu Sans", 8, "bold"),
                )
                sub_txt = (
                    f"+{parada.retraso_min}m tarde"
                    if not parada.puntual
                    else f"desc {parada.descarga_min}m"
                )
                canvas.create_text(
                    x_curr,
                    cy + r_nodo + 26,
                    text=sub_txt,
                    fill=COLOR_PELIGRO if not parada.puntual else COLOR_TEXTO_SEC,
                    font=("DejaVu Sans", 8, "bold" if not parada.puntual else "normal"),
                )
                x_prev = x_curr

            if idx_ruta < n_rutas - 1:
                y_sep = margen_sup + espacio_carril * (idx_ruta + 1)
                canvas.create_line(
                    16,
                    y_sep,
                    ancho - 16,
                    y_sep,
                    fill=COLOR_BORDE,
                    dash=(4, 4),
                )

        # Leyenda limpia en la parte inferior.
        y_leg = alto - 15
        leyenda = (
            f"Verde: entrega a tiempo (<= {hora_limite_txt})   ·   "
            f"Rojo: entrega tardía (> {hora_limite_txt})   ·   "
            "Naranja: incidente en tramo   ·   Ruta solo de ida"
        )
        canvas.create_text(
            18,
            y_leg,
            text=leyenda,
            anchor="w",
            fill=COLOR_TEXTO_SEC,
            font=("DejaVu Sans", 8),
        )

    # ------------------------------------------------------------------
    # Comparación de rendimiento (Ts, Tp, S, E y equivalencia)
    # ------------------------------------------------------------------

    def _actualizar_comparacion(self) -> None:
        for item in self._tabla_comparacion.get_children():
            self._tabla_comparacion.delete(item)

        seq = self._ultimo_secuencial
        par = self._ultimo_multiproceso

        # Actualizar KPI cards de rendimiento.
        if seq is not None:
            rend_s = calcular_rendimiento(seq.acumulador.dias_completados, seq.duracion_segundos)
            self._kpi_ts[0].configure(text=f"{seq.duracion_segundos:.4f} s")
            self._kpi_ts[1].configure(
                text=f"{rend_s:,.0f} días/s" if rend_s is not None else "—"
            )
        else:
            self._kpi_ts[0].configure(text="—")
            self._kpi_ts[1].configure(text="pendiente")

        if par is not None:
            rend_p = calcular_rendimiento(par.acumulador.dias_completados, par.duracion_segundos)
            self._kpi_tp[0].configure(text=f"{par.duracion_segundos:.4f} s")
            self._kpi_tp[1].configure(
                text=(
                    f"{par.trabajadores_usados} proc. · {rend_p:,.0f} días/s"
                    if rend_p is not None
                    else "—"
                )
            )
        else:
            self._kpi_tp[0].configure(text="—")
            self._kpi_tp[1].configure(text="pendiente")

        equivalentes = (
            seq is not None
            and par is not None
            and configuraciones_son_equivalentes(seq.config, par.config)
        )
        conteos_iguales = (
            equivalentes
            and seq is not None
            and par is not None
            and acumuladores_son_equivalentes(seq.acumulador, par.acumulador)
        )

        if equivalentes and seq is not None and par is not None and par.trabajadores_usados:
            comp = calcular_comparacion_rendimiento(
                dias=seq.config.dias,
                tiempo_secuencial=seq.duracion_segundos,
                tiempo_paralelo=par.duracion_segundos,
                trabajadores=par.trabajadores_usados,
            )
            if comp.aceleramiento is not None and comp.eficiencia is not None:
                self._kpi_speedup[0].configure(text=f"{comp.aceleramiento:.2f}x")
                self._kpi_speedup[1].configure(
                    text=(
                        "más rápido que secuencial"
                        if comp.aceleramiento >= 1.0
                        else "mayor sobrecarga que ganancia"
                    )
                )
                self._kpi_eficiencia[0].configure(text=f"{comp.eficiencia * 100:.1f} %")
                self._kpi_eficiencia[1].configure(
                    text=f"E = {comp.eficiencia:.3f} (p = {par.trabajadores_usados})"
                )
            else:
                self._kpi_speedup[0].configure(text="—")
                self._kpi_eficiencia[0].configure(text="—")
        else:
            self._kpi_speedup[0].configure(text="—")
            self._kpi_speedup[1].configure(text="S = Ts / Tp")
            self._kpi_eficiencia[0].configure(text="—")
            self._kpi_eficiencia[1].configure(text="E = S / p")

        if seq is None and par is None:
            self._banner_equivalencia.configure(
                text="Ejecuta Secuencial y Multiproceso con la misma configuración para comparar tiempos y equivalencia.",
                bg=COLOR_NEUTRO_FONDO,
                fg=COLOR_TEXTO_SEC,
            )
            return

        if seq is None or par is None:
            falta = "Multiproceso" if par is None else "Secuencial"
            self._banner_equivalencia.configure(
                text=f"Falta una corrida completa en modo {falta} para calcular S, E y verificar equivalencia.",
                bg=COLOR_INFO_FONDO,
                fg=COLOR_INFO,
            )
        elif not equivalentes:
            self._banner_equivalencia.configure(
                text="Las últimas corridas completas usan configuraciones distintas (ejecuta ambos con los mismos parámetros).",
                bg=COLOR_ADVERTENCIA_FONDO,
                fg=COLOR_ADVERTENCIA,
            )
        elif conteos_iguales:
            self._banner_equivalencia.configure(
                text="Equivalencia verificada: todos los conteos enteros y medias coinciden exactamente entre ambos modos.",
                bg=COLOR_EXITO_FONDO,
                fg=COLOR_EXITO,
            )
        else:
            self._banner_equivalencia.configure(
                text="Atención: se detectaron diferencias entre los resultados secuencial y multiproceso.",
                bg=COLOR_ERROR_FONDO,
                fg=COLOR_PELIGRO,
            )

        def _val(res: ResultadoEjecucion | None, fn: Any) -> str:
            return "—" if res is None else str(fn(res))

        filas: list[tuple[str, str, str, str]] = [
            (
                "Escenarios (días)",
                _val(seq, lambda r: f"{r.config.dias:,}"),
                _val(par, lambda r: f"{r.config.dias:,}"),
                "Equivalente" if equivalentes else "Distinto / Pendiente",
            ),
            (
                "Semilla / Días por lote",
                _val(seq, lambda r: f"{r.config.semilla_base} / {r.config.tamano_lote}"),
                _val(par, lambda r: f"{r.config.semilla_base} / {r.config.tamano_lote}"),
                "Misma semilla"
                if (seq and par and seq.config.semilla_base == par.config.semilla_base)
                else "—",
            ),
            (
                "Procesos / PIDs",
                "No aplica",
                _val(
                    par,
                    lambda r: f"{r.trabajadores_usados} ({', '.join(map(str, r.pids_trabajadores))})",
                ),
                "—",
            ),
            (
                "Entregas a tiempo",
                _val(seq, lambda r: f"{r.acumulador.entregas_puntuales:,}"),
                _val(par, lambda r: f"{r.acumulador.entregas_puntuales:,}"),
                "Idéntico" if conteos_iguales else "—",
            ),
            (
                "Entregas tardías",
                _val(seq, lambda r: f"{r.acumulador.entregas_tardias:,}"),
                _val(par, lambda r: f"{r.acumulador.entregas_tardias:,}"),
                "Idéntico" if conteos_iguales else "—",
            ),
            (
                "Días sin retraso",
                _val(seq, lambda r: f"{r.acumulador.jornadas_completamente_puntuales:,}"),
                _val(par, lambda r: f"{r.acumulador.jornadas_completamente_puntuales:,}"),
                "Idéntico" if conteos_iguales else "—",
            ),
            (
                "Retraso acumulado (min)",
                _val(seq, lambda r: f"{r.acumulador.retraso_total_minutos:,}"),
                _val(par, lambda r: f"{r.acumulador.retraso_total_minutos:,}"),
                "Idéntico" if conteos_iguales else "—",
            ),
            (
                "Costo promedio diario",
                _val(seq, lambda r: f"${r.resumen.costo_promedio_diario_usd:.4f}"),
                _val(par, lambda r: f"${r.resumen.costo_promedio_diario_usd:.4f}"),
                "Equivalente" if conteos_iguales else "—",
            ),
        ]

        for fila in filas:
            self._tabla_comparacion.insert("", "end", values=fila)

    def _limpiar_historial(self) -> None:
        if self.esta_ejecutando:
            return
        self._historial.clear()
        self._resultados_historial.clear()
        self._conteo_repeticiones.clear()
        self._resultado_inspeccionado = None
        self._indice_inspeccionado = None
        self._detalle_jornada_actual = None
        for item in self._tabla_historial.get_children():
            self._tabla_historial.delete(item)
        self._btn_ver_resumen.configure(state="disabled")
        self._btn_ver_recorrido.configure(state="disabled")
        self._btn_ir_recorrido_desde_resumen.configure(state="disabled")
        self._lbl_conteo_historial.configure(
            text="0 corridas · doble clic → resumen"
        )
        self._lbl_preview_texto.configure(
            text="Ejecuta una simulación y haz clic en una corrida para ver su resumen o recorrido.",
            bg=COLOR_NEUTRO_FONDO,
            fg=COLOR_TEXTO_SEC,
        )
        self._actualizar_controles_dia(habilitados=False)
        self._redibujar_canvas_rutas()

    def _exportar_historial_csv(self) -> None:
        if self.esta_ejecutando:
            return
        if not self._historial:
            messagebox.showinfo(
                "Sin registros para exportar",
                "Ejecuta al menos una simulación antes de descargar el archivo CSV.",
                parent=self.root,
            )
            return

        ruta_destino = filedialog.asksaveasfilename(
            parent=self.root,
            title="Guardar resultados experimentales en CSV",
            defaultextension=".csv",
            initialfile="resultados_experimentos.csv",
            filetypes=[("Archivos CSV", "*.csv"), ("Todos los archivos", "*.*")],
        )
        if not ruta_destino:
            return

        try:
            guardado = exportar_registros_csv(self._historial, ruta_destino)
        except OSError as exc:
            messagebox.showerror(
                "Error al guardar CSV",
                f"No se pudo escribir el archivo: {exc}",
                parent=self.root,
            )
            return

        messagebox.showinfo(
            "CSV descargado",
            f"Se guardaron {len(self._historial)} registro(s) en:\n{guardado}",
            parent=self.root,
        )

    # ------------------------------------------------------------------
    # Cierre limpio de ventana con trabajadores activos
    # ------------------------------------------------------------------

    def cerrar_recursos_activos(self, timeout_segundos: float = 5.0) -> None:
        """Detiene temporizadores y libera procesos/colas de forma ordenada."""
        self._cancelando_bateria = True
        self._cola_experimentos.clear()

        if self._after_id is not None:
            try:
                self.root.after_cancel(self._after_id)
            except tk.TclError:
                pass
            self._after_id = None

        if self._coordinador is not None and self._coordinador.esta_activo:
            self._coordinador.cerrar_ordenadamente(timeout_segundos=timeout_segundos)

    def _al_cerrar_ventana(self) -> None:
        self.cerrar_recursos_activos(timeout_segundos=5.0)
        self.root.destroy()


def lanzar_aplicacion(ruta_json: str | Path | None = None) -> None:
    """Crea la ventana raíz de Tkinter y ejecuta el bucle principal."""
    ruta_por_defecto = Path(__file__).resolve().parent.parent / "caso_distribucion.json"
    ruta = Path(ruta_json) if ruta_json is not None else ruta_por_defecto

    root = tk.Tk()
    AplicacionSimulacionGUI(root, ruta_json=ruta)
    root.mainloop()
