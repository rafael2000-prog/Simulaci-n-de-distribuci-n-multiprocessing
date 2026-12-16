"""Punto de entrada principal de la aplicación de simulación urbana."""

from __future__ import annotations

import argparse
import multiprocessing
from pathlib import Path

from src.gui import lanzar_aplicacion


def main() -> None:
    """Parsea argumentos opcionales y lanza la interfaz gráfica en el proceso principal."""
    parser = argparse.ArgumentParser(
        description="Simulación de distribución urbana mediante multiprocessing (GUI)."
    )
    parser.add_argument(
        "--json",
        type=Path,
        default=Path(__file__).resolve().parent / "caso_distribucion.json",
        help="Ruta al archivo JSON con la configuración del caso de distribución.",
    )
    args = parser.parse_args()
    lanzar_aplicacion(ruta_json=args.json)


if __name__ == "__main__":
    multiprocessing.freeze_support()
    main()
