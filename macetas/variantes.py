"""Espacio de variantes, filtrado rápido (FFD), refinamiento CP-SAT y puntaje."""
from __future__ import annotations

import itertools
import math
from dataclasses import dataclass, field

from . import corte
from .estructura import verificar
from .modelo import Variante, construir


@dataclass
class Resultado:
    variante: Variante
    maceta: object
    plan: dict                 # {seccion: [Barra]}
    metricas: dict             # costo, desperdicio_pct, ...
    estructura: dict
    desvio: dict               # mm por eje y normalizado
    metodo: str = "FFD"
    info_solver: dict = field(default_factory=dict)
    puntaje: float = math.inf
    pareto: bool = False


def piezas_por_seccion(maceta, n_macetas):
    g: dict = {}
    for k in range(1, n_macetas + 1):
        for p in maceta.piezas:
            g.setdefault(p.seccion, []).append((f"M{k}-{p.id}", p.largo))
    return g


def _puntos_quiebre(cat, cfg, eje):
    """Largos/anchos exteriores para los que algún tipo de pieza encaja justo m veces
    en un largo comercial: m*l + (m-1)*kerf + 2*despunte = Ls."""
    kerf, desp = cfg["kerf"], cfg["despunte"]
    obj, tol = cfg["objetivo"][eje], cfg["tolerancias"][eje]
    esp = {s.espesor for s in cat.tablas}
    lados = {s.ancho for s in cat.listones}
    offsets = {0}
    for t in esp:
        offsets.add(2 * t)                      # pared que no cubre / interior
        for a in lados:
            offsets.add(2 * t + 2 * a)          # travesaño entre postes
    largos = {l for s in cat.secciones.values() for l in s.largos}
    out = set()
    for Ls in largos:
        for m in range(1, 12):
            l = (Ls - 2 * desp - (m - 1) * kerf) // m
            for off in offsets:
                X = l + off
                if obj - tol <= X <= obj + tol:
                    out.add(int(X))
    return out


def grilla(cfg, cat, eje):
    obj, tol = cfg["objetivo"][eje], cfg["tolerancias"][eje]
    paso = cfg["variantes"]["paso_grilla"]
    g = set(range(obj - tol, obj + tol + 1, paso))
    return sorted(g | _puntos_quiebre(cat, cfg, eje))


def enumerar(cfg, cat):
    vcfg = cfg["variantes"]
    H0, tolH = cfg["objetivo"]["alto"], cfg["tolerancias"]["alto"]
    paredes = [(s.nombre, n) for s in cat.tablas for n in vcfg["n_tablas_pared"]
               if abs(n * s.ancho - H0) <= tolH]
    Ls, Ws = grilla(cfg, cat, "largo"), grilla(cfg, cat, "ancho")
    for (sp, n), esq, sb, ori, sl, pi in itertools.product(
            paredes, vcfg["esquinas"], [s.nombre for s in cat.tablas], vcfg["orientaciones_base"],
            [s.nombre for s in cat.listones], vcfg["postes_intermedios"]):
        for L in Ls:
            for W in Ws:
                yield Variante(L, W, sp, n, esq, sb, ori, sl, int(pi))


def desvio(m, cfg):
    d = {}
    tot = 0.0
    for eje in ("largo", "ancho", "alto"):
        dd = m.medidas[eje] - cfg["objetivo"][eje]
        d[eje] = dd
        tot += abs(dd) / cfg["tolerancias"][eje]
    d["mm"] = sum(abs(d[e]) for e in ("largo", "ancho", "alto"))
    d["norm"] = tot / 3
    return d


def dentro_tolerancia(m, cfg):
    return all(abs(m.medidas[e] - cfg["objetivo"][e]) <= cfg["tolerancias"][e] for e in ("largo", "ancho", "alto"))


def evaluar(v, cfg, cat, metodo="FFD"):
    m = construir(v, cat, cfg)
    if m is None or not dentro_tolerancia(m, cfg):
        return None
    kerf, desp = cfg["kerf"], cfg["despunte"]
    cc = cfg["cortes"]["costo_por_corte"]
    plan = {}
    for sec, items in piezas_por_seccion(m, cfg["n_macetas"]).items():
        b = corte.ffd(sec, items, cat, kerf, desp)
        if b is None:
            return None
        plan[sec] = b
    met = corte.resumen_plan(plan, cat, kerf, desp, cc)
    return Resultado(v, m, plan, met, verificar(m, cfg), desvio(m, cfg))


def refinar(r: Resultado, cfg, cat):
    kerf, desp = cfg["kerf"], cfg["despunte"]
    oc = cfg["optimizacion"]
    cc = cfg["cortes"]
    plan, infos = {}, {}
    items_sec = piezas_por_seccion(r.maceta, cfg["n_macetas"])
    for sec, items in items_sec.items():
        b, info = corte.cpsat(sec, items, cat, kerf, desp, cc["costo_por_corte"], cc["minimizar_cortes"],
                              oc["timeout_s"], oc.get("workers", 8), inicial=r.plan[sec])
        plan[sec] = b
        infos[sec] = info
    r.plan = plan
    r.metricas = corte.resumen_plan(plan, cat, kerf, desp, cc["costo_por_corte"])
    r.metodo = "CP-SAT"
    r.info_solver = infos
    return r


def puntuar(resultados, cfg):
    w = cfg["pesos"]
    if not resultados:
        return
    def mm(key):
        vals = [key(r) for r in resultados]
        lo, hi = min(vals), max(vals)
        return lambda x: 0.0 if hi - lo < 1e-12 else (x - lo) / (hi - lo)
    nd = mm(lambda r: r.desvio["norm"])
    nc = mm(lambda r: r.metricas["costo"])
    nw = mm(lambda r: r.metricas["desperdicio_pct"])
    for r in resultados:
        r.puntaje = (w["desvio"] * nd(r.desvio["norm"]) + w["costo"] * nc(r.metricas["costo"])
                     + w["desperdicio"] * nw(r.metricas["desperdicio_pct"])
                     + (0 if r.estructura["ok"] else w.get("penalizacion_advertencia", 0)))


def marcar_pareto(resultados):
    """Frente de Pareto costo vs. desvío (mm totales), ambos a minimizar."""
    pts = sorted(resultados, key=lambda r: (r.metricas["costo"], r.desvio["mm"]))
    best = math.inf
    for r in resultados:
        r.pareto = False
    for r in pts:
        if r.desvio["mm"] < best - 1e-9:
            r.pareto = True
            best = r.desvio["mm"]
    return [r for r in pts if r.pareto]


def seleccionar_top(resultados, k):
    """Top-k por puntaje con a lo sumo una variante por configuración constructiva
    (evita que el top-k sean la misma maceta con ±5 mm)."""
    vistos, top = set(), []
    for r in sorted(resultados, key=lambda r: r.puntaje):
        c = r.variante.clave_config()
        if c in vistos:
            continue
        vistos.add(c)
        top.append(r)
        if len(top) >= k:
            break
    return top
