# Simulación de Distribución Urbana mediante `multiprocessing`

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?style=flat-square&logo=python&logoColor=white)
![GUI](https://img.shields.io/badge/GUI-Tkinter%20%2F%20ttk-0F766E?style=flat-square)
![Parallelism](https://img.shields.io/badge/Multiprocessing-spawn-2563EB?style=flat-square)
![Dependencies](https://img.shields.io/badge/Runtime%20Deps-Stdlib%20Only-16A34A?style=flat-square)
![Tests](https://img.shields.io/badge/Validación-27%20tests%20OK-15803D?style=flat-square)

Aplicación de escritorio orientada a objetos en Python para estimar el cumplimiento horario y el costo promedio diario de una operación de distribución urbana de alimentos en Cuenca mediante **simulación Monte Carlo**, comparando ejecución **secuencial** y **multiproceso (`spawn`)** con distribución dinámica por lotes, comunicación por colas y cancelación cooperativa.

---

## Descripción del caso

Dos vehículos (`V1` y `V2`) salen simultáneamente del depósito (`DEP`) a las **08:00** para atender **6 restaurantes distintos cada uno** (12 entregas por jornada, sin retorno al depósito). Todas las entregas deben completarse hasta las **12:00** (límite inclusivo).

| Parámetro | Regla del modelo (`caso_distribucion.json`) |
|---|---|
| Flota y clientes | `V1` (`R01`–`R06`) y `V2` (`R07`–`R12`), 12 entregas/jornada |
| Ventana horaria | Salida `08:00`, límite inclusivo `12:00` (240 minutos) |
| Tiempos de viaje | Enteros uniformes en el rango específico de cada tramo |
| Descargas | Enteros uniformes entre `10` y `20` min por cliente |
| Incidentes | Probabilidad inicial `0.10` por tramo (máx. 1/tramo, `+20` min) |
| Costo diario | `USD 120 + 15 × entregas tardías` (`$60`/vehículo + `$15`/tardía) |
| Meta operativa | **95 %** de jornadas con las 12 entregas puntuales |
| Reproducibilidad | `random.Random(semilla_base + id_dia)` con 3 sorteos fijos por parada |

---

## Vista previa de la interfaz gráfica

<table>
  <tr>
    <td width="50%">
      <strong>1. Historial de corridas y descarga CSV</strong><br/>
      <img src="docs/capturas/01_historial.png" alt="Historial de corridas"/>
    </td>
    <td width="50%">
      <strong>2. Resumen empresarial y desempeño por vehículo</strong><br/>
      <img src="docs/capturas/02_resumen.png" alt="Resumen empresarial"/>
    </td>
  </tr>
  <tr>
    <td width="50%">
      <strong>3. Recorrido de ida interactivo (V1 y V2)</strong><br/>
      <img src="docs/capturas/03_recorrido.png" alt="Recorrido de vehículos"/>
    </td>
    <td width="50%">
      <strong>4. Comparación de rendimiento (Ts, Tp, S y E)</strong><br/>
      <img src="docs/capturas/04_comparacion.png" alt="Comparación secuencial vs multiproceso"/>
    </td>
  </tr>
</table>

---

## Arquitectura y diseño orientado a objetos

La aplicación separa de forma estricta **modelos de dominio**, **configuración**, **simulación pura**, **métricas**, **coordinación paralela**, **experimentos** y **presentación (GUI)**. La lógica de una jornada (`SimuladorDistribucion`) se reutiliza idénticamente en modo secuencial y multiproceso sin depender de widgets.

### Diagrama de clases

```mermaid
classDiagram
    class ConfiguracionCaso {
        +int hora_salida_minutos
        +int hora_limite_minutos
        +float probabilidad_incidente
        +int demora_incidente_minutos
        +int dias
        +int semilla_base
        +int trabajadores
        +int tamano_lote
        +tuple~RutaVehiculo~ rutas
        +con_parametros(...) ConfiguracionCaso
    }

    class RutaVehiculo {
        +str vehiculo_id
        +tuple~Parada~ paradas
    }

    class Parada {
        +str cliente_id
        +str origen_id
        +int viaje_min_minutos
        +int viaje_max_minutos
    }

    class AcumuladorGlobal {
        +int dias_completados
        +int entregas_puntuales
        +int entregas_tardias
        +int jornadas_completamente_puntuales
        +int retraso_total_minutos
        +float costo_total_usd
        +tuple~AcumuladorRuta~ por_ruta
        +agregar_jornada(ResultadoJornada) AcumuladorGlobal
        +combinar(AcumuladorGlobal) AcumuladorGlobal
    }

    class SimuladorDistribucion {
        +ConfiguracionCaso config
        +simular_jornada(int) ResultadoJornada
        +simular_lote(Iterable, Callable) AcumuladorGlobal
        +simular_jornada_detallada(int) DetalleJornada
        +ejecutar_secuencial() AcumuladorGlobal
    }

    class CoordinadorEjecucion {
        <<abstract>>
        +iniciar()
        +paso(float) bool
        +solicitar_cancelacion()
        +obtener_progreso() ProgresoEjecucion
        +cerrar_ordenadamente(float) ResultadoEjecucion
    }

    class CoordinadorSecuencial {
        +paso(float) bool
    }

    class CoordinadorMultiproceso {
        -Queue cola_tareas
        -Queue cola_resultados
        -Event evento_cancelacion
        -list~Process~ procesos
        +paso(float) bool
    }

    class AplicacionSimulacionGUI {
        -CoordinadorEjecucion coordinador
        -list~RegistroExperimento~ historial
        +iniciar_plan_experimentos(list)
        +cerrar_recursos_activos(float)
    }

    ConfiguracionCaso *-- RutaVehiculo
    RutaVehiculo *-- Parada
    SimuladorDistribucion --> ConfiguracionCaso
    SimuladorDistribucion ..> AcumuladorGlobal
    CoordinadorEjecucion <|-- CoordinadorSecuencial
    CoordinadorEjecucion <|-- CoordinadorMultiproceso
    CoordinadorSecuencial --> SimuladorDistribucion
    CoordinadorMultiproceso ..> SimuladorDistribucion : workers spawn
    AplicacionSimulacionGUI --> CoordinadorEjecucion
```

### Flujo de procesos y comunicación (`spawn`)

```mermaid
flowchart LR
    GUI["Proceso Principal (GUI Tkinter + CoordinadorMultiproceso)"]
    QT["Queue de tareas\n(TareaLote / CentinelaFin)"]
    QR["Queue de resultados\n(Inicio+PID / AcumuladorLote / Error / Salida)"]
    EV["multiprocessing.Event\n(Cancelación cooperativa)"]
    W1["Process Worker 1\nejecutar_trabajador()"]
    W2["Process Worker 2\nejecutar_trabajador()"]

    GUI -- "Despacho acotado\n(sin congelar GUI)" --> QT
    QT --> W1
    QT --> W2
    EV -. "Consultado entre\njornadas" .-> W1
    EV -. "Consultado entre\njornadas" .-> W2
    W1 --> QR
    W2 --> QR
    QR -- "Drenaje no bloqueante\n(root.after) y consolidación" --> GUI
```

---

## Estructura del proyecto

```text
.
├── main.py                              # Punto de entrada (if __name__ == "__main__")
├── caso_distribucion.json               # Datos base de rutas, horarios y costos
├── requirements.txt                     # Versiones y requisitos del entorno
├── src/
│   ├── models.py                        # Dataclasses inmutables serializables (dominio y acumuladores)
│   ├── config.py                        # Carga y validación estricta del JSON
│   ├── simulation.py                    # Simulador Monte Carlo y trazado detallado por día
│   ├── metrics.py                       # Indicadores empresariales, equivalencia, S y E
│   ├── parallel.py                      # Protocolo IPC, worker spawn y coordinadores
│   ├── experiments.py                   # Plan oficial de 18 corridas, CSV y datos del entorno
│   ├── icons.py                         # Cargador de iconos PNG con tk.PhotoImage
│   ├── gui.py                           # Interfaz gráfica Tkinter (ttk)
│   └── assets/icons/                    # Iconos PNG minimalistas estilo Lucide
├── tests/
│   ├── test_config.py                   # Validación de JSON y parámetros
│   ├── test_simulation.py               # Casos manuales controlados, lotes y trazado detallado
│   ├── test_parallel.py                 # Equivalencia, 23 días/lote 10, cancelación y fallos
│   ├── test_experiments.py              # Plan de 18 corridas, CSV y métricas S/E
│   └── test_gui.py                      # Validación de campos, bloqueo, cancelación y cierre GUI
├── resultados/
│   └── experimentos_18_corridas.csv     # Mediciones oficiales de las 18 ejecuciones con GUI
└── docs/
    ├── capturas/                        # Capturas de la aplicación en funcionamiento
    └── guia_informe.md                  # Guía de apoyo con resultados y puntos clave del análisis
```

---

## Instalación y ejecución desde terminal

### Requisitos

- **Python 3.10 o superior** con soporte de **Tkinter** (biblioteca estándar).
- No requiere dependencias externas para ejecutar la aplicación ni las pruebas (ver [`requirements.txt`](requirements.txt)).

En Linux (si Tkinter no viene preinstalado con Python):
```bash
# Ubuntu / Debian
sudo apt install python3-tk

# Arch Linux
sudo pacman -S tk
```

### Clonar y ejecutar la interfaz gráfica

```bash
git clone https://github.com/rafael2000-prog/Simulaci-n-de-distribuci-n-multiprocessing.git
cd Simulaci-n-de-distribuci-n-multiprocessing

python3 main.py
```

También es posible especificar otro archivo JSON de configuración:
```bash
python3 main.py --json ruta/a/mi_caso.json
```

---

## Pruebas y validación obligatoria

Ejecutar toda la suite de validación automatizada (**27 pruebas**):

```bash
python3 -m unittest discover -s tests -v
```

| Validación exigida (Sección 7) | Cobertura en `tests/` |
|---|---|
| Ruta pequeña controlada con entrega a las `12:00` y tardía (+ incidente) | `tests/test_simulation.py` |
| Equivalencia exacta secuencial vs. multiproceso (1 y 2 trabajadores) | `tests/test_parallel.py` |
| Días no divisibles por lote (`23` días, lote `10` → `23` jornadas, `276` entregas) | `tests/test_simulation.py`, `tests/test_parallel.py` |
| Probabilidades `0` y `1` manteniendo los 3 sorteos por parada | `tests/test_parallel.py` |
| Cancelación cooperativa sin procesos trabajadores vivos | `tests/test_parallel.py`, `tests/test_gui.py` |
| Detección de excepciones, `exitcode != 0` y lotes duplicados | `tests/test_parallel.py` |
| Entradas inválidas, JSON ausente y cierre de ventana con workers activos | `tests/test_config.py`, `tests/test_gui.py` |

---

## Resultados experimentales oficiales (18 corridas con GUI)

Las 18 ejecuciones de la sección 8 se ejecutaron **directamente a través de la aplicación con GUI** (semilla `2026`, lote `100`, probabilidad `0.10`, demora `20` min, actualización visual cada `50 ms`, sondeo secuencial `1 ms` con bloques de `35 ms` y sondeo multiproceso `5 ms`). El registro completo se encuentra en [`resultados/experimentos_18_corridas.csv`](resultados/experimentos_18_corridas.csv).

### Entorno de prueba

| Componente | Especificación |
|---|---|
| Sistema operativo | Linux 7.3.8-arch1-1 (`x86_64`) |
| Procesador | 12th Gen Intel Core i9-12900K (16 núcleos físicos / 24 lógicos) |
| Memoria RAM | 31.03 GB |
| Python / GUI / Inicio MP | Python `3.14.10` · Tkinter (Tk `8.6` / Tcl `8.6`) · `spawn` |

### Tiempos, rendimiento, aceleramiento ($S$) y eficiencia ($E$)

| Días ($N$) | Modo | Trab. ($p$) | Rep. 1 (s) | Rep. 2 (s) | Rep. 3 (s) | Promedio (s) | Mín / Máx (s) | Rendimiento (d/s) | $S = T_s / T_p$ | $E = S / p$ |
|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 10 000 | Secuencial | N/A | 0.1508 | 0.1393 | 0.1440 | **0.1447** | 0.1393 / 0.1508 | 69 107.8 | — | — |
| 10 000 | Multiproceso | 1 | 0.2150 | 0.2169 | 0.2111 | **0.2143** | 0.2111 / 0.2169 | 46 656.8 | 0.675× | 67.5 % |
| 10 000 | Multiproceso | 2 | 0.1383 | 0.1456 | 0.1382 | **0.1407** | 0.1382 / 0.1456 | 71 084.8 | 1.029× | 51.4 % |
| 100 000 | Secuencial | N/A | 1.3620 | 1.3637 | 1.3878 | **1.3712** | 1.3620 / 1.3878 | 72 930.5 | — | — |
| 100 000 | Multiproceso | 1 | 1.4010 | 1.3903 | 1.3839 | **1.3917** | 1.3839 / 1.4010 | 71 853.6 | 0.985× | 98.5 % |
| 100 000 | Multiproceso | 2 | 0.7814 | 0.7703 | 0.7770 | **0.7762** | 0.7703 / 0.7814 | 128 830.9 | **1.766×** | **88.3 %** |

### Indicadores empresariales consolidados (idénticos en los 3 modos)

| Escenarios ($N$) | Entregas puntuales | Jornadas 100 % puntuales | Retraso promedio | Costo diario | V1 puntualidad (tardías) | V2 puntualidad (tardías) | Meta 95 % |
|---:|---:|---:|---:|---:|---:|---:|---|
| 10 000 | 98.6800 % | 85.0000 % | 0.1487 min | USD 122.3760 | 99.2033 % (478) | 98.1567 % (1 106) | No alcanza |
| 100 000 | 98.6703 % | 84.8380 % | 0.1511 min | USD 122.3934 | 99.1808 % (4 915) | 98.1598 % (11 041) | No alcanza |

> **Hallazgo clave:** Bajo los supuestos del modelo, el plan actual alcanza **84.84 %** de jornadas completamente puntuales (`N = 100 000`), por debajo de la meta del **95 %**. La ruta **V2** concentra el **69.2 %** de las entregas tardías debido a su mayor tiempo de viaje acumulado.
