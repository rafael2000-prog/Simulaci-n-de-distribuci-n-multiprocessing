"""Cálculo de indicadores empresariales a partir de acumuladores globales."""

from __future__ import annotations

from dataclasses import dataclass

from src.models import AcumuladorGlobal, ConfiguracionCaso


@dataclass(frozen=True)
class IndicadorRuta:
    """Indicadores de cumplimiento para un vehículo específico."""

    vehiculo_id: str
    entregas_puntuales: int
    entregas_tardias: int
    porcentaje_puntuales: float | None
    retraso_promedio_minutos: float | None


@dataclass(frozen=True)
class ResumenEjecucion:
    """Indicadores empresariales consolidados de una ejecución."""

    dias_solicitados: int
    dias_completados: int
    entregas_por_jornada: int
    sin_datos: bool
    entregas_puntuales_pct: float | None
    jornadas_puntuales_pct: float | None
    retraso_promedio_minutos: float | None
    costo_promedio_diario_usd: float | None
    cumple_meta: bool | None
    por_ruta: tuple[IndicadorRuta, ...]


def calcular_resumen(
    acumulador: AcumuladorGlobal,
    config: ConfiguracionCaso,
    *,
    cancelada: bool = False,
) -> ResumenEjecucion:
    """Calcula los indicadores de la sección 5 sin dividir entre cero."""
    dias_completados = acumulador.dias_completados
    entregas_por_jornada = config.total_entregas_por_jornada

    if dias_completados == 0:
        rutas_vacias = tuple(
            IndicadorRuta(
                vehiculo_id=ruta.vehiculo_id,
                entregas_puntuales=0,
                entregas_tardias=0,
                porcentaje_puntuales=None,
                retraso_promedio_minutos=None,
            )
            for ruta in config.rutas
        )
        return ResumenEjecucion(
            dias_solicitados=config.dias,
            dias_completados=0,
            entregas_por_jornada=entregas_por_jornada,
            sin_datos=True,
            entregas_puntuales_pct=None,
            jornadas_puntuales_pct=None,
            retraso_promedio_minutos=None,
            costo_promedio_diario_usd=None,
            cumple_meta=None,
            por_ruta=rutas_vacias,
        )

    total_entregas = entregas_por_jornada * dias_completados
    entregas_puntuales_pct = 100.0 * acumulador.entregas_puntuales / total_entregas
    jornadas_puntuales_pct = (
        100.0 * acumulador.jornadas_completamente_puntuales / dias_completados
    )
    retraso_promedio = acumulador.retraso_total_minutos / total_entregas
    costo_promedio = acumulador.costo_total_usd / dias_completados

    cumple_meta: bool | None
    if cancelada:
        cumple_meta = None
    else:
        cumple_meta = (jornadas_puntuales_pct / 100.0) >= config.meta_jornadas_puntuales

    indicadores_ruta: list[IndicadorRuta] = []
    for ruta_cfg, acc_ruta in zip(config.rutas, acumulador.por_ruta):
        entregas_ruta = len(ruta_cfg.paradas) * dias_completados
        pct_ruta = 100.0 * acc_ruta.entregas_puntuales / entregas_ruta
        retraso_ruta = acc_ruta.retraso_total_minutos / entregas_ruta
        indicadores_ruta.append(
            IndicadorRuta(
                vehiculo_id=acc_ruta.vehiculo_id,
                entregas_puntuales=acc_ruta.entregas_puntuales,
                entregas_tardias=acc_ruta.entregas_tardias,
                porcentaje_puntuales=pct_ruta,
                retraso_promedio_minutos=retraso_ruta,
            )
        )

    return ResumenEjecucion(
        dias_solicitados=config.dias,
        dias_completados=dias_completados,
        entregas_por_jornada=entregas_por_jornada,
        sin_datos=False,
        entregas_puntuales_pct=entregas_puntuales_pct,
        jornadas_puntuales_pct=jornadas_puntuales_pct,
        retraso_promedio_minutos=retraso_promedio,
        costo_promedio_diario_usd=costo_promedio,
        cumple_meta=cumple_meta,
        por_ruta=tuple(indicadores_ruta),
    )


