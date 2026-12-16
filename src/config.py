"""Carga y validación de la configuración desde archivo JSON."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from src.models import ConfiguracionCaso, Parada, RutaVehiculo


class ConfiguracionError(ValueError):
    """Error descriptivo cuando el archivo JSON o sus parámetros son inválidos."""


def parsear_hora_a_minutos(valor: Any, nombre_campo: str) -> int:
    """Convierte una cadena 'HH:MM' a minutos transcurridos desde la medianoche."""
    if not isinstance(valor, str) or ":" not in valor:
        raise ConfiguracionError(
            f"El campo '{nombre_campo}' debe tener formato 'HH:MM'."
        )
    partes = valor.strip().split(":")
    if len(partes) != 2:
        raise ConfiguracionError(
            f"El campo '{nombre_campo}' debe tener formato 'HH:MM'."
        )
    try:
        horas = int(partes[0])
        minutos = int(partes[1])
    except ValueError as exc:
        raise ConfiguracionError(
            f"El campo '{nombre_campo}' contiene valores no numéricos."
        ) from exc

    if not (0 <= horas <= 23 and 0 <= minutos <= 59):
        raise ConfiguracionError(
            f"El campo '{nombre_campo}' está fuera de rango horario válido."
        )
    return horas * 60 + minutos


def _leer_entero(datos: dict[str, Any], clave: str, minimo: int | None = None) -> int:
    if clave not in datos:
        raise ConfiguracionError(f"Falta el campo obligatorio '{clave}' en el JSON.")
    valor = datos[clave]
    if isinstance(valor, bool) or not isinstance(valor, int):
        raise ConfiguracionError(f"El campo '{clave}' debe ser un número entero.")
    if minimo is not None and valor < minimo:
        raise ConfiguracionError(
            f"El campo '{clave}' debe ser mayor o igual a {minimo}."
        )
    return valor


def _leer_flotante(
    datos: dict[str, Any],
    clave: str,
    minimo: float | None = None,
    maximo: float | None = None,
) -> float:
    if clave not in datos:
        raise ConfiguracionError(f"Falta el campo obligatorio '{clave}' en el JSON.")
    valor = datos[clave]
    if isinstance(valor, bool) or not isinstance(valor, (int, float)):
        raise ConfiguracionError(f"El campo '{clave}' debe ser numérico.")
    numero = float(valor)
    if minimo is not None and numero < minimo:
        raise ConfiguracionError(
            f"El campo '{clave}' debe ser mayor o igual a {minimo}."
        )
    if maximo is not None and numero > maximo:
        raise ConfiguracionError(
            f"El campo '{clave}' debe ser menor o igual a {maximo}."
        )
    return numero


def _leer_cadena(datos: dict[str, Any], clave: str) -> str:
    if clave not in datos:
        raise ConfiguracionError(f"Falta el campo obligatorio '{clave}' en el JSON.")
    valor = datos[clave]
    if not isinstance(valor, str) or not valor.strip():
        raise ConfiguracionError(
            f"El campo '{clave}' debe ser una cadena de texto no vacía."
        )
    return valor.strip()


def _parsear_parada(raw: Any, vehiculo_id: str, indice: int) -> Parada:
    if not isinstance(raw, dict):
        raise ConfiguracionError(
            f"La parada #{indice + 1} del vehículo '{vehiculo_id}' debe ser un objeto."
        )
    cliente_id = _leer_cadena(raw, "cliente_id")
    origen_id = _leer_cadena(raw, "origen_id")
    viaje_min = _leer_entero(raw, "viaje_min_minutos", minimo=0)
    viaje_max = _leer_entero(raw, "viaje_max_minutos", minimo=0)
    if viaje_min > viaje_max:
        raise ConfiguracionError(
            f"En '{vehiculo_id}' ({cliente_id}), viaje_min_minutos no puede superar viaje_max_minutos."
        )
    return Parada(
        cliente_id=cliente_id,
        origen_id=origen_id,
        viaje_min_minutos=viaje_min,
        viaje_max_minutos=viaje_max,
    )


def _parsear_rutas(raw_rutas: Any) -> tuple[RutaVehiculo, ...]:
    if not isinstance(raw_rutas, list) or not raw_rutas:
        raise ConfiguracionError("El campo 'rutas' debe ser una lista no vacía.")

    rutas: list[RutaVehiculo] = []
    for idx_ruta, raw_ruta in enumerate(raw_rutas):
        if not isinstance(raw_ruta, dict):
            raise ConfiguracionError(
                f"La ruta en posición {idx_ruta} debe ser un objeto JSON."
            )
        vehiculo_id = _leer_cadena(raw_ruta, "vehiculo_id")
        raw_paradas = raw_ruta.get("paradas")
        if not isinstance(raw_paradas, list) or not raw_paradas:
            raise ConfiguracionError(
                f"El vehículo '{vehiculo_id}' debe definir al menos una parada."
            )
        paradas = tuple(
            _parsear_parada(raw_parada, vehiculo_id, idx_parada)
            for idx_parada, raw_parada in enumerate(raw_paradas)
        )
        rutas.append(RutaVehiculo(vehiculo_id=vehiculo_id, paradas=paradas))

    return tuple(rutas)


def validar_configuracion(config: ConfiguracionCaso) -> None:
    """Valida invariantes de negocio y parámetros editables de la configuración."""
    if config.hora_limite_minutos < config.hora_salida_minutos:
        raise ConfiguracionError(
            "La hora límite de puntualidad no puede ser anterior a la hora de salida."
        )
    if config.descarga_min_minutos < 0 or config.descarga_min_minutos > config.descarga_max_minutos:
        raise ConfiguracionError(
            "El rango de descarga debe cumplir 0 <= descarga_min_minutos <= descarga_max_minutos."
        )
    if not (0.0 <= config.probabilidad_incidente <= 1.0):
        raise ConfiguracionError("La probabilidad de incidente debe estar entre 0 y 1.")
    if config.demora_incidente_minutos < 0:
        raise ConfiguracionError("La demora por incidente debe ser un entero >= 0.")
    if config.dias < 1:
        raise ConfiguracionError("La cantidad de días debe ser un entero >= 1.")
    if config.semilla_base < 0:
        raise ConfiguracionError("La semilla base debe ser un entero >= 0.")
    if config.trabajadores < 1:
        raise ConfiguracionError("La cantidad de trabajadores debe ser un entero >= 1.")
    if config.tamano_lote < 1:
        raise ConfiguracionError("El tamaño de lote debe ser un entero >= 1.")
    if not config.rutas:
        raise ConfiguracionError("Debe existir al menos una ruta de vehículo.")


def cargar_configuracion(ruta_archivo: str | Path) -> ConfiguracionCaso:
    """Carga y valida la configuración del caso desde un archivo JSON."""
    ruta = Path(ruta_archivo)
    if not ruta.exists():
        raise ConfiguracionError(f"No se encontró el archivo de configuración: {ruta}")

    try:
        contenido = ruta.read_text(encoding="utf-8")
        datos = json.loads(contenido)
    except OSError as exc:
        raise ConfiguracionError(f"No se pudo leer el archivo {ruta}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise ConfiguracionError(f"El archivo {ruta} no es un JSON válido: {exc}") from exc

    if not isinstance(datos, dict):
        raise ConfiguracionError("La raíz del archivo JSON debe ser un objeto.")

    hora_salida = parsear_hora_a_minutos(datos.get("hora_salida"), "hora_salida")
    hora_limite = parsear_hora_a_minutos(datos.get("hora_limite"), "hora_limite")

    config = ConfiguracionCaso(
        descripcion=_leer_cadena(datos, "descripcion"),
        hora_salida_minutos=hora_salida,
        hora_limite_minutos=hora_limite,
        descarga_min_minutos=_leer_entero(datos, "descarga_min_minutos", minimo=0),
        descarga_max_minutos=_leer_entero(datos, "descarga_max_minutos", minimo=0),
        probabilidad_incidente=_leer_flotante(
            datos, "probabilidad_incidente", minimo=0.0, maximo=1.0
        ),
        demora_incidente_minutos=_leer_entero(datos, "demora_incidente_minutos", minimo=0),
        costo_vehiculo_usd=_leer_flotante(datos, "costo_vehiculo_usd", minimo=0.0),
        penalizacion_entrega_tardia_usd=_leer_flotante(
            datos, "penalizacion_entrega_tardia_usd", minimo=0.0
        ),
        meta_jornadas_puntuales=_leer_flotante(
            datos, "meta_jornadas_puntuales", minimo=0.0, maximo=1.0
        ),
        dias=_leer_entero(datos, "dias", minimo=1),
        semilla_base=_leer_entero(datos, "semilla_base", minimo=0),
        trabajadores=_leer_entero(datos, "trabajadores", minimo=1),
        tamano_lote=_leer_entero(datos, "tamano_lote", minimo=1),
        rutas=_parsear_rutas(datos.get("rutas")),
    )
    validar_configuracion(config)
    return config
