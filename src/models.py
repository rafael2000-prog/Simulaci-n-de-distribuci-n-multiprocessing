"""Modelos de dominio y resultados para la simulación de distribución."""

from __future__ import annotations

from dataclasses import dataclass, replace


@dataclass(frozen=True)
class Parada:
    """Representa una entrega planificada dentro de la ruta de un vehículo."""

    cliente_id: str
    origen_id: str
    viaje_min_minutos: int
    viaje_max_minutos: int


@dataclass(frozen=True)
class RutaVehiculo:
    """Secuencia ordenada de paradas asignadas a un vehículo."""

    vehiculo_id: str
    paradas: tuple[Parada, ...]


@dataclass(frozen=True)
class ConfiguracionCaso:
    """Configuración completa e inmutable del caso de distribución."""

    descripcion: str
    hora_salida_minutos: int
    hora_limite_minutos: int
    descarga_min_minutos: int
    descarga_max_minutos: int
    probabilidad_incidente: float
    demora_incidente_minutos: int
    costo_vehiculo_usd: float
    penalizacion_entrega_tardia_usd: float
    meta_jornadas_puntuales: float
    dias: int
    semilla_base: int
    trabajadores: int
    tamano_lote: int
    rutas: tuple[RutaVehiculo, ...]

    @property
    def total_entregas_por_jornada(self) -> int:
        """Cantidad total de entregas realizadas en una jornada completa."""
        return sum(len(ruta.paradas) for ruta in self.rutas)

    def con_parametros(
        self,
        *,
        dias: int | None = None,
        semilla_base: int | None = None,
        trabajadores: int | None = None,
        tamano_lote: int | None = None,
        probabilidad_incidente: float | None = None,
        demora_incidente_minutos: int | None = None,
    ) -> ConfiguracionCaso:
        """Devuelve una copia con los parámetros de ejecución actualizados."""
        return replace(
            self,
            dias=self.dias if dias is None else dias,
            semilla_base=self.semilla_base if semilla_base is None else semilla_base,
            trabajadores=self.trabajadores if trabajadores is None else trabajadores,
            tamano_lote=self.tamano_lote if tamano_lote is None else tamano_lote,
            probabilidad_incidente=(
                self.probabilidad_incidente
                if probabilidad_incidente is None
                else probabilidad_incidente
            ),
            demora_incidente_minutos=(
                self.demora_incidente_minutos
                if demora_incidente_minutos is None
                else demora_incidente_minutos
            ),
        )


@dataclass(frozen=True)
class AcumuladorRuta:
    """Acumuladores enteros de desempeño para una ruta específica."""

    vehiculo_id: str
    entregas_puntuales: int = 0
    entregas_tardias: int = 0
    retraso_total_minutos: int = 0

    def sumar(self, otro: AcumuladorRuta) -> AcumuladorRuta:
        """Combina este acumulador con otro de la misma ruta."""
        if self.vehiculo_id != otro.vehiculo_id:
            raise ValueError(
                f"No se pueden combinar rutas distintas: {self.vehiculo_id} y {otro.vehiculo_id}"
            )
        return AcumuladorRuta(
            vehiculo_id=self.vehiculo_id,
            entregas_puntuales=self.entregas_puntuales + otro.entregas_puntuales,
            entregas_tardias=self.entregas_tardias + otro.entregas_tardias,
            retraso_total_minutos=self.retraso_total_minutos + otro.retraso_total_minutos,
        )


@dataclass(frozen=True)
class ResultadoJornada:
    """Resultado consolidado de un día simulado completo."""

    id_dia: int
    entregas_puntuales: int
    entregas_tardias: int
    retraso_total_minutos: int
    costo_total_usd: float
    jornada_puntual: bool
    por_ruta: tuple[AcumuladorRuta, ...]


@dataclass(frozen=True)
class AcumuladorGlobal:
    """Acumulador consolidado de múltiples jornadas simuladas."""

    dias_completados: int
    entregas_puntuales: int
    entregas_tardias: int
    jornadas_completamente_puntuales: int
    retraso_total_minutos: int
    costo_total_usd: float
    por_ruta: tuple[AcumuladorRuta, ...]

    @classmethod
    def vacio(cls, rutas: tuple[RutaVehiculo, ...]) -> AcumuladorGlobal:
        """Crea un acumulador en cero alineado con las rutas configuradas."""
        return cls(
            dias_completados=0,
            entregas_puntuales=0,
            entregas_tardias=0,
            jornadas_completamente_puntuales=0,
            retraso_total_minutos=0,
            costo_total_usd=0.0,
            por_ruta=tuple(AcumuladorRuta(vehiculo_id=r.vehiculo_id) for r in rutas),
        )

    def agregar_jornada(self, jornada: ResultadoJornada) -> AcumuladorGlobal:
        """Incorpora los resultados de una jornada individual."""
        rutas_actualizadas = tuple(
            actual.sumar(nuevo) for actual, nuevo in zip(self.por_ruta, jornada.por_ruta)
        )
        return AcumuladorGlobal(
            dias_completados=self.dias_completados + 1,
            entregas_puntuales=self.entregas_puntuales + jornada.entregas_puntuales,
            entregas_tardias=self.entregas_tardias + jornada.entregas_tardias,
            jornadas_completamente_puntuales=(
                self.jornadas_completamente_puntuales + (1 if jornada.jornada_puntual else 0)
            ),
            retraso_total_minutos=self.retraso_total_minutos + jornada.retraso_total_minutos,
            costo_total_usd=self.costo_total_usd + jornada.costo_total_usd,
            por_ruta=rutas_actualizadas,
        )

    def combinar(self, otro: AcumuladorGlobal) -> AcumuladorGlobal:
        """Fusiona dos acumuladores globales (útil para consolidar lotes)."""
        rutas_actualizadas = tuple(
            actual.sumar(nuevo) for actual, nuevo in zip(self.por_ruta, otro.por_ruta)
        )
        return AcumuladorGlobal(
            dias_completados=self.dias_completados + otro.dias_completados,
            entregas_puntuales=self.entregas_puntuales + otro.entregas_puntuales,
            entregas_tardias=self.entregas_tardias + otro.entregas_tardias,
            jornadas_completamente_puntuales=(
                self.jornadas_completamente_puntuales + otro.jornadas_completamente_puntuales
            ),
            retraso_total_minutos=self.retraso_total_minutos + otro.retraso_total_minutos,
            costo_total_usd=self.costo_total_usd + otro.costo_total_usd,
            por_ruta=rutas_actualizadas,
        )
