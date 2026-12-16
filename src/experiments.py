"""Gestión de experimentos reproducibles, exportación CSV e información de entorno."""

from __future__ import annotations

import csv
import multiprocessing
import os
import platform
import statistics
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from src.metrics import (
    calcular_comparacion_rendimiento,
    calcular_rendimiento,
)
from src.models import ConfiguracionCaso
from src.parallel import EstadoEjecucion, ModoEjecucion, ResultadoEjecucion


COLUMNAS_CSV_EXPERIMENTOS: tuple[str, ...] = (
    "tamano",
    "modo",
    "trabajadores",
    "lote",
    "semilla",
    "probabilidad",
    "demora",
    "repeticion",
    "dias_completados",
    "segundos",
    "estado",
    "entregas_puntuales_pct",
    "jornadas_puntuales_pct",
    "retraso_promedio_min",
    "costo_promedio_diario_usd",
    "v1_puntuales_pct",
    "v1_tardias",
    "v2_puntuales_pct",
    "v2_tardias",
    "cumple_meta_95",
    "entregas_puntuales_total",
    "entregas_tardias_total",
    "jornadas_puntuales_total",
    "retraso_total_min",
    "pids",
)


@dataclass(frozen=True)
class CasoExperimento:
    """Define una corrida individual dentro del plan experimental oficial."""

    indice: int
    dias: int
    modo: ModoEjecucion
    trabajadores: int | None
    repeticion: int
    lote: int = 100
    semilla: int = 2026
    probabilidad: float = 0.10
    demora: int = 20

    def aplicar_a_config(self, config_base: ConfiguracionCaso) -> ConfiguracionCaso:
        """Devuelve la configuración inmutable lista para esta corrida."""
        return config_base.con_parametros(
            dias=self.dias,
            semilla_base=self.semilla,
            trabajadores=1 if self.trabajadores is None else self.trabajadores,
            tamano_lote=self.lote,
            probabilidad_incidente=self.probabilidad,
            demora_incidente_minutos=self.demora,
        )


@dataclass(frozen=True)
class RegistroExperimento:
    """Fila serializable para el CSV de resultados experimentales."""

    tamano: int
    modo: str
    trabajadores: str
    lote: int
    semilla: int
    probabilidad: float
    demora: int
    repeticion: int
    dias_completados: int
    segundos: float
    estado: str
    entregas_puntuales_pct: str
    jornadas_puntuales_pct: str
    retraso_promedio_min: str
    costo_promedio_diario_usd: str
    v1_puntuales_pct: str
    v1_tardias: int | str
    v2_puntuales_pct: str
    v2_tardias: int | str
    cumple_meta_95: str
    entregas_puntuales_total: int
    entregas_tardias_total: int
    jornadas_puntuales_total: int
    retraso_total_min: int
    pids: str

    def como_diccionario(self) -> dict[str, Any]:
        """Convierte el registro a un diccionario alineado con COLUMNAS_CSV_EXPERIMENTOS."""
        return {
            "tamano": self.tamano,
            "modo": self.modo,
            "trabajadores": self.trabajadores,
            "lote": self.lote,
            "semilla": self.semilla,
            "probabilidad": f"{self.probabilidad:.4f}",
            "demora": self.demora,
            "repeticion": self.repeticion,
            "dias_completados": self.dias_completados,
            "segundos": f"{self.segundos:.6f}",
            "estado": self.estado,
            "entregas_puntuales_pct": self.entregas_puntuales_pct,
            "jornadas_puntuales_pct": self.jornadas_puntuales_pct,
            "retraso_promedio_min": self.retraso_promedio_min,
            "costo_promedio_diario_usd": self.costo_promedio_diario_usd,
            "v1_puntuales_pct": self.v1_puntuales_pct,
            "v1_tardias": self.v1_tardias,
            "v2_puntuales_pct": self.v2_puntuales_pct,
            "v2_tardias": self.v2_tardias,
            "cumple_meta_95": self.cumple_meta_95,
            "entregas_puntuales_total": self.entregas_puntuales_total,
            "entregas_tardias_total": self.entregas_tardias_total,
            "jornadas_puntuales_total": self.jornadas_puntuales_total,
            "retraso_total_min": self.retraso_total_min,
            "pids": self.pids,
        }


@dataclass(frozen=True)
class ResumenGrupoExperimental:
    """Estadísticas agregadas de las repeticiones para un tamaño y modo."""

    tamano: int
    modo: str
    trabajadores: int | None
    tiempos_s: tuple[float, ...]
    tiempo_promedio_s: float
    tiempo_min_s: float
    tiempo_max_s: float
    rendimiento_dias_s: float | None
    aceleramiento: float | None
    eficiencia: float | None


