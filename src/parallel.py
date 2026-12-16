"""Coordinación de ejecución secuencial por bloques y multiproceso con spawn."""

from __future__ import annotations

import multiprocessing
import os
import queue
import sys
import time
import traceback
from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum
from typing import Any

from src.config import validar_configuracion
from src.metrics import ResumenEjecucion, calcular_resumen
from src.models import AcumuladorGlobal, ConfiguracionCaso
from src.simulation import SimuladorDistribucion, generar_lotes


class ModoEjecucion(str, Enum):
    """Modos soportados de ejecución de la simulación."""

    SECUENCIAL = "secuencial"
    MULTIPROCESO = "multiproceso"


class EstadoEjecucion(str, Enum):
    """Ciclo de vida de una ejecución controlada por un coordinador."""

    LISTO = "listo"
    EJECUTANDO = "ejecutando"
    CANCELANDO = "cancelando"
    COMPLETADA = "completada"
    CANCELADA = "cancelada"
    ERROR = "error"


# ---------------------------------------------------------------------------
# Protocolo de mensajes serializables (aptos para contexto spawn)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class TareaLote:
    """Lote identificado de escenarios [inicio_dia, fin_dia)."""

    lote_id: int
    inicio_dia: int
    fin_dia: int


@dataclass(frozen=True)
class CentinelaFin:
    """Mensaje centinela que indica a un trabajador finalizar normalmente."""


@dataclass(frozen=True)
class MensajeInicioTrabajador:
    """Notifica al proceso principal el arranque y PID de un trabajador."""

    trabajador_idx: int
    pid: int


@dataclass(frozen=True)
class MensajeResultadoLote:
    """Resultados acumulados de un lote procesado por un trabajador."""

    lote_id: int
    trabajador_idx: int
    pid: int
    inicio_dia: int
    fin_dia: int
    acumulador: AcumuladorGlobal
    parcial_por_cancelacion: bool = False


@dataclass(frozen=True)
class MensajeErrorTrabajador:
    """Informa una excepción ocurrida dentro de un proceso trabajador."""

    trabajador_idx: int
    pid: int
    lote_id: int | None
    tipo_error: str
    mensaje: str
    traceback_texto: str


@dataclass(frozen=True)
class MensajeSalidaTrabajador:
    """Confirmación explícita de salida ordenada de un proceso trabajador."""

    trabajador_idx: int
    pid: int
    lotes_procesados: int
    dias_procesados: int
    cancelado: bool


# ---------------------------------------------------------------------------
# Instantáneas de progreso y resultado final
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ProgresoEjecucion:
    """Estado observable de una ejecución en curso o terminada."""

    estado: EstadoEjecucion
    modo: ModoEjecucion
    dias_solicitados: int
    dias_completados: int
    lotes_totales: int
    lotes_completados: int
    trabajadores_configurados: int | None
    pids_trabajadores: tuple[int, ...]
    tiempo_transcurrido_s: float
    mensaje_estado: str

    @property
    def porcentaje(self) -> float:
        """Porcentaje de avance basado en jornadas completadas."""
        if self.dias_solicitados <= 0:
            return 0.0
        return min(100.0, 100.0 * self.dias_completados / self.dias_solicitados)


@dataclass(frozen=True)
class ResultadoEjecucion:
    """Resultado consolidado de una ejecución secuencial o multiproceso."""

    modo: ModoEjecucion
    estado: EstadoEjecucion
    config: ConfiguracionCaso
    trabajadores_usados: int | None
    acumulador: AcumuladorGlobal
    resumen: ResumenEjecucion
    duracion_segundos: float
    pids_trabajadores: tuple[int, ...]
    lotes_totales: int
    lotes_completados: int
    error_mensaje: str | None = None
    detalle_error: str | None = None


# ---------------------------------------------------------------------------
# Punto de entrada importable para procesos trabajadores (contexto spawn)
# ---------------------------------------------------------------------------


