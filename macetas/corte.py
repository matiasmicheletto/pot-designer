"""Plan de corte 1D: first-fit decreasing (rápido) y cutting stock exacto con CP-SAT.

Regla de capacidad de una barra comprada de largo Ls con m piezas:
    sum(largos) + (m - 1) * kerf + 2 * despunte <= Ls
El despunte de cada extremo incluye el kerf de su propio corte de escuadrado.
Cortes que hace la maderera por barra: 1 (escuadrado) + m (uno por pieza).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache

from ortools.sat.python import cp_model


@dataclass
class Barra:
    seccion: str
    largo: int                       # largo comercial comprado
    piezas: list = field(default_factory=list)  # [(id, largo)] en orden de corte
    costo: float = 0.0

    def usado(self, kerf, desp):
        m = len(self.piezas)
        return sum(l for _, l in self.piezas) + max(0, m - 1) * kerf + 2 * desp

    def sobrante(self, kerf, desp):
        return self.largo - self.usado(kerf, desp)

    @property
    def n_cortes(self):
        return 1 + len(self.piezas)


def _cabe(contenido, n, largo, stock, kerf, desp):
    return contenido + largo + n * kerf + 2 * desp <= stock


@lru_cache(maxsize=200_000)
def ffd_largos(largos: tuple, stocks: tuple, kerf: int, desp: int, precios: tuple):
    """FFD sobre largos (tupla ordenada desc). Prueba: cada largo comercial solo y
    'el mayor y después achicar cada barra al menor largo que la contenga'.
    Devuelve (costo, [(stock, [largos...]), ...]) o None si alguna pieza no entra."""
    if not largos:
        return 0.0, []
    precio = dict(zip(stocks, precios))
    mejor = None
    for modo in list(stocks) + ["achicar"]:
        st = max(stocks) if modo == "achicar" else modo
        if largos[0] + 2 * desp > st:
            continue
        bins = []  # [suma, lista]
        for l in largos:
            for b in bins:
                if _cabe(b[0], len(b[1]), l, st, kerf, desp):
                    b[0] += l
                    b[1].append(l)
                    break
            else:
                bins.append([l, [l]])
        res = []
        for s, lst in bins:
            need = s + (len(lst) - 1) * kerf + 2 * desp
            ls = min(x for x in stocks if x >= need) if modo == "achicar" else st
            res.append((ls, lst))
        costo = sum(precio[ls] for ls, _ in res)
        if mejor is None or costo < mejor[0] - 1e-9:
            mejor = (costo, res)
    return mejor


def _asignar_ids(seccion, bins, items, cat):
    """bins: [(stock, [largos])]; items: [(id, largo)]. Asigna ids concretos."""
    pool: dict = {}
    for pid, l in sorted(items):
        pool.setdefault(l, []).append(pid)
    barras = []
    for ls, lst in bins:
        b = Barra(seccion, ls, [], cat.costo_barra(seccion, ls))
        for l in sorted(lst, reverse=True):
            b.piezas.append((pool[l].pop(0), l))
        barras.append(b)
    barras.sort(key=lambda b: (-b.largo, -sum(l for _, l in b.piezas)))
    return barras


def ffd(seccion, items, cat, kerf, desp):
    s = cat.secciones[seccion]
    largos = tuple(sorted((l for _, l in items), reverse=True))
    precios = tuple(cat.costo_barra(seccion, x) for x in s.largos)
    r = ffd_largos(largos, s.largos, kerf, desp, precios)
    if r is None:
        return None
    return _asignar_ids(seccion, r[1], items, cat)


def cpsat(seccion, items, cat, kerf, desp, costo_corte=0.0, minimizar_cortes=False,
          timeout=5.0, workers=8, inicial=None):
    """Cutting stock exacto (formulación por asignación agregada por tipo de pieza).

    Objetivo lexicográfico: costo (+ costo de cortes) > [n° de cortes] > largo total comprado
    (equivale a minimizar el desperdicio). Se acota con la solución inicial (FFD) para que
    nunca sea peor. Devuelve (barras, info)."""
    s = cat.secciones[seccion]
    if inicial is None:
        inicial = ffd(seccion, items, cat, kerf, desp)
    if inicial is None:
        return None, dict(estado="INFACTIBLE")
    tipos: dict = {}
    for _, l in items:
        tipos[l] = tipos.get(l, 0) + 1
    T = sorted(tipos, reverse=True)
    nb = len(inicial)
    bins = [(ls, j) for ls in s.largos for j in range(nb)]

    m = cp_model.CpModel()
    y = [m.NewBoolVar(f"y{b}") for b in range(len(bins))]
    x = {}
    for b, (ls, _) in enumerate(bins):
        cap = ls - 2 * desp + kerf
        expr = []
        for t in T:
            ub = min(tipos[t], max(0, cap // (t + kerf)))
            if ub <= 0:
                continue
            x[t, b] = m.NewIntVar(0, ub, f"x{t}_{b}")
            expr.append((t + kerf) * x[t, b])
        if expr:
            m.Add(sum(expr) <= cap * y[b])
            m.Add(sum(x[t, b] for t in T if (t, b) in x) >= y[b])  # barra comprada => usada
        else:
            m.Add(y[b] == 0)
    for t in T:
        m.Add(sum(x[t, b] for b in range(len(bins)) if (t, b) in x) == tipos[t])
    for b in range(1, len(bins)):  # simetría
        if bins[b][0] == bins[b - 1][0]:
            m.Add(y[b] <= y[b - 1])

    precio = {ls: cat.costo_barra(seccion, ls) for ls in s.largos}
    ESC = 100  # centavos (o cm3/10 si es volumen)
    c_int = {ls: int(round((precio[ls] + costo_corte) * ESC)) for ls in s.largos}
    largo_total = sum(ls * y[b] for b, (ls, _) in enumerate(bins))
    max_largo = max(s.largos) * len(bins) + 1
    n_bar = sum(y)
    costo = sum(c_int[ls] * y[b] for b, (ls, _) in enumerate(bins))
    if minimizar_cortes:
        W2 = max_largo
        W1 = W2 * (len(bins) + 1)
        obj = W1 * costo + W2 * n_bar + largo_total
    else:
        W1 = max_largo
        obj = W1 * costo + largo_total

    def valor(barras):
        c = sum(c_int[b.largo] for b in barras)
        lt = sum(b.largo for b in barras)
        return (W1 * c + (W2 * len(barras) if minimizar_cortes else 0) + lt)

    v_ini = valor(inicial)
    m.Add(obj <= v_ini)
    m.Minimize(obj)

    # Hint con la solución FFD
    uso = {ls: 0 for ls in s.largos}
    hint_y = [0] * len(bins)
    hint_x = {}
    for bar in inicial:
        b = bins.index((bar.largo, uso[bar.largo]))
        uso[bar.largo] += 1
        hint_y[b] = 1
        for _, l in bar.piezas:
            hint_x[l, b] = hint_x.get((l, b), 0) + 1
    for b in range(len(bins)):
        m.AddHint(y[b], hint_y[b])
    for (t, b), var in x.items():
        m.AddHint(var, hint_x.get((t, b), 0))

    sol = cp_model.CpSolver()
    sol.parameters.max_time_in_seconds = float(timeout)
    sol.parameters.num_workers = int(workers)
    st = sol.Solve(m)
    nombre = sol.StatusName(st)
    if st not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return inicial, dict(estado=f"{nombre} (se usa FFD)", gap=None, metodo="FFD")
    res = []
    for b, (ls, _) in enumerate(bins):
        if sol.Value(y[b]):
            lst = []
            for t in T:
                if (t, b) in x:
                    lst += [t] * sol.Value(x[t, b])
            res.append((ls, lst))
    barras = _asignar_ids(seccion, res, items, cat)
    best = sol.ObjectiveValue()
    bound = sol.BestObjectiveBound()
    # brecha sobre el término de costo (el principal)
    c_best = best // W1
    c_bound = bound // W1
    gap = 0.0 if st == cp_model.OPTIMAL else (max(0.0, (c_best - c_bound) / c_best) if c_best else 0.0)
    return barras, dict(estado=nombre, gap=gap, metodo="CP-SAT", tiempo=sol.WallTime())


def resumen_plan(barras_por_sec: dict, cat, kerf, desp, costo_corte=0.0):
    """Métricas agregadas de un plan {seccion: [Barra]}."""
    costo = 0.0
    vol_comp = vol_piezas = 0.0
    n_cortes = 0
    compras: dict = {}
    for sec, barras in barras_por_sec.items():
        a = cat.secciones[sec].area_mm2
        for b in barras:
            costo += b.costo + costo_corte * b.n_cortes
            n_cortes += b.n_cortes
            vol_comp += a * b.largo
            vol_piezas += a * sum(l for _, l in b.piezas)
            compras[(sec, b.largo)] = compras.get((sec, b.largo), 0) + 1
    desp_pct = 100 * (1 - vol_piezas / vol_comp) if vol_comp else 0.0
    return dict(costo=costo, desperdicio_pct=desp_pct, vol_comprado_dm3=vol_comp / 1e6,
                n_cortes=n_cortes, compras=compras, n_barras=sum(compras.values()))
