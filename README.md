# Simulación de distribución urbana mediante multiprocessing

Aplicación orientada a objetos en Python para estimar el cumplimiento y costo de una operación de distribución urbana en Cuenca mediante simulación Monte Carlo.

## Estructura del proyecto

- `caso_distribucion.json`: datos base de rutas, horarios, costos y parámetros iniciales.
- `src/`: módulos de configuración, dominio, simulación secuencial y métricas.
- `tests/`: pruebas unitarias y de validación.

## Requisitos

- Python 3.10 o superior (biblioteca estándar).

## Ejecución de pruebas

```bash
python -m unittest discover -s tests -v
```