def ejecutar_trabajador(
    trabajador_idx: int,
    config: ConfiguracionCaso,
    cola_tareas: Any,
    cola_resultados: Any,
    evento_cancelacion: Any,
) -> None:
    """Ejecuta lotes de jornadas en un proceso trabajador independiente.

    Esta función permanece al nivel del módulo para ser importable bajo el
    contexto ``spawn``. Genera los escenarios localmente a partir de la
    configuración recibida y consulta ``evento_cancelacion`` entre jornadas.
    """
    pid = os.getpid()
    lote_actual: int | None = None
    lotes_procesados = 0
    dias_procesados = 0
    error_ocurrido = False

    try:
        cola_resultados.put(
            MensajeInicioTrabajador(trabajador_idx=trabajador_idx, pid=pid)
        )
        simulador = SimuladorDistribucion(config)

        while True:
            if evento_cancelacion.is_set():
                break

            try:
                tarea = cola_tareas.get(timeout=0.05)
            except queue.Empty:
                continue

            if isinstance(tarea, CentinelaFin):
                break

            if not isinstance(tarea, TareaLote):
                raise TypeError(
                    f"Mensaje de tarea no reconocido: {type(tarea).__name__}"
                )

            lote_actual = tarea.lote_id
            acumulador = simulador.simular_lote(
                range(tarea.inicio_dia, tarea.fin_dia),
                debe_cancelar=evento_cancelacion.is_set,
            )
            dias_esperados = tarea.fin_dia - tarea.inicio_dia
            parcial = acumulador.dias_completados < dias_esperados

            if acumulador.dias_completados > 0:
                cola_resultados.put(
                    MensajeResultadoLote(
                        lote_id=tarea.lote_id,
                        trabajador_idx=trabajador_idx,
                        pid=pid,
                        inicio_dia=tarea.inicio_dia,
                        fin_dia=tarea.fin_dia,
                        acumulador=acumulador,
                        parcial_por_cancelacion=parcial,
                    )
                )
                lotes_procesados += 1
                dias_procesados += acumulador.dias_completados

            lote_actual = None

            if parcial or evento_cancelacion.is_set():
                break

        cola_resultados.put(
            MensajeSalidaTrabajador(
                trabajador_idx=trabajador_idx,
                pid=pid,
                lotes_procesados=lotes_procesados,
                dias_procesados=dias_procesados,
                cancelado=evento_cancelacion.is_set(),
            )
        )
    except Exception as exc:
        error_ocurrido = True
        try:
            cola_resultados.put(
                MensajeErrorTrabajador(
                    trabajador_idx=trabajador_idx,
                    pid=pid,
                    lote_id=lote_actual,
                    tipo_error=type(exc).__name__,
                    mensaje=str(exc),
                    traceback_texto=traceback.format_exc(),
                )
            )
        except Exception:
            pass
    finally:
        try:
            cola_resultados.close()
            cola_resultados.join_thread()
        except Exception:
            pass
        try:
            cola_tareas.close()
            cola_tareas.cancel_join_thread()
        except Exception:
            pass

    if error_ocurrido:
        sys.exit(1)


# ---------------------------------------------------------------------------
# Coordinadores de ejecución (secuencial por bloques y multiproceso)
# ---------------------------------------------------------------------------