def generar_plan_experimentos(
    *,
    tamanos: tuple[int, ...] = (10_000, 100_000),
    repeticiones: int = 3,
    lote: int = 100,
    semilla: int = 2026,
    probabilidad: float = 0.10,
    demora: int = 20,
) -> list[CasoExperimento]:
    """Construye la matriz oficial de 18 corridas de la sección 8."""
    configuraciones_modo: tuple[tuple[ModoEjecucion, int | None], ...] = (
        (ModoEjecucion.SECUENCIAL, None),
        (ModoEjecucion.MULTIPROCESO, 1),
        (ModoEjecucion.MULTIPROCESO, 2),
    )
    plan: list[CasoExperimento] = []
    indice = 1
    for dias in tamanos:
        for modo, trabajadores in configuraciones_modo:
            for rep in range(1, repeticiones + 1):
                plan.append(
                    CasoExperimento(
                        indice=indice,
                        dias=dias,
                        modo=modo,
                        trabajadores=trabajadores,
                        repeticion=rep,
                        lote=lote,
                        semilla=semilla,
                        probabilidad=probabilidad,
                        demora=demora,
                    )
                )
                indice += 1
    return plan


def _formatear_float(valor: float | None, decimales: int = 4) -> str:
    if valor is None:
        return "sin datos"
    return f"{valor:.{decimales}f}"


def construir_registro_experimento(
    resultado: ResultadoEjecucion,
    *,
    repeticion: int = 1,
) -> RegistroExperimento:
    """Transforma un ResultadoEjecucion en un registro listo para exportar a CSV."""
    resumen = resultado.resumen
    acc = resultado.acumulador
    rutas_map = {r.vehiculo_id: r for r in resumen.por_ruta}
    v1 = rutas_map.get("V1")
    v2 = rutas_map.get("V2")

    if resumen.sin_datos:
        cumple_txt = "sin datos"
    elif resumen.cumple_meta is None:
        cumple_txt = "no concluyente"
    else:
        cumple_txt = "si" if resumen.cumple_meta else "no"

    trabajadores_txt = (
        "N/A"
        if resultado.trabajadores_usados is None
        else str(resultado.trabajadores_usados)
    )
    pids_txt = (
        ";".join(str(pid) for pid in resultado.pids_trabajadores)
        if resultado.pids_trabajadores
        else "N/A"
    )

    return RegistroExperimento(
        tamano=resultado.config.dias,
        modo=resultado.modo.value,
        trabajadores=trabajadores_txt,
        lote=resultado.config.tamano_lote,
        semilla=resultado.config.semilla_base,
        probabilidad=resultado.config.probabilidad_incidente,
        demora=resultado.config.demora_incidente_minutos,
        repeticion=repeticion,
        dias_completados=acc.dias_completados,
        segundos=resultado.duracion_segundos,
        estado=resultado.estado.value,
        entregas_puntuales_pct=_formatear_float(resumen.entregas_puntuales_pct, 4),
        jornadas_puntuales_pct=_formatear_float(resumen.jornadas_puntuales_pct, 4),
        retraso_promedio_min=_formatear_float(resumen.retraso_promedio_minutos, 4),
        costo_promedio_diario_usd=_formatear_float(resumen.costo_promedio_diario_usd, 4),
        v1_puntuales_pct=(
            _formatear_float(v1.porcentaje_puntuales, 4) if v1 is not None else "sin datos"
        ),
        v1_tardias=v1.entregas_tardias if (v1 is not None and not resumen.sin_datos) else "sin datos",
        v2_puntuales_pct=(
            _formatear_float(v2.porcentaje_puntuales, 4) if v2 is not None else "sin datos"
        ),
        v2_tardias=v2.entregas_tardias if (v2 is not None and not resumen.sin_datos) else "sin datos",
        cumple_meta_95=cumple_txt,
        entregas_puntuales_total=acc.entregas_puntuales,
        entregas_tardias_total=acc.entregas_tardias,
        jornadas_puntuales_total=acc.jornadas_completamente_puntuales,
        retraso_total_min=acc.retraso_total_minutos,
        pids=pids_txt,
    )


def exportar_registros_csv(
    registros: list[RegistroExperimento],
    ruta_destino: str | Path,
) -> Path:
    """Guarda los registros experimentales en formato CSV UTF-8."""
    ruta = Path(ruta_destino)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    with ruta.open("w", encoding="utf-8", newline="") as archivo:
        escritor = csv.DictWriter(archivo, fieldnames=COLUMNAS_CSV_EXPERIMENTOS)
        escritor.writeheader()
        for registro in registros:
            escritor.writerow(registro.como_diccionario())
    return ruta


