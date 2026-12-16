# Guía de apoyo para redactar el informe técnico (PDF)

Este documento resume la información técnica, las evidencias ya generadas en el repositorio y los puntos clave para responder cada sección exigida en la práctica 04. **No es el informe final**, sino material de referencia para redactarlo con criterio propio (y adaptarlo si decides re-ejecutar las 18 corridas en tu propia PC).

---

## 1. Checklist de secciones obligatorias del informe PDF (Sección 10)

- [ ] **Portada / Integrantes** y enlace público al repositorio GitHub.
- [ ] **Identificador exacto del commit evaluado** (ejecutar `git rev-parse HEAD` tras el último `push`).
- [ ] **Descripción del modelo de distribución** (rutas `V1`/`V2`, horarios `08:00–12:00`, sorteos, costos, supuestos y meta del 95 %).
- [ ] **Diagrama de clases** coherente con el código (ya tienes una versión en Mermaid en `README.md` lista para exportar o adaptar).
- [ ] **Flujo de procesos y mensajes** (`spawn`, `Process`, `Queue` de tareas, `Queue` de resultados, `Event`, centinelas y `join()`).
- [ ] **Entorno experimental** (SO, CPU, núcleos físicos/lógicos, RAM, versión de Python, Tkinter, método de inicio `spawn`, frecuencia de actualización de la GUI).
- [ ] **Validaciones obligatorias** (Sección 7 — pruebas automatizadas y/o casos reproducibles).
- [ ] **Tabla y gráfica de tiempos** de las 18 ejecuciones (3 repeticiones, promedio, mín/máx, rendimiento, aceleramiento $S$ y eficiencia $E$).
- [ ] **Indicadores empresariales** (puntualidad de entregas, jornadas 100 % puntuales, retraso promedio, costo diario, desglose `V1` vs `V2` y evaluación de la meta del 95 %).
- [ ] **Análisis de las 6 preguntas obligatorias** (Sección 9).
- [ ] **Conclusiones** sustentadas en datos y supuestos del modelo.
- [ ] **Contribución de cada integrante**.

---

## 2. Si vas a correr los experimentos en tu propia PC

Puedes usar el CSV ya incluido en `resultados/experimentos_18_corridas.csv`, **o** volver a generar las 18 corridas en tu equipo para sacar tus propias gráficas y tiempos:

1. Abre la GUI:
   ```bash
   python3 main.py
   ```
2. Pulsa **Batería oficial (18 corridas)** (mantiene `semilla=2026`, `lote=100`, `prob=0.10`, `demora=20` y el JSON original).
3. Al finalizar, pulsa **Descargar CSV**.
4. Obtén los datos exactos de tu hardware/software con:
   ```bash
   python3 -c "import json; from src.experiments import obtener_info_entorno; print(json.dumps(obtener_info_entorno(), indent=2, ensure_ascii=False))"
   ```

> **Qué cambia y qué NO cambia en otra PC:**
> - **Sí cambian:** los tiempos en segundos (`Ts`, `Tp`), rendimiento (`días/s`), aceleramiento (`S`), eficiencia (`E`) y los `PIDs` de los procesos.
> - **NO deben cambiar nunca** (con Python 3.10+ y semilla `2026`): todos los conteos enteros y métricas empresariales (`98.6800 %` / `85.0000 %` / `$122.3760` en 10 000 días; `98.6703 %` / `84.8380 %` / `$122.3934` en 100 000 días). Si coinciden al decimal, confirma reproducibilidad total entre equipos.

### Criterio de medición y frecuencia de actualización GUI (documentar en el informe)
- Medición con `time.perf_counter()` dentro de `CoordinadorSecuencial` y `CoordinadorMultiproceso` (`src/parallel.py`):
  - **Inicio:** antes de generar lotes, crear colas/evento y lanzar procesos trabajadores.
  - **Fin:** después de drenar/consolidar resultados y cerrar procesos (`join()`) y colas (`close()` + `join_thread()`).
  - **Excluido:** carga inicial del JSON, exportación CSV y renderizado final de tablas.
- Frecuencias de temporización de la GUI (`src/gui.py`):
  - Actualización visual de progreso limitada a cada **`50 ms`** (máx. 20 refrescos/s) en **ambos modos**.
  - Secuencial: bloques de hasta **`35 ms`** de cálculo con sondeo `root.after(1, ...)`.
  - Multiproceso: sondeo no bloqueante `root.after(5, ...)` y ventana acotada de lotes en vuelo (`max(trabajadores * 32, 64)`).