class CoordinadorEjecucion(ABC):
    """Interfaz común para coordinadores compatibles con bucle de eventos GUI."""

    def __init__(self, config: ConfiguracionCaso) -> None:
        validar_configuracion(config)
        self._config = config
        self._estado = EstadoEjecucion.LISTO
        self._acumulador = AcumuladorGlobal.vacio(config.rutas)
        self._t_inicio: float | None = None
        self._t_fin: float | None = None
        self._resultado: ResultadoEjecucion | None = None
        self._lotes: list[tuple[int, int]] = []

    @property
    @abstractmethod
    def modo(self) -> ModoEjecucion:
        """Modo de ejecución gestionado por el coordinador."""

    @property
    def config(self) -> ConfiguracionCaso:
        """Configuración inmutable utilizada en esta ejecución."""
        return self._config

    @property
    def estado(self) -> EstadoEjecucion:
        """Estado actual de la ejecución."""
        return self._estado

    @property
    def resultado(self) -> ResultadoEjecucion | None:
        """Resultado consolidado una vez finalizada la ejecución."""
        return self._resultado

    @property
    def esta_activo(self) -> bool:
        """Indica si la ejecución sigue en progreso o en proceso de cancelación."""
        return self._estado in (EstadoEjecucion.EJECUTANDO, EstadoEjecucion.CANCELANDO)

    def _tiempo_actual(self) -> float:
        if self._t_inicio is None:
            return 0.0
        referencia = self._t_fin if self._t_fin is not None else time.perf_counter()
        return max(0.0, referencia - self._t_inicio)

    @abstractmethod
    def iniciar(self) -> None:
        """Prepara recursos y comienza la ejecución sin bloquear."""

    @abstractmethod
    def paso(self, presupuesto_segundos: float = 0.03) -> bool:
        """Avanza incrementalmente la ejecución.

        Devuelve ``True`` mientras la ejecución continúa activa y ``False``
        cuando ha finalizado (completada, cancelada o con error).
        """

    @abstractmethod
    def solicitar_cancelacion(self) -> None:
        """Solicita cancelación cooperativa sin perder jornadas ya completas."""

    @abstractmethod
    def obtener_progreso(self) -> ProgresoEjecucion:
        """Devuelve una instantánea actual del progreso para la interfaz."""

    @abstractmethod
    def cerrar_ordenadamente(
        self, timeout_segundos: float = 5.0
    ) -> ResultadoEjecucion | None:
        """Detiene y libera todos los recursos asociados de forma segura."""


