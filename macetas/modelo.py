"""Modelo constructivo: cada pieza es un prisma alineado a los ejes.

Ejes: x = largo de la maceta, y = ancho, z = altura (z = 0 es el piso).
La lista de piezas es la única fuente de verdad para geometría, despiece y renders.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from .catalogo import Catalogo

CODIGOS = {
    "Tabla pared larga": "PL",
    "Tabla pared corta": "PC",
    "Poste esquina": "PE",
    "Poste intermedio": "PI",
    "Travesaño largo": "TL",
    "Travesaño cabecera": "TC",
    "Travesaño transversal": "TT",
    "Tabla base": "B",
}


@dataclass(frozen=True)
class Variante:
    largo: int            # exterior objetivo elegido (mm)
    ancho: int
    sec_pared: str
    n_tablas: int
    esquina: str          # "a": largas cubren los cantos de las cortas; "b": al revés
    sec_base: str
    orient_base: str      # "transversal" | "longitudinal"
    sec_liston: str
    postes_int: int       # 0 o 1 por pared larga

    def clave_config(self):
        return (self.sec_pared, self.n_tablas, self.esquina, self.sec_base,
                self.orient_base, self.sec_liston, self.postes_int)

    def descripcion(self) -> str:
        return (f"Pared {self.n_tablas}×{self.sec_pared}, esquina {self.esquina}, "
                f"base {self.sec_base} {self.orient_base[:5]}., listón {self.sec_liston}, "
                f"{'con' if self.postes_int else 'sin'} poste int.")


@dataclass
class Rebaje:
    descripcion: str
    caja: tuple           # (x0, y0, z0, x1, y1, z1) volumen que se quita


@dataclass
class Pieza:
    id: str
    nombre: str           # tipo genérico (clave de CODIGOS)
    rol: str              # pared | base | poste | travesano
    seccion: str
    largo: int
    caja: tuple           # (x0, y0, z0, x1, y1, z1)
    rebajes: list = field(default_factory=list)

    @property
    def codigo(self):
        return CODIGOS[self.nombre]


@dataclass
class Maceta:
    variante: Variante
    piezas: list
    medidas: dict         # salidas derivadas
    base: dict            # k, s, e, n_travesanos


def plan_base(cobertura: float, w: float, smin: float, smax: float):
    """Elige k tablas y separación s para cubrir 'cobertura' mm.

    Separaciones internas s en [smin, smax]; las juntas contra las paredes (e) quedan
    entre 0 y s. Se prefiere el menor k (menos material) y juntas uniformes.
    Devuelve (k, s, e) o None si no hay solución sin aserrar tablas a lo ancho.
    """
    for k in range(1, 60):
        g = cobertura - k * w
        if g < 0:
            return None
        if k == 1:
            if g / 2 <= smax:
                return 1, 0.0, g / 2
            continue
        lo = max(smin, g / (k + 1))
        hi = min(smax, g / (k - 1))
        if lo <= hi + 1e-9:
            s = lo
            e = (g - (k - 1) * s) / 2
            return k, s, e
    return None


def _ovl(a0, a1, b0, b1):
    return max(0.0, min(a1, b1) - max(a0, b0))


def construir(v: Variante, cat: Catalogo, cfg: dict) -> Maceta | None:
    sp = cat.secciones[v.sec_pared]
    sb = cat.secciones[v.sec_base]
    sl = cat.secciones[v.sec_liston]
    t, wp = sp.espesor, sp.ancho
    tb, wb = sb.espesor, sb.ancho
    a = sl.ancho  # listones cuadrados: se usa el lado mayor como "a"
    ae = sl.espesor
    E = int(cfg["elevacion"])
    r = int(cfg.get("retiro_superior", 0))
    L, W = int(v.largo), int(v.ancho)
    H = v.n_tablas * wp
    Li, Wi = L - 2 * t, W - 2 * t
    smin = cfg["variantes"]["separacion_base_min"]
    smax = cfg["variantes"]["separacion_base_max"]
    if Wi - 2 * a < 50 or H + E - r <= E:
        return None

    piezas: list[Pieza] = []
    cnt: dict = {}

    def add(nombre, rol, sec, largo, caja):
        c = CODIGOS[nombre]
        cnt[c] = cnt.get(c, 0) + 1
        p = Pieza(f"{c}{cnt[c]}", nombre, rol, sec, int(round(largo)), tuple(float(x) for x in caja))
        piezas.append(p)
        return p

    # --- Paredes -----------------------------------------------------------
    for i in range(v.n_tablas):
        z0, z1 = E + i * wp, E + (i + 1) * wp
        if v.esquina == "a":
            for y0 in (0, W - t):
                add("Tabla pared larga", "pared", v.sec_pared, L, (0, y0, z0, L, y0 + t, z1))
            for x0 in (0, L - t):
                add("Tabla pared corta", "pared", v.sec_pared, W - 2 * t, (x0, t, z0, x0 + t, W - t, z1))
        else:
            for y0 in (0, W - t):
                add("Tabla pared larga", "pared", v.sec_pared, L - 2 * t, (t, y0, z0, L - t, y0 + t, z1))
            for x0 in (0, L - t):
                add("Tabla pared corta", "pared", v.sec_pared, W, (x0, 0, z0, x0 + t, W, z1))

    # --- Postes (con patas) ----------------------------------------------------
    zp = E + H - r
    postes = []
    for x0 in (t, L - t - a):
        for y0 in (t, W - t - a):
            postes.append(add("Poste esquina", "poste", v.sec_liston, zp, (x0, y0, 0, x0 + a, y0 + a, zp)))
    xm0, xm1 = L / 2 - a / 2, L / 2 + a / 2
    if v.postes_int:
        for y0 in (t, W - t - a):
            postes.append(add("Poste intermedio", "poste", v.sec_liston, zp, (xm0, y0, 0, xm1, y0 + a, zp)))

    # --- Travesaños sobre paredes largas (al ras del borde inferior) -------------
    zt0, zt1 = E, E + a
    tramos = [(t + a, xm0), (xm1, L - t - a)] if v.postes_int else [(t + a, L - t - a)]
    for x0, x1 in tramos:
        for y0 in (t, W - t - a):
            add("Travesaño largo", "travesano", v.sec_liston, x1 - x0, (x0, y0, zt0, x1, y0 + a, zt1))

    # --- Base -------------------------------------------------------------------
    zb0, zb1 = zt1, zt1 + tb
    n_tt = 0
    if v.orient_base == "transversal":
        pb = plan_base(Li, wb, smin, smax)
        if pb is None:
            return None
        k, s, e = pb
        luz_base = Wi - a
        for i in range(k):
            x0 = t + e + i * (wb + s)
            add("Tabla base", "base", v.sec_base, Wi, (x0, t, zb0, x0 + wb, W - t, zb1))
    else:
        pb = plan_base(Wi, wb, smin, smax)
        if pb is None:
            return None
        k, s, e = pb
        # Travesaños de cabecera junto a las paredes cortas, entre postes de esquina.
        for x0 in (t, L - t - a):
            add("Travesaño cabecera", "travesano", v.sec_liston, Wi - 2 * a, (x0, t + a, zt0, x0 + a, W - t - a, zt1))
        # Travesaños transversales intermedios: el mínimo que cumple la flecha (>= 1).
        n_tt = _n_travesanos(Li, k, wb, tb, H - a - tb, cfg)
        luz_base = Li / (n_tt + 1)
        for j in range(1, n_tt + 1):
            c = t + j * Li / (n_tt + 1)
            add("Travesaño transversal", "travesano", v.sec_liston, Wi - 2 * a, (c - a / 2, t + a, zt0, c + a / 2, W - t - a, zt1))
        for i in range(k):
            y0 = t + e + i * (wb + s)
            add("Tabla base", "base", v.sec_base, Li, (t, y0, zb0, L - t, y0 + wb, zb1))

    # Rebajes de las tablas de base que chocan con postes (operación, no agrega material).
    for p in piezas:
        if p.rol != "base":
            continue
        for q in postes:
            bx = _ovl(p.caja[0], p.caja[3], q.caja[0], q.caja[3])
            by = _ovl(p.caja[1], p.caja[4], q.caja[1], q.caja[4])
            if bx > 1e-6 and by > 1e-6:
                x0, x1 = max(p.caja[0], q.caja[0]), min(p.caja[3], q.caja[3])
                y0, y1 = max(p.caja[1], q.caja[1]), min(p.caja[4], q.caja[4])
                p.rebajes.append(Rebaje(
                    f"{bx:.0f}×{by:.0f} mm para {q.id}", (x0, y0, p.caja[2], x1, y1, p.caja[5])))

    prof = H - a - tb
    if prof <= 0:
        return None
    n_post = 4 + 2 * v.postes_int
    vol = (Li * Wi - n_post * a * a) * prof / 1e6
    medidas = dict(
        largo=L, ancho=W, alto=H,
        largo_int=Li, ancho_int=Wi,
        profundidad_tierra=prof, volumen_litros=vol,
        altura_total=E + H, elevacion=E,
        luz_base=luz_base,
        luz_pared=(Li - a) / (2 if v.postes_int else 1),
        lado_liston=a, espesor_pared=t, ancho_tabla_pared=wp, espesor_base=tb, ancho_tabla_base=wb,
    )
    return Maceta(v, piezas, medidas, dict(k=k, s=s, e=e, n_travesanos=n_tt))


def _n_travesanos(Li, k, wb, tb, prof, cfg):
    from .estructura import flecha_base
    for n in range(1, 10):
        if flecha_base(Li / (n + 1), wb, tb, prof, cfg)["ok"]:
            return n
    return 9


def bbox(piezas, roles=None):
    cs = [p.caja for p in piezas if roles is None or p.rol in roles]
    return (min(c[0] for c in cs), min(c[1] for c in cs), min(c[2] for c in cs),
            max(c[3] for c in cs), max(c[4] for c in cs), max(c[5] for c in cs))


def despiece(m: Maceta):
    """Agrupa piezas por (nombre, sección, largo). Devuelve lista de dicts por maceta."""
    g: dict = {}
    for p in m.piezas:
        key = (p.nombre, p.seccion, p.largo)
        d = g.setdefault(key, dict(nombre=p.nombre, codigo=p.codigo, seccion=p.seccion, largo=p.largo,
                                    cantidad=0, ids=[], rebajes=0))
        d["cantidad"] += 1
        d["ids"].append(p.id)
        d["rebajes"] += len(p.rebajes)
    orden = list(CODIGOS)
    return sorted(g.values(), key=lambda d: (orden.index(d["nombre"]), -d["largo"]))