---

## 3. Resumen de resultados de referencia (PC actual)

### Entorno de referencia
- **SO:** Linux 7.3.8-arch1-1 (`x86_64`)
- **CPU:** 12th Gen Intel Core i9-12900K (16 núcleos físicos / 24 lógicos)
- **RAM:** 31.03 GB
- **Software:** Python `3.14.10`, Tkinter (`Tk 8.6 / Tcl 8.6`), inicio `multiprocessing`: `spawn`

### Rendimiento de las 18 corridas (`resultados/experimentos_18_corridas.csv`)

| $N$ (días) | Modo | $p$ | Rep. 1 (s) | Rep. 2 (s) | Rep. 3 (s) | Promedio (s) | Mín / Máx (s) | Rendimiento (d/s) | $S = T_s / T_p$ | $E = S / p$ |
|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 10 000 | Secuencial | N/A | 0.1508 | 0.1393 | 0.1440 | **0.1447** | 0.1393 / 0.1508 | 69 107.8 | — | — |
| 10 000 | Multiproceso | 1 | 0.2150 | 0.2169 | 0.2111 | **0.2143** | 0.2111 / 0.2169 | 46 656.8 | 0.675× | 67.5 % |
| 10 000 | Multiproceso | 2 | 0.1383 | 0.1456 | 0.1382 | **0.1407** | 0.1382 / 0.1456 | 71 084.8 | 1.029× | 51.4 % |
| 100 000 | Secuencial | N/A | 1.3620 | 1.3637 | 1.3878 | **1.3712** | 1.3620 / 1.3878 | 72 930.5 | — | — |
| 100 000 | Multiproceso | 1 | 1.4010 | 1.3903 | 1.3839 | **1.3917** | 1.3839 / 1.4010 | 71 853.6 | 0.985× | 98.5 % |
| 100 000 | Multiproceso | 2 | 0.7814 | 0.7703 | 0.7770 | **0.7762** | 0.7703 / 0.7814 | 128 830.9 | **1.766×** | **88.3 %** |

### Indicadores empresariales (exactamente iguales en los 3 modos)

| Indicador | `N = 10 000` | `N = 100 000` |
|---|---:|---:|
| Entregas puntuales (%) | `98.6800 %` (`118 416 / 120 000`) | `98.6703 %` (`1 184 044 / 1 200 000`) |
| Jornadas 100 % puntuales (%) | `85.0000 %` (`8 500 / 10 000`) | `84.8380 %` (`84 838 / 100 000`) |
| Retraso promedio por entrega | `0.1487 min` | `0.1511 min` |
| Costo promedio diario | `USD 122.3760` (`$120` fijos + `$2.38` multas) | `USD 122.3934` (`$120` fijos + `$2.39` multas) |
| Ruta V1 — Puntualidad (tardías) | `99.2033 %` (`478` tardías · `30.2 %` de atrasos) | `99.1808 %` (`4 915` tardías · `30.8 %` de atrasos) |
| Ruta V2 — Puntualidad (tardías) | `98.1567 %` (`1 106` tardías · `69.8 %` de atrasos) | `98.1598 %` (`11 041` tardías · `69.2 %` de atrasos) |
| Meta del 95 % de jornadas puntuales | **No alcanza** (`85.00 % < 95 %`) | **No alcanza** (`84.84 % < 95 %`) |

---

## 4. Puntos clave para responder las 6 preguntas del análisis (Sección 9)

### P1. ¿Alcanza la meta del 95 %? ¿Qué ruta concentra más incumplimientos y qué limitaciones tiene la conclusión?
- **Respuesta directa:** **No alcanza la meta del 95 %**. Con `N = 100 000` solo el **84.84 %** de las jornadas logran las 12 entregas a tiempo (aunque el 98.67 % de entregas individuales sean puntuales, basta que **una sola** de las 12 entregas llegue después de las 12:00 para que la jornada entera incumpla la meta).
- **Ruta crítica (`V2`):**
  - La ventana `08:00–12:00` equivale a **240 min**.
  - Tiempo medio teórico de **V1:** `105 min` viaje + `90 min` descarga + `12 min` incidentes = **207 min** (margen de 33 min).
  - Tiempo medio teórico de **V2:** `115 min` viaje + `90 min` descarga + `12 min` incidentes = **217 min** (solo 23 min de margen; un único incidente de `+20 min` casi agota el colchón y hace frecuente el atraso en `R12`).
  - Por ello **V2 concentra ~69.2 %** de todas las entregas tardías (`11 041` vs `4 915` de `V1`).
