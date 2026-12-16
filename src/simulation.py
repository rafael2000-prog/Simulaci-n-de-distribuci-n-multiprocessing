"""Núcleo de simulación Monte Carlo y ejecución secuencial."""

from __future__ import annotations

import random
from collections.abc import Iterable

from src.models import (
    AcumuladorGlobal,
    AcumuladorRuta,
    ConfiguracionCaso,
    ResultadoJornada,
)


def generar_lotes(dias: int, tamano_lote: int) -> list[tuple[int, int]]:
    """Divide [0, dias) en rangos contiguos [inicio, fin) según el tamaño de lote."""
    if dias < 1:
        raise ValueError("La cantidad de días debe ser >= 1.")
    if tamano_lote < 1:
        raise ValueError("El tamaño de lote debe ser >= 1.")
    return [
        (inicio, min(inicio + tamano_lote, dias))
        for inicio in range(0, dias, tamano_lote)
    ]


class SimuladorDistribucion:
    """Encapsula la lógica determinista por escenario de la distribución urbana."""

    def __init__(self, config: ConfiguracionCaso) -> None:
        self.config = config

    def simular_jornada(self, id_dia: int) -> ResultadoJornada:
        """Simula un día completo independiente identificado por id_dia."""
        rng = random.Random(self.config.semilla_base + id_dia)
        hora_salida = self.config.hora_salida_minutos
        hora_limite = self.config.hora_limite_minutos
        descarga_min = self.config.descarga_min_minutos
        descarga_max = self.config.descarga_max_minutos
        prob_incidente = self.config.probabilidad_incidente
        demora_incidente = self.config.demora_incidente_minutos

        acumuladores_ruta: list[AcumuladorRuta] = []
        total_puntuales = 0
        total_tardias = 0
        total_retraso = 0

        for ruta in self.config.rutas:
            reloj = hora_salida
            puntuales_ruta = 0
            tardias_ruta = 0
            retraso_ruta = 0

            for parada in ruta.paradas:
                # Mantener el orden exacto de los tres sorteos por parada.
                viaje = rng.randint(parada.viaje_min_minutos, parada.viaje_max_minutos)
                hay_incidente = rng.random() < prob_incidente
                descarga = rng.randint(descarga_min, descarga_max)

                demora = demora_incidente if hay_incidente else 0
                reloj += viaje + demora + descarga

                if reloj <= hora_limite:
                    puntuales_ruta += 1
                else:
                    tardias_ruta += 1
                    retraso_ruta += reloj - hora_limite

            total_puntuales += puntuales_ruta
            total_tardias += tardias_ruta
            total_retraso += retraso_ruta
            acumuladores_ruta.append(
                AcumuladorRuta(
                    vehiculo_id=ruta.vehiculo_id,
                    entregas_puntuales=puntuales_ruta,
                    entregas_tardias=tardias_ruta,
                    retraso_total_minutos=retraso_ruta,
                )
            )

        costo_fijo = len(self.config.rutas) * self.config.costo_vehiculo_usd
        costo_penalizacion = total_tardias * self.config.penalizacion_entrega_tardia_usd
        costo_total = costo_fijo + costo_penalizacion

        return ResultadoJornada(
            id_dia=id_dia,
            entregas_puntuales=total_puntuales,
            entregas_tardias=total_tardias,
            retraso_total_minutos=total_retraso,
            costo_total_usd=costo_total,
            jornada_puntual=(total_tardias == 0),
            por_ruta=tuple(acumuladores_ruta),
        )

    def simular_lote(self, ids_dias: Iterable[int]) -> AcumuladorGlobal:
        """Ejecuta un lote de escenarios y devuelve sus acumuladores parciales."""
        acumulador = AcumuladorGlobal.vacio(self.config.rutas)
        for id_dia in ids_dias:
            jornada = self.simular_jornada(id_dia)
            acumulador = acumulador.agregar_jornada(jornada)
        return acumulador

    def ejecutar_secuencial(self) -> AcumuladorGlobal:
        """Ejecuta todos los días configurados sin procesos trabajadores."""
        lotes = generar_lotes(self.config.dias, self.config.tamano_lote)
        consolidado = AcumuladorGlobal.vacio(self.config.rutas)
        for inicio, fin in lotes:
            parcial = self.simular_lote(range(inicio, fin))
            consolidado = consolidado.combinar(parcial)
        return consolidado