class CoordinadorSecuencial(CoordinadorEjecucion):
    """Ejecuta la simulación secuencial en bloques cortos sin congelar la GUI."""

    def __init__(self, config: ConfiguracionCaso) -> None:
        super().__init__(config)
        self._simulador: SimuladorDistribucion | None = None
        self._siguiente_lote_idx = 0
        self._lotes_completados = 0
        self._cancelado = False
        self._error_mensaje: str | None = None
        self._detalle_error: str | None = None

    @property
    def modo(self) -> ModoEjecucion:
        return ModoEjecucion.SECUENCIAL

    def iniciar(self) -> None:
        if self._estado != EstadoEjecucion.LISTO:
            raise RuntimeError("El coordinador secuencial ya fue iniciado.")

        # Medición de tiempo incluye preparación, cálculo y consolidación.
        self._t_inicio = time.perf_counter()
        self._lotes = generar_lotes(self._config.dias, self._config.tamano_lote)
        self._simulador = SimuladorDistribucion(self._config)
        self._acumulador = AcumuladorGlobal.vacio(self._config.rutas)
        self._siguiente_lote_idx = 0
        self._lotes_completados = 0
        self._cancelado = False
        self._estado = EstadoEjecucion.EJECUTANDO

    def paso(self, presupuesto_segundos: float = 0.03) -> bool:
        if not self.esta_activo:
            return False

        assert self._simulador is not None

        if self._cancelado:
            self._finalizar()
            return False

        t_bloque = time.perf_counter()
        try:
            while self._siguiente_lote_idx < len(self._lotes):
                inicio_dia, fin_dia = self._lotes[self._siguiente_lote_idx]
                parcial = self._simulador.simular_lote(
                    range(inicio_dia, fin_dia),
                    debe_cancelar=self._es_cancelado,
                )
                if parcial.dias_completados > 0:
                    self._acumulador = self._acumulador.combinar(parcial)
                    self._lotes_completados += 1
                self._siguiente_lote_idx += 1

                if self._cancelado:
                    break
                if (time.perf_counter() - t_bloque) >= presupuesto_segundos:
                    break
        except Exception as exc:
            self._error_mensaje = f"Error en simulación secuencial: {exc}"
            self._detalle_error = traceback.format_exc()
            self._finalizar()
            return False

        if self._cancelado or self._siguiente_lote_idx >= len(self._lotes):
            self._finalizar()
            return False

        return True

    def _es_cancelado(self) -> bool:
        return self._cancelado

    def solicitar_cancelacion(self) -> None:
        if self.esta_activo:
            self._cancelado = True
            self._estado = EstadoEjecucion.CANCELANDO

    def _finalizar(self) -> None:
        if self._resultado is not None:
            return

        if self._error_mensaje is not None:
            self._estado = EstadoEjecucion.ERROR
        elif self._cancelado:
            self._estado = EstadoEjecucion.CANCELADA
        elif self._acumulador.dias_completados != self._config.dias:
            self._error_mensaje = (
                f"Conteo inconsistente: se esperaban {self._config.dias} jornadas "
                f"y se consolidaron {self._acumulador.dias_completados}."
            )
            self._estado = EstadoEjecucion.ERROR
        else:
            self._estado = EstadoEjecucion.COMPLETADA

        self._t_fin = time.perf_counter()
        es_incompleta = self._estado != EstadoEjecucion.COMPLETADA
        resumen = calcular_resumen(
            self._acumulador,
            self._config,
            cancelada=es_incompleta,
        )
        self._resultado = ResultadoEjecucion(
            modo=self.modo,
            estado=self._estado,
            config=self._config,
            trabajadores_usados=None,
            acumulador=self._acumulador,
            resumen=resumen,
            duracion_segundos=self._tiempo_actual(),
            pids_trabajadores=(),
            lotes_totales=len(self._lotes),
            lotes_completados=self._lotes_completados,
            error_mensaje=self._error_mensaje,
            detalle_error=self._detalle_error,
        )

    def obtener_progreso(self) -> ProgresoEjecucion:
        mensajes = {
            EstadoEjecucion.LISTO: "Listo para ejecutar.",
            EstadoEjecucion.EJECUTANDO: "Ejecutando simulación secuencial...",
            EstadoEjecucion.CANCELANDO: "Cancelando ejecución secuencial...",
            EstadoEjecucion.COMPLETADA: "Ejecución secuencial completada.",
            EstadoEjecucion.CANCELADA: "Ejecución secuencial cancelada.",
            EstadoEjecucion.ERROR: self._error_mensaje or "Error en ejecución secuencial.",
        }
        return ProgresoEjecucion(
            estado=self._estado,
            modo=self.modo,
            dias_solicitados=self._config.dias,
            dias_completados=self._acumulador.dias_completados,
            lotes_totales=len(self._lotes),
            lotes_completados=self._lotes_completados,
            trabajadores_configurados=None,
            pids_trabajadores=(),
            tiempo_transcurrido_s=self._tiempo_actual(),
            mensaje_estado=mensajes[self._estado],
        )

    def cerrar_ordenadamente(
        self, timeout_segundos: float = 5.0
    ) -> ResultadoEjecucion | None:
        del timeout_segundos
        if self.esta_activo:
            self.solicitar_cancelacion()
            self._finalizar()
        return self._resultado