- **Limitaciones del modelo:**
  - Datos didácticos y distribuciones uniformes independientes (no reflejan tráfico real por franja horaria ni correlación entre tramos de la misma avenida en Cuenca).
  - No contempla capacidad/reposición de carga, descansos, ventanas individuales por cliente, tráfico de retorno al depósito ni incidentes variables mayores a 20 min.
  - Por lo tanto, el 84.84 % es una **estimación bajo los supuestos del modelo**, no una medición real de campo.

### P2. ¿Por qué los escenarios son adecuados para paralelizarse? Distinguir vehículo, jornada, lote y proceso
- **Naturaleza embarazosamente paralela:** cada día simulado `id_dia` es estadísticamente independiente de los demás (no hay estado compartido entre un día y el siguiente) y su generador `random.Random(semilla_base + id_dia)` es local.
- **Distinción conceptual clave:**
  - **Vehículo (`V1`, `V2`):** entidad del dominio que recorre 6 paradas secuencialmente desde las 08:00 dentro de un día. El número de vehículos (2) **no** define el número de procesos.
  - **Jornada (día / escenario):** unidad independiente de simulación (`id_dia` en `0..N-1`) que incluye el recorrido completo de **ambos** vehículos (`V1` y `V2`).
  - **Lote (`TareaLote`):** agrupación contigua de jornadas (`[inicio_dia, fin_dia)`, ej. 100 días) que se despacha como unidad de trabajo para amortizar el costo de serialización e IPC (evitando enviar mensajes por viaje, descarga o día suelto).
  - **Proceso (`multiprocessing.Process`):** trabajador del sistema operativo con memoria e intérprete Python propios (iniciado con `spawn`, evitando el GIL) que toma lotes disponibles dinámicamente y devuelve acumuladores parciales.

### P3. ¿Los modos generan los mismos resultados? Semillas, orden de generación y evidencia
- **Sí, exactamente idénticos** en todos los conteos enteros (`entregas_puntuales`, `entregas_tardias`, `jornadas_completamente_puntuales`, `retraso_total_minutos`, y por ruta `V1`/`V2`) y medias equivalentes dentro de `1e-9`.
- **Por qué se mantiene el determinismo:**
  - La semilla depende **exclusivamente** de `semilla_base + id_dia` (no del PID, ni del trabajador, ni del tamaño de lote, ni del orden en que regresen los lotes).
  - Dentro de cada jornada se recorre siempre `V1` luego `V2`, y en cada parada se hacen siempre los **3 sorteos en el mismo orden**: `randint(viaje)`, `random() < prob`, `randint(descarga)` (incluso cuando `p = 0` o `p = 1`).
  - Los acumuladores (`AcumuladorGlobal`) se combinan mediante suma asociativa y conmutativa.
- **Evidencia:** las 18 filas del CSV (9/9 idénticas por tamaño) y las pruebas automatizadas en `tests/test_parallel.py` y `tests/test_simulation.py` (`27/27 OK`).

### P4. ¿Cómo cambian tiempo, rendimiento, aceleramiento y eficiencia al variar $N$ y trabajadores?
- **Con $N = 10\,000$ (carga pequeña, ~0.14 s secuencial):**
  - El costo fijo de crear procesos bajo `spawn` (~70 ms para arrancar el intérprete hijo e importar módulos), serializar configuración (`pickle`) y coordinar colas representa una fracción alta del tiempo total.
  - Con `1` trabajador el tiempo empeora (`0.2143 s`, `S = 0.675×`) porque paga toda la sobrecarga sin paralelismo real.
  - Con `2` trabajadores apenas logra compensar el arranque (`0.1407 s`, `S = 1.029×`, `E = 51.4 %`).
- **Con $N = 100\,000$ (carga 10× mayor, ~1.37 s secuencial):**
  - El costo fijo de `spawn` y colas queda amortizado por el cómputo real.
  - Con `1` trabajador se acerca al secuencial (`1.3917 s`, `S = 0.985×`, `E = 98.5 %`), demostrando baja sobrecarga de colas/consolidación cuando se trabaja por lotes de 100 días.
  - Con `2` trabajadores el paralelismo real en CPU (libre del GIL) reduce el tiempo casi a la mitad (`0.7762 s`, rendimiento `128 831 d/s`, **`S = 1.766×`**, **`E = 88.3 %`**).
