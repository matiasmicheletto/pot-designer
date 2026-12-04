"""Catálogo de tablas y listones comerciales y cálculo de precios."""
from __future__ import annotations

import csv
import io
from dataclasses import dataclass
from pathlib import Path

MM_POR_PIE = 304.8


@dataclass(frozen=True)
class Seccion:
    tipo: str              # "tabla" | "liston"
    nombre: str            # nominal, ej. "1x6"
    espesor: int           # mm reales
    ancho: int             # mm reales
    largos: tuple          # largos comerciales en mm
    precio_modo: str       # "unidad" | "pie2" | "metro"
    precio: float | None   # None si no hay precio cargado

    @property
    def nominal_pulgadas(self) -> tuple[float, float]:
        a, b = self.nombre.lower().split("x")
        return float(a), float(b)

    @property
    def area_mm2(self) -> float:
        return float(self.espesor * self.ancho)

    def pie2(self, largo_mm: float) -> float:
        """Pies cuadrados nominales de una pieza: esp" x ancho" / 12 x largo (pies)."""
        e, a = self.nominal_pulgadas
        return e * a / 12.0 * (largo_mm / MM_POR_PIE)

    def volumen_dm3(self, largo_mm: float) -> float:
        return self.area_mm2 * largo_mm / 1e6

    def precio_pieza(self, largo_mm: float) -> float | None:
        if self.precio is None:
            return None
        if self.precio_modo == "unidad":
            return self.precio
        if self.precio_modo == "pie2":
            return self.precio * self.pie2(largo_mm)
        if self.precio_modo == "metro":
            return self.precio * largo_mm / 1000.0
        raise ValueError(f"precio_modo desconocido: {self.precio_modo}")


@dataclass
class Catalogo:
    secciones: dict
    es_ejemplo: bool
    comentarios: list
    ruta: str

    @property
    def tablas(self):
        return [s for s in self.secciones.values() if s.tipo == "tabla"]

    @property
    def listones(self):
        return [s for s in self.secciones.values() if s.tipo == "liston"]

    @property
    def con_precio(self) -> bool:
        """True solo si todas las secciones tienen precio. Si falta alguno se optimiza por volumen."""
        return all(s.precio is not None for s in self.secciones.values())

    def costo_barra(self, nombre: str, largo_mm: float) -> float:
        """Costo de una barra comprada: en $ si hay precios, o en dm3 de madera si no."""
        s = self.secciones[nombre]
        if self.con_precio:
            return s.precio_pieza(largo_mm)
        return s.volumen_dm3(largo_mm)

    @property
    def unidad_costo(self) -> str:
        return "$" if self.con_precio else "dm³"


def cargar_catalogo(ruta: str | Path) -> Catalogo:
    ruta = Path(ruta)
    texto = ruta.read_text(encoding="utf-8")
    comentarios = [l.lstrip("#").strip() for l in texto.splitlines() if l.strip().startswith("#")]
    filas = [l for l in texto.splitlines() if l.strip() and not l.strip().startswith("#")]
    secciones = {}
    for r in csv.DictReader(io.StringIO("\n".join(filas))):
        precio = (r.get("precio") or "").strip()
        s = Seccion(
            tipo=r["tipo"].strip().lower(),
            nombre=r["nombre_nominal"].strip(),
            espesor=int(float(r["espesor_real_mm"])),
            ancho=int(float(r["ancho_real_mm"])),
            largos=tuple(sorted(int(float(x)) for x in r["largos_mm"].split(";") if x.strip())),
            precio_modo=r["precio_modo"].strip().lower(),
            precio=float(precio) if precio else None,
        )
        if s.tipo not in ("tabla", "liston"):
            raise ValueError(f"tipo inválido en catálogo: {s.tipo}")
        secciones[s.nombre] = s
    es_ejemplo = any("EJEMPLO" in c.upper() for c in comentarios)
    return Catalogo(secciones, es_ejemplo, comentarios, str(ruta))