class CoordinadorMultiproceso(CoordinadorEjecucion):
    """Coordina procesos trabajadores explícitos usando spawn, Queue y Event."""

    def __init__(
        self,
        config: ConfiguracionCaso,
        *,
        _funcion_trabajador: Callable[..., None] = ejecutar_trabajador,
    ) -> None:
        super().__init__(config)
        self._funcion_trabajador = _funcion_trabajador
        self._ctx = multiprocessing.get_context("spawn")
        self._cola_tareas: Any = None
        self._cola_resultados: Any = None
        self._evento_cancelacion: Any = None
        self._procesos: list[Any] = []
        self._pids_por_trabajador: dict[int, int] = {}
        self._trabajadores_confirmados: set[int] = set()
        self._trabajadores_con_error: set[int] = set()
        self._lotes_recibidos: set[int] = set()
        self._siguiente_lote_idx = 0
        self._en_vuelo = 0
        # Ventana acotada suficientemente amplia para que ningún trabajador
        # quede inactivo entre sondeos de la GUI, sin saturar el buffer de cola.
        self._max_en_vuelo = max(config.trabajadores * 32, 64)
        self._centinelas_enviados = False
        self._cancelado = False
        self._error_mensaje: str | None = None
        self._detalle_error: str | None = None

    @property
    def modo(self) -> ModoEjecucion:
        return ModoEjecucion.MULTIPROCESO

    @property
    def procesos_activos(self) -> int:
        """Cantidad actual de procesos trabajadores aún vivos."""
        return sum(1 for proc in self._procesos if proc.is_alive())

    def iniciar(self) -> None:
        if self._estado != EstadoEjecucion.LISTO:
            raise RuntimeError("El coordinador multiproceso ya fue iniciado.")

        # Iniciar cronómetro antes de preparar lotes, colas y crear trabajadores.
        self._t_inicio = time.perf_counter()
        self._lotes = generar_lotes(self._config.dias, self._config.tamano_lote)
        self._acumulador = AcumuladorGlobal.vacio(self._config.rutas)
        self._cola_tareas = self._ctx.Queue()
        self._cola_resultados = self._ctx.Queue()
        self._evento_cancelacion = self._ctx.Event()
        self._procesos = []
        self._pids_por_trabajador = {}
        self._trabajadores_confirmados = set()
        self._trabajadores_con_error = set()
        self._lotes_recibidos = set()
        self._siguiente_lote_idx = 0
        self._en_vuelo = 0
        self._centinelas_enviados = False
        self._cancelado = False
        self._estado = EstadoEjecucion.EJECUTANDO

        try:
            for idx in range(self._config.trabajadores):
                proceso = self._ctx.Process(
                    target=self._funcion_trabajador,
                    args=(
                        idx,
                        self._config,
                        self._cola_tareas,
                        self._cola_resultados,
                        self._evento_cancelacion,
                    ),
                    name=f"SimWorker-{idx + 1}",
                )
                proceso.start()
                self._procesos.append(proceso)
                if proceso.pid is not None:
                    self._pids_por_trabajador[idx] = proceso.pid

            self._despachar_pendientes()
        except Exception as exc:
            self._registrar_error(
                f"No se pudieron iniciar los procesos trabajadores: {exc}",
                traceback.format_exc(),
            )
            self._detener_despacho_y_avisar_trabajadores()
            self._finalizar()

    def paso(self, presupuesto_segundos: float = 0.03) -> bool:
        del presupuesto_segundos
        if not self.esta_activo:
            return False

        self._drenar_resultados(max_mensajes=128)
        self._verificar_salidas_inesperadas()

        if not self._cancelado and self._error_mensaje is None:
            self._despachar_pendientes()

        todos_terminados = all(
            (idx in self._trabajadores_confirmados) or (not proc.is_alive())
            for idx, proc in enumerate(self._procesos)
        )
        if todos_terminados:
            self._finalizar()
            return False

        return True

    def _despachar_pendientes(self) -> None:
        """Envía lotes en una ventana acotada para no bloquear ni saturar la GUI."""
        if self._cola_tareas is None:
            return

        while (
            not self._cancelado
            and self._error_mensaje is None
            and self._siguiente_lote_idx < len(self._lotes)
            and self._en_vuelo < self._max_en_vuelo
        ):
            lote_id = self._siguiente_lote_idx
            inicio_dia, fin_dia = self._lotes[lote_id]
            self._cola_tareas.put(
                TareaLote(lote_id=lote_id, inicio_dia=inicio_dia, fin_dia=fin_dia)
            )
            self._siguiente_lote_idx += 1
            self._en_vuelo += 1

        if (
            not self._centinelas_enviados
            and not self._cancelado
            and self._error_mensaje is None
            and self._siguiente_lote_idx >= len(self._lotes)
        ):
            self._enviar_centinelas(len(self._procesos))

    def _enviar_centinelas(self, cantidad: int) -> None:
        if self._cola_tareas is None or self._centinelas_enviados:
            return
        for _ in range(cantidad):
            self._cola_tareas.put(CentinelaFin())
        self._centinelas_enviados = True

    def _drenar_cola_tareas_pendientes(self) -> None:
        """Retira tareas aún no consumidas para evitar trabajo innecesario al cancelar."""
        if self._cola_tareas is None:
            return
        while True:
            try:
                self._cola_tareas.get_nowait()
            except (queue.Empty, ValueError, OSError):
                break

    def _detener_despacho_y_avisar_trabajadores(self) -> None:
        """Activa el evento cooperativo, vacía tareas pendientes y envía centinelas."""
        if self._evento_cancelacion is not None:
            self._evento_cancelacion.set()
        self._drenar_cola_tareas_pendientes()
        # Asegura que ningún trabajador quede bloqueado esperando tareas.
        if self._cola_tareas is not None:
            vivos = max(1, self.procesos_activos)
            for _ in range(vivos):
                try:
                    self._cola_tareas.put_nowait(CentinelaFin())
                except (queue.Full, ValueError, OSError):
                    break
            self._centinelas_enviados = True

    def _drenar_resultados(self, max_mensajes: int | None = 128) -> int:
        if self._cola_resultados is None:
            return 0
        procesados = 0
        while max_mensajes is None or procesados < max_mensajes:
            try:
                mensaje = self._cola_resultados.get_nowait()
            except (queue.Empty, ValueError, OSError):
                break
            self._procesar_mensaje(mensaje)
            procesados += 1
        return procesados

    def _procesar_mensaje(self, mensaje: Any) -> None:
        if isinstance(mensaje, MensajeInicioTrabajador):
            self._pids_por_trabajador[mensaje.trabajador_idx] = mensaje.pid
            return

        if isinstance(mensaje, MensajeResultadoLote):
            self._pids_por_trabajador[mensaje.trabajador_idx] = mensaje.pid
            self._en_vuelo = max(0, self._en_vuelo - 1)

            if not (0 <= mensaje.lote_id < len(self._lotes)):
                self._registrar_error(
                    f"Se recibió un identificador de lote fuera de rango: {mensaje.lote_id}."
                )
                self._detener_despacho_y_avisar_trabajadores()
                return

            if mensaje.lote_id in self._lotes_recibidos:
                self._registrar_error(
                    f"Se detectó un lote duplicado (lote_id={mensaje.lote_id})."
                )
                self._detener_despacho_y_avisar_trabajadores()
                return

            esperado_inicio, esperado_fin = self._lotes[mensaje.lote_id]
            dias_esperados = esperado_fin - esperado_inicio
            dias_recibidos = mensaje.acumulador.dias_completados

            if dias_recibidos < 0 or dias_recibidos > dias_esperados:
                self._registrar_error(
                    f"Cantidad inválida de días ({dias_recibidos}) en lote {mensaje.lote_id}."
                )
                self._detener_despacho_y_avisar_trabajadores()
                return

            if not mensaje.parcial_por_cancelacion and dias_recibidos != dias_esperados:
                self._registrar_error(
                    f"Lote incompleto {mensaje.lote_id}: se esperaban {dias_esperados} "
                    f"jornadas y llegaron {dias_recibidos}."
                )
                self._detener_despacho_y_avisar_trabajadores()
                return

            self._lotes_recibidos.add(mensaje.lote_id)
            self._acumulador = self._acumulador.combinar(mensaje.acumulador)
            return

        if isinstance(mensaje, MensajeErrorTrabajador):
            self._pids_por_trabajador[mensaje.trabajador_idx] = mensaje.pid
            self._trabajadores_con_error.add(mensaje.trabajador_idx)
            lote_info = (
                f" en lote {mensaje.lote_id}" if mensaje.lote_id is not None else ""
            )
            self._registrar_error(
                f"Error en trabajador #{mensaje.trabajador_idx + 1} "
                f"(PID {mensaje.pid}){lote_info}: {mensaje.tipo_error}: {mensaje.mensaje}",
                mensaje.traceback_texto,
            )
            self._detener_despacho_y_avisar_trabajadores()
            return

        if isinstance(mensaje, MensajeSalidaTrabajador):
            self._pids_por_trabajador[mensaje.trabajador_idx] = mensaje.pid
            self._trabajadores_confirmados.add(mensaje.trabajador_idx)
            return

        self._registrar_error(
            f"Mensaje desconocido recibido desde trabajador: {type(mensaje).__name__}."
        )
        self._detener_despacho_y_avisar_trabajadores()

    def _verificar_salidas_inesperadas(self) -> None:
        for idx, proc in enumerate(self._procesos):
            if proc.is_alive():
                continue
            codigo = proc.exitcode
            if codigo is not None and codigo != 0 and idx not in self._trabajadores_con_error:
                self._trabajadores_con_error.add(idx)
                self._registrar_error(
                    f"El trabajador #{idx + 1} (PID {proc.pid}) terminó de forma "
                    f"inesperada con código de salida {codigo}."
                )
                self._detener_despacho_y_avisar_trabajadores()

    def _registrar_error(self, mensaje: str, detalle: str | None = None) -> None:
        if self._error_mensaje is None:
            self._error_mensaje = mensaje
            self._detalle_error = detalle
        elif self._detalle_error is None and detalle is not None:
            self._error_mensaje = mensaje
            self._detalle_error = detalle

    def solicitar_cancelacion(self) -> None:
        if not self.esta_activo or self._cancelado:
            return
        self._cancelado = True
        self._estado = EstadoEjecucion.CANCELANDO
        self._detener_despacho_y_avisar_trabajadores()

    def _finalizar(self, timeout_join_s: float = 5.0) -> None:
        if self._resultado is not None:
            return

        # Drenar resultados mientras los trabajadores terminan su cierre
        # (evita cualquier join bloqueante con la cola llena).
        limite = time.perf_counter() + timeout_join_s
        while any(proc.is_alive() for proc in self._procesos) and time.perf_counter() < limite:
            self._drenar_resultados(max_mensajes=None)
            for proc in self._procesos:
                if proc.is_alive():
                    proc.join(timeout=0.02)

        # Drenaje final de mensajes que hayan quedado en el buffer.
        self._drenar_resultados(max_mensajes=None)

        # Cierre de emergencia solo si un trabajador quedó colgado fuera de protocolo.
        for idx, proc in enumerate(self._procesos):
            if proc.is_alive():
                self._registrar_error(
                    f"El trabajador #{idx + 1} (PID {proc.pid}) no respondió al cierre "
                    f"cooperativo en {timeout_join_s:.1f} s."
                )
                proc.terminate()
            proc.join(timeout=1.0)

        self._verificar_salidas_inesperadas()

        # Verificar integridad de lotes y jornadas cuando no hubo cancelación ni error.
        if not self._cancelado and self._error_mensaje is None:
            if len(self._lotes_recibidos) != len(self._lotes):
                self._registrar_error(
                    f"Faltaron lotes por recibir: consolidados {len(self._lotes_recibidos)} "
                    f"de {len(self._lotes)}."
                )
            elif self._acumulador.dias_completados != self._config.dias:
                self._registrar_error(
                    f"Faltaron jornadas por consolidar: completadas "
                    f"{self._acumulador.dias_completados} de {self._config.dias}."
                )

        # Liberar colas ordenadamente sin dejar hilos alimentadores colgados.
        self._drenar_cola_tareas_pendientes()
        self._drenar_resultados(max_mensajes=None)
        for cola in (self._cola_tareas, self._cola_resultados):
            if cola is not None:
                try:
                    cola.close()
                    cola.join_thread()
                except Exception:
                    try:
                        cola.cancel_join_thread()
                    except Exception:
                        pass

        # Detener cronómetro después de consolidar y cerrar procesos y colas.
        self._t_fin = time.perf_counter()

        if self._error_mensaje is not None:
            self._estado = EstadoEjecucion.ERROR
        elif self._cancelado:
            self._estado = EstadoEjecucion.CANCELADA
        else:
            self._estado = EstadoEjecucion.COMPLETADA

        es_incompleta = self._estado != EstadoEjecucion.COMPLETADA
        resumen = calcular_resumen(
            self._acumulador,
            self._config,
            cancelada=es_incompleta,
        )
        pids_ordenados = tuple(
            self._pids_por_trabajador[idx]
            for idx in sorted(self._pids_por_trabajador)
        )
        self._resultado = ResultadoEjecucion(
            modo=self.modo,
            estado=self._estado,
            config=self._config,
            trabajadores_usados=self._config.trabajadores,
            acumulador=self._acumulador,
            resumen=resumen,
            duracion_segundos=self._tiempo_actual(),
            pids_trabajadores=pids_ordenados,
            lotes_totales=len(self._lotes),
            lotes_completados=len(self._lotes_recibidos),
            error_mensaje=self._error_mensaje,
            detalle_error=self._detalle_error,
        )

    def obtener_progreso(self) -> ProgresoEjecucion:
        pids_ordenados = tuple(
            self._pids_por_trabajador[idx]
            for idx in sorted(self._pids_por_trabajador)
        )
        mensajes = {
            EstadoEjecucion.LISTO: "Listo para ejecutar.",
            EstadoEjecucion.EJECUTANDO: (
                f"Ejecutando en paralelo con {self._config.trabajadores} trabajador(es)..."
            ),
            EstadoEjecucion.CANCELANDO: (
                "Cancelando cooperativamente y esperando cierre de trabajadores..."
            ),
            EstadoEjecucion.COMPLETADA: "Ejecución multiproceso completada.",
            EstadoEjecucion.CANCELADA: "Ejecución multiproceso cancelada.",
            EstadoEjecucion.ERROR: self._error_mensaje or "Error en ejecución multiproceso.",
        }
        return ProgresoEjecucion(
            estado=self._estado,
            modo=self.modo,
            dias_solicitados=self._config.dias,
            dias_completados=self._acumulador.dias_completados,
            lotes_totales=len(self._lotes),
            lotes_completados=len(self._lotes_recibidos),
            trabajadores_configurados=self._config.trabajadores,
            pids_trabajadores=pids_ordenados,
            tiempo_transcurrido_s=self._tiempo_actual(),
            mensaje_estado=mensajes[self._estado],
        )

    def cerrar_ordenadamente(
        self, timeout_segundos: float = 5.0
    ) -> ResultadoEjecucion | None:
        if self._resultado is not None:
            return self._resultado
        if self._estado == EstadoEjecucion.LISTO:
            return None

        self.solicitar_cancelacion()
        limite = time.perf_counter() + timeout_segundos
        while self.esta_activo and time.perf_counter() < limite:
            if not self.paso():
                break
            time.sleep(0.01)

        if self._resultado is None:
            self._finalizar(timeout_join_s=1.0)
        return self._resultado


def ejecutar_secuencial_completo(config: ConfiguracionCaso) -> ResultadoEjecucion:
    """Ejecuta una simulación secuencial de inicio a fin (útil para pruebas/CLI)."""
    coordinador = CoordinadorSecuencial(config)
    coordinador.iniciar()
    while coordinador.paso(presupuesto_segundos=0.1):
        pass
    assert coordinador.resultado is not None
    return coordinador.resultado


def ejecutar_multiproceso_completo(
    config: ConfiguracionCaso,
    *,
    intervalo_espera_s: float = 0.005,
    _funcion_trabajador: Callable[..., None] = ejecutar_trabajador,
) -> ResultadoEjecucion:
    """Ejecuta una simulación multiproceso de inicio a fin usando spawn."""
    coordinador = CoordinadorMultiproceso(
        config,
        _funcion_trabajador=_funcion_trabajador,
    )
    coordinador.iniciar()
    while coordinador.paso():
        time.sleep(intervalo_espera_s)
    assert coordinador.resultado is not None
    return coordinador.resultado
