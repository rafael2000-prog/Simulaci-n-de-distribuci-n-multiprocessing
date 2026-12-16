"""Cargador ligero de iconos PNG estilo Lucide usando tk.PhotoImage."""

from __future__ import annotations

import tkinter as tk
from pathlib import Path


RUTA_ICONOS = Path(__file__).resolve().parent / "assets" / "icons"


class GestorIconos:
    """Mantiene en memoria las instancias PhotoImage para los widgets Tkinter."""

    def __init__(self, master: tk.Misc, directorio: Path = RUTA_ICONOS) -> None:
        self._master = master
        self._directorio = directorio
        self._cache: dict[str, tk.PhotoImage] = {}

    def obtener(self, nombre: str) -> tk.PhotoImage | None:
        """Devuelve un PhotoImage por nombre base (sin extensión .png)."""
        if nombre in self._cache:
            return self._cache[nombre]
        ruta = self._directorio / f"{nombre}.png"
        if not ruta.exists():
            return None
        try:
            imagen = tk.PhotoImage(master=self._master, file=str(ruta))
        except tk.TclError:
            return None
        self._cache[nombre] = imagen
        return imagen
