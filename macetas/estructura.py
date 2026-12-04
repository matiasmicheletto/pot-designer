"""Verificación estructural orientativa (no es un cálculo de diseño).

Supuestos:
- Tierra húmeda de densidad rho (por defecto 1200 kg/m³), g = 9,81 m/s².
- Madera con E (por defecto 9 GPa), sin reducción por humedad ni fluencia lenta.
- Tablas de base: vigas simplemente apoyadas con carga uniforme q = rho·g·h·b.
- Paredes: cada tabla horizontal trabaja como viga independiente simplemente apoyada
  entre postes (no se cuenta colaboración entre tablas), cargada con la resultante de
  la presión hidrostática triangular que le corresponde a su franja de altura.
  Para la flecha se usa la fórmula de carga uniforme equivalente.
- Límite de flecha: L/200.
"""
from __future__ import annotations

G = 9.81


def _E(cfg):
    return cfg["estructura"]["modulo_elastico_mpa"] * 1e6


def _lim(cfg):
    return cfg["estructura"]["limite_flecha"]


def flecha_uniforme(w_n_m, luz_m, b_m, t_m, E):
    I = b_m * t_m ** 3 / 12.0
    return 5 * w_n_m * luz_m ** 4 / (384 * E * I)


def flecha_base(luz_mm, ancho_tabla_mm, esp_mm, prof_mm, cfg):
    rho = cfg["estructura"]["densidad_tierra"]
    q = rho * G * prof_mm / 1000.0  # Pa
    w = q * ancho_tabla_mm / 1000.0
    d = flecha_uniforme(w, luz_mm / 1000, ancho_tabla_mm / 1000, esp_mm / 1000, _E(cfg)) * 1000
    lim = luz_mm / _lim(cfg)
    return dict(luz=luz_mm, carga=w, flecha=d, limite=lim, ok=d <= lim)


def flecha_pared(luz_mm, n_tablas, ancho_tabla_mm, esp_mm, alto_mm, z_tierra_mm, cfg):
    """Devuelve la tabla más exigida. z medido desde el borde inferior de la pared;
    la tierra ocupa desde z_tierra (cara superior de la base) hasta alto_mm."""
    rho = cfg["estructura"]["densidad_tierra"]
    H = alto_mm / 1000
    zs = z_tierra_mm / 1000
    peor = None
    for i in range(n_tablas):
        lo = max(i * ancho_tabla_mm / 1000, zs)
        hi = (i + 1) * ancho_tabla_mm / 1000
        if hi <= lo:
            w = 0.0
        else:  # integral de rho g (H - z) dz entre lo y hi
            w = rho * G * ((H * hi - hi ** 2 / 2) - (H * lo - lo ** 2 / 2))
        d = flecha_uniforme(w, luz_mm / 1000, ancho_tabla_mm / 1000, esp_mm / 1000, _E(cfg)) * 1000
        r = dict(tabla=i + 1, luz=luz_mm, carga=w, flecha=d, limite=luz_mm / _lim(cfg))
        if peor is None or d > peor["flecha"]:
            peor = r
    peor["ok"] = peor["flecha"] <= peor["limite"]
    return peor


def verificar(m, cfg):
    md = m.medidas
    v = m.variante
    base = flecha_base(md["luz_base"], md["ancho_tabla_base"], md["espesor_base"], md["profundidad_tierra"], cfg)
    pared = flecha_pared(md["luz_pared"], v.n_tablas, md["ancho_tabla_pared"], md["espesor_pared"],
                         md["alto"], md["lado_liston"] + md["espesor_base"], cfg)
    return dict(base=base, pared=pared, ok=base["ok"] and pared["ok"])