@dataclass(frozen=True)
class MetricasRendimiento:
    """Métricas de rendimiento y comparación secuencial vs. multiproceso."""

    rendimiento_secuencial_dias_s: float | None
    rendimiento_paralelo_dias_s: float | None
    aceleramiento: float | None
    eficiencia: float | None
    trabajadores: int


def calcular_rendimiento(dias_completados: int, duracion_segundos: float) -> float | None:
    """Calcula el rendimiento en jornadas por segundo sin dividir entre cero."""
    if dias_completados <= 0 or duracion_segundos <= 0.0:
        return None
    return dias_completados / duracion_segundos


def calcular_comparacion_rendimiento(
    *,
    dias: int,
    tiempo_secuencial: float,
    tiempo_paralelo: float,
    trabajadores: int,
) -> MetricasRendimiento:
    """Calcula rendimiento, aceleramiento S = Ts/Tp y eficiencia E = S/p."""
    rend_seq = calcular_rendimiento(dias, tiempo_secuencial)
    rend_par = calcular_rendimiento(dias, tiempo_paralelo)
    if tiempo_secuencial <= 0.0 or tiempo_paralelo <= 0.0 or trabajadores < 1:
        return MetricasRendimiento(
            rendimiento_secuencial_dias_s=rend_seq,
            rendimiento_paralelo_dias_s=rend_par,
            aceleramiento=None,
            eficiencia=None,
            trabajadores=trabajadores,
        )
    aceleramiento = tiempo_secuencial / tiempo_paralelo
    eficiencia = aceleramiento / trabajadores
    return MetricasRendimiento(
        rendimiento_secuencial_dias_s=rend_seq,
        rendimiento_paralelo_dias_s=rend_par,
        aceleramiento=aceleramiento,
        eficiencia=eficiencia,
        trabajadores=trabajadores,
    )


def configuraciones_son_equivalentes(
    cfg_a: ConfiguracionCaso, cfg_b: ConfiguracionCaso
) -> bool:
    """Verifica si dos ejecuciones evalúan el mismo experimento base."""
    return (
        cfg_a.dias == cfg_b.dias
        and cfg_a.semilla_base == cfg_b.semilla_base
        and cfg_a.probabilidad_incidente == cfg_b.probabilidad_incidente
        and cfg_a.demora_incidente_minutos == cfg_b.demora_incidente_minutos
        and cfg_a.hora_salida_minutos == cfg_b.hora_salida_minutos
        and cfg_a.hora_limite_minutos == cfg_b.hora_limite_minutos
        and cfg_a.descarga_min_minutos == cfg_b.descarga_min_minutos
        and cfg_a.descarga_max_minutos == cfg_b.descarga_max_minutos
        and cfg_a.costo_vehiculo_usd == cfg_b.costo_vehiculo_usd
        and cfg_a.penalizacion_entrega_tardia_usd == cfg_b.penalizacion_entrega_tardia_usd
        and cfg_a.rutas == cfg_b.rutas
    )


def acumuladores_son_equivalentes(
    acc_a: AcumuladorGlobal,
    acc_b: AcumuladorGlobal,
    *,
    tolerancia_costo: float = 1e-9,
) -> bool:
    """Comprueba igualdad exacta de enteros y equivalencia numérica en costos."""
    return (
        acc_a.dias_completados == acc_b.dias_completados
        and acc_a.entregas_puntuales == acc_b.entregas_puntuales
        and acc_a.entregas_tardias == acc_b.entregas_tardias
        and acc_a.jornadas_completamente_puntuales == acc_b.jornadas_completamente_puntuales
        and acc_a.retraso_total_minutos == acc_b.retraso_total_minutos
        and abs(acc_a.costo_total_usd - acc_b.costo_total_usd) <= tolerancia_costo
        and acc_a.por_ruta == acc_b.por_ruta
    )