def resumir_resultados_experimentales(
    registros: list[RegistroExperimento],
) -> list[ResumenGrupoExperimental]:
    """Agrupa registros completos por tamaño/modo/trabajadores y calcula Ts, Tp, S y E."""
    agrupados: dict[tuple[int, str, int | None], list[float]] = {}
    for reg in registros:
        if reg.estado != EstadoEjecucion.COMPLETADA.value:
            continue
        trabajadores = None if reg.trabajadores == "N/A" else int(reg.trabajadores)
        clave = (reg.tamano, reg.modo, trabajadores)
        agrupados.setdefault(clave, []).append(reg.segundos)

    promedios_secuenciales: dict[int, float] = {}
    for (tamano, modo, _trab), tiempos in agrupados.items():
        if modo == ModoEjecucion.SECUENCIAL.value and tiempos:
            promedios_secuenciales[tamano] = statistics.fmean(tiempos)

    resumenes: list[ResumenGrupoExperimental] = []
    claves_ordenadas = sorted(
        agrupados.keys(),
        key=lambda c: (c[0], 0 if c[1] == ModoEjecucion.SECUENCIAL.value else 1, c[2] or 0),
    )
    for tamano, modo, trabajadores in claves_ordenadas:
        tiempos = tuple(agrupados[(tamano, modo, trabajadores)])
        promedio = statistics.fmean(tiempos)
        rendimiento = calcular_rendimiento(tamano, promedio)
        aceleramiento: float | None = None
        eficiencia: float | None = None
        if (
            modo == ModoEjecucion.MULTIPROCESO.value
            and trabajadores is not None
            and tamano in promedios_secuenciales
        ):
            comp = calcular_comparacion_rendimiento(
                dias=tamano,
                tiempo_secuencial=promedios_secuenciales[tamano],
                tiempo_paralelo=promedio,
                trabajadores=trabajadores,
            )
            aceleramiento = comp.aceleramiento
            eficiencia = comp.eficiencia

        resumenes.append(
            ResumenGrupoExperimental(
                tamano=tamano,
                modo=modo,
                trabajadores=trabajadores,
                tiempos_s=tiempos,
                tiempo_promedio_s=promedio,
                tiempo_min_s=min(tiempos),
                tiempo_max_s=max(tiempos),
                rendimiento_dias_s=rendimiento,
                aceleramiento=aceleramiento,
                eficiencia=eficiencia,
            )
        )
    return resumenes


def _leer_cpu_y_nucleos_linux() -> tuple[str | None, int | None]:
    cpuinfo = Path("/proc/cpuinfo")
    if not cpuinfo.exists():
        return None, None
    modelo: str | None = None
    pares_fisicos: set[tuple[str, str]] = set()
    physical_id: str | None = None
    core_id: str | None = None
    try:
        for linea in cpuinfo.read_text(encoding="utf-8", errors="ignore").splitlines():
            if not linea.strip():
                if physical_id is not None and core_id is not None:
                    pares_fisicos.add((physical_id, core_id))
                physical_id = None
                core_id = None
                continue
            if ":" not in linea:
                continue
            clave, valor = (parte.strip() for parte in linea.split(":", 1))
            if clave == "model name" and modelo is None:
                modelo = valor
            elif clave == "physical id":
                physical_id = valor
            elif clave == "core id":
                core_id = valor
        if physical_id is not None and core_id is not None:
            pares_fisicos.add((physical_id, core_id))
    except OSError:
        return None, None
    return modelo, (len(pares_fisicos) if pares_fisicos else None)


def _leer_ram_total_gb_linux() -> float | None:
    meminfo = Path("/proc/meminfo")
    if not meminfo.exists():
        return None
    try:
        for linea in meminfo.read_text(encoding="utf-8", errors="ignore").splitlines():
            if linea.startswith("MemTotal:"):
                partes = linea.split()
                if len(partes) >= 2:
                    kb = int(partes[1])
                    return round(kb / (1024 * 1024), 2)
    except (OSError, ValueError):
        return None
    return None


def obtener_info_entorno() -> dict[str, str]:
    """Recopila los datos de hardware y software exigidos en la sección 8."""
    modelo_cpu, nucleos_fisicos = _leer_cpu_y_nucleos_linux()
    ram_gb = _leer_ram_total_gb_linux()
    cpu_texto = modelo_cpu or platform.processor() or platform.machine()

    try:
        import tkinter as tk

        version_tk = f"Tkinter (Tk {tk.TkVersion} / Tcl {tk.TclVersion})"
    except Exception:
        version_tk = "Tkinter no disponible"

    return {
        "sistema_operativo": f"{platform.system()} {platform.release()} ({platform.platform()})",
        "cpu": cpu_texto,
        "nucleos_fisicos": str(nucleos_fisicos) if nucleos_fisicos is not None else "No determinado",
        "nucleos_logicos": str(os.cpu_count() or "No determinado"),
        "ram_gb": f"{ram_gb:.2f} GB" if ram_gb is not None else "No determinado",
        "python": sys.version.split()[0],
        "biblioteca_gui": version_tk,
        "metodo_inicio_mp": multiprocessing.get_context("spawn").get_start_method(),
    }