- **Rol de la GUI y el tamaño de ventana en vuelo:**
  - El proceso principal mantiene la GUI fluida mediante `root.after(...)` y actualizaciones moderadas (`50 ms`), manteniendo una ventana acotada de lotes en vuelo (`max(p*32, 64)`) para que los trabajadores nunca queden inactivos esperando al temporizador gráfico ni se sature la cola.

### P5. ¿Cómo se resuelven cancelación, errores y cierre? ¿Qué decisiones evitan bloqueos y resultados incompletos?
- **Cancelación cooperativa:** al pulsar *Detener*, el proceso principal deja de despachar lotes, activa `evento_cancelacion.set()`, vacía tareas pendientes no leídas y coloca mensajes `CentinelaFin` para despertar a cualquier worker en espera. Los workers consultan `evento_cancelacion.is_set()` **entre jornadas** dentro de `simular_lote()`, devuelven las jornadas completas acumuladas hasta ese punto, envían `MensajeSalidaTrabajador` y salen normalmente (sin `terminate()`). El estado queda como `cancelada` y `cumple_meta = None`.
- **Errores y salidas inesperadas:** las excepciones dentro de `ejecutar_trabajador()` se envían por `cola_resultados` como `MensajeErrorTrabajador` (con traceback) y salen con `sys.exit(1)`. Además, el principal inspecciona `proc.is_alive()` y `proc.exitcode != 0` para detectar cierres abruptos sin mensaje, deteniendo al resto de trabajadores y marcando estado `error` (nunca `completada`).
- **Prevención de bloqueos (deadlocks) y pérdidas:**
  - Nunca se usa `Queue.empty()` ni `Queue.qsize()` como criterio de fin; el fin se determina mediante confirmaciones `MensajeSalidaTrabajador`, estado `is_alive()` y conteo exacto de `lotes_recibidos` y `dias_completados` (detectando duplicados y faltantes).
  - Nunca se ejecuta un `join()` bloqueante antes de drenar `cola_resultados`: el drenaje ocurre continuamente durante el ciclo y de forma intercalada antes de `join()`, seguido de `close()` y `join_thread()` en las colas.
  - Los workers leen de `cola_tareas.get(timeout=0.05)` revisando el `Event`, impidiendo bloqueos indefinidos.
  - Al cerrar la ventana (`WM_DELETE_WINDOW`) con workers activos, `cerrar_recursos_activos()` cancela temporizadores y espera el cierre ordenado dejando **0 procesos vivos**.

### P6. ¿Qué responsabilidades asignaron a las clases y por qué? Alternativa considerada y justificación
- **Separación de responsabilidades elegida:**
  - **Dominio (`src/models.py`):** `Parada`, `RutaVehiculo`, `ConfiguracionCaso`, `AcumuladorRuta`, `ResultadoJornada`, `AcumuladorGlobal` — dataclasses inmutables (`frozen=True`) seguras y serializables para `spawn`.
  - **Configuración (`src/config.py`):** `cargar_configuracion` y `validar_configuracion` — aísla el parseo/validación del JSON.
  - **Simulación (`src/simulation.py`):** `SimuladorDistribucion` — lógica pura Monte Carlo reutilizada por secuencial y workers (más `simular_jornada_detallada` solo para inspección visual).
  - **Métricas (`src/metrics.py`):** `ResumenEjecucion`, `IndicadorRuta`, `MetricasRendimiento` — cálculos empresariales y de rendimiento sin división por cero.
  - **Coordinación (`src/parallel.py`):** `CoordinadorEjecucion` (ABC), `CoordinadorSecuencial`, `CoordinadorMultiproceso`, protocolo de mensajes tipados y función importable `ejecutar_trabajador`.
  - **Experimentos (`src/experiments.py`):** matriz de 18 corridas, exportación CSV e info de entorno.
  - **Presentación (`src/gui.py`, `src/icons.py`):** `AplicacionSimulacionGUI` — solo vive en el proceso principal y consume la interfaz común `CoordinadorEjecucion`.
- **Alternativa considerada y por qué se descartó:**
  - *Alternativa:* integrar la creación de procesos, las colas y el bucle de simulación directamente dentro de la clase de la GUI (o usar un único módulo monolítico con funciones globales y diccionarios sin tipar).
  - *Por qué se eligió el diseño actual:* desacoplar `SimuladorDistribucion` y `CoordinadorEjecucion` de Tkinter permite reutilizar exactamente la misma simulación en ambos modos, probar `multiprocessing`, cancelación y fallos de forma automatizada sin depender de la interfaz gráfica, y garantizar que ningún objeto de widget viaje por `spawn`.

---

## 5. Ideas clave para las conclusiones y gráficas recomendadas

- **Gráficas recomendadas para el PDF** (se pueden generar directamente con `matplotlib` leyendo `resultados/experimentos_18_corridas.csv`):
  1. **Barras agrupadas de tiempo promedio (s)** para `N = 10 000` y `N = 100 000` comparando Secuencial, Multiproceso (1) y Multiproceso (2) (con barras de mín/máx).
  2. **Aceleramiento ($S$) y Eficiencia ($E$)** al crecer $N$ de `10 000` a `100 000`, mostrando el punto de amortización del overhead de `spawn`.
  3. **Comparativa de puntualidad y participación en retrasos (`V1` vs `V2`)** para sustentar el diagnóstico operativo.
- **Puntos sólidos para las conclusiones:**
  1. Operativamente, el plan actual **no cumple la meta del 95 %** (`84.84 %`), siendo recomendable rebalancear paradas entre `V1` y `V2` (o adelantar la salida de `V2`) antes de agregar un tercer vehículo.
  2. Computacionalmente, el paralelismo con `multiprocessing` (`spawn`) en Python compensa su sobrecarga inicial a partir de cargas suficientemente grandes (`N = 100 000` → `1.77×`, `88.3 %` eficiencia con 2 procesos), mientras que en cargas pequeñas (`N = 10 000`) el arranque de procesos limita la ganancia.
  3. El uso de semillas por escenario (`semilla_base + id_dia`) y acumuladores por lote garantiza **equivalencia exacta** entre ejecución secuencial y paralela, con cancelación cooperativa y cierre limpio verificados.

---

## 6. Referencia de contribuciones por integrante (según historial del repositorio)

- **Rafael (`rafa2000-prog`):** estructura inicial del proyecto, modelos de dominio inmutables (`src/models.py`), carga y validación del JSON (`src/config.py`), simulación secuencial base e indicadores (`src/simulation.py`, `src/metrics.py`), pruebas unitarias base (`tests/test_config.py`, `tests/test_simulation.py`) y elaboración del informe técnico en PDF.
- **Sebastián Sinchi Naula (`elsebasdev1`):** cancelación cooperativa en simulación, trazado detallado por jornada y métricas de rendimiento ($S$, $E$), motor `multiprocessing` (`spawn`, `Process`, colas, `Event`, detección de errores y cierre limpio en `src/parallel.py`), módulo de experimentos y exportación CSV (`src/experiments.py`), interfaz gráfica Tkinter con recorrido visual e iconos (`src/gui.py`, `src/icons.py`, `main.py`), pruebas completas de validación (`tests/test_parallel.py`, `tests/test_experiments.py`, `tests/test_gui.py`), ejecución de las 18 corridas con GUI y documentación del repositorio (`README.md`, `requirements.txt`, capturas y guía de informe).

---

## 7. Referencias bibliográficas recomendadas (Material de consulta)

Puedes incluir y adaptar estas referencias (en formato APA 7 o IEEE según la plantilla del informe):

1. **Python Software Foundation.** (2026). *multiprocessing — Process-based parallelism* (Python 3.14 Documentation). https://docs.python.org/3/library/multiprocessing.html
2. **Python Software Foundation.** (2026). *random — Generate pseudo-random numbers* (Python 3.14 Documentation). https://docs.python.org/3/library/random.html
3. **Python Software Foundation.** (2026). *time — Time access and conversions (`time.perf_counter`)* (Python 3.14 Documentation). https://docs.python.org/3/library/time.html
4. **Python Software Foundation.** (2026). *tkinter — Python interface to Tcl/Tk* y *tkinter.ttk — Tk themed widgets* (Python 3.14 Documentation). https://docs.python.org/3/library/tkinter.html
5. **Pacheco, P., & Malensek, M.** (2022). *An Introduction to Parallel Programming* (2nd ed.). Morgan Kaufmann. *(Fundamentos de speedup $S = T_s / T_p$, eficiencia $E = S / p$, sobrecarga de comunicación y escalabilidad).*
6. **Law, A. M.** (2015). *Simulation Modeling and Analysis* (5th ed.). McGraw-Hill Education. *(Metodología de simulación Monte Carlo, semillas independientes y análisis de reproducibilidad).*
7. **Amdahl, G. M.** (1967). Validity of the single processor approach to achieving large scale computing capabilities. *Proceedings of the AFIPS Spring Joint Computer Conference*, 483–485. https://doi.org/10.1145/1465482.1465560 *(Referencia clásica sobre límites del aceleramiento por fracción secuencial y sobrecarga).*

