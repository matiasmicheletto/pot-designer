import itertools
import random
from collections import Counter
from pathlib import Path

import pytest
import yaml

from macetas import corte
from macetas import variantes as V
from macetas.catalogo import cargar_catalogo
from macetas.modelo import Variante, bbox, construir, despiece, plan_base

RAIZ = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def cfg():
    return yaml.safe_load((RAIZ / "config.yaml").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def cat(cfg):
    return cargar_catalogo(RAIZ / cfg["catalogo"])


def _variantes_muestra(cat):
    """Todas las configuraciones constructivas en un par de medidas."""
    out = []
    paredes = [("1x4", 3), ("1x6", 2), ("1x12", 1)]
    for (sp, n), esq, sb, ori, sl, pi in itertools.product(
            paredes, "ab", ["1x4", "1x5", "1x6"], ["transversal", "longitudinal"], ["1.5x1.5", "2x2"], [0, 1]):
        for L, W in [(900, 300), (873, 285)]:
            out.append(Variante(L, W, sp, n, esq, sb, ori, sl, pi))
    return out


@pytest.fixture(scope="module")
def macetas(cfg, cat):
    ms = [m for v in _variantes_muestra(cat) if (m := construir(v, cat, cfg)) is not None]
    assert len(ms) > 50
    return ms


def _inter(a, b):
    dx = min(a[3], b[3]) - max(a[0], b[0])
    dy = min(a[4], b[4]) - max(a[1], b[1])
    dz = min(a[5], b[5]) - max(a[2], b[2])
    if dx <= 1e-6 or dy <= 1e-6 or dz <= 1e-6:
        return None
    return (max(a[0], b[0]), max(a[1], b[1]), max(a[2], b[2]), min(a[3], b[3]), min(a[4], b[4]), min(a[5], b[5]))


def _contenida(c, r):
    return all(c[i] >= r[i] - 1e-6 for i in range(3)) and all(c[i + 3] <= r[i + 3] + 1e-6 for i in range(3))


def test_piezas_no_se_solapan(macetas):
    for m in macetas:
        for p, q in itertools.combinations(m.piezas, 2):
            c = _inter(p.caja, q.caja)
            if c is None:
                continue  # sin intersección o solo contacto
            # único solape admitido: volumen quitado por un rebaje declarado
            ok = any(_contenida(c, rb.caja) for rb in p.rebajes + q.rebajes)
            assert ok, f"{m.variante}: {p.id} solapa {q.id} en {c}"


def test_rebajes_en_tablas_que_chocan_con_postes(macetas):
    for m in macetas:
        n_post = 4 + 2 * m.variante.postes_int
        reb = sum(len(p.rebajes) for p in m.piezas)
        assert reb >= 4 if m.base["e"] < m.medidas["lado_liston"] else True
        assert reb <= 2 * n_post


def test_medidas_exteriores_coinciden(macetas, cfg):
    for m in macetas:
        x0, y0, z0, x1, y1, z1 = bbox(m.piezas, {"pared"})
        md = m.medidas
        assert (x0, y0) == (0, 0)
        assert x1 - x0 == md["largo"] == m.variante.largo
        assert y1 - y0 == md["ancho"] == m.variante.ancho
        assert z1 - z0 == md["alto"]
        assert z0 == cfg["elevacion"]
        # patas al piso, nada por encima del borde, todo dentro de la caja exterior
        X0, Y0, Z0, X1, Y1, Z1 = bbox(m.piezas)
        assert Z0 == 0 and Z1 == md["altura_total"]
        assert (X0, Y0, X1, Y1) == (0, 0, md["largo"], md["ancho"])
        # base adentro: sobre los travesaños y por debajo del borde
        zb = min(p.caja[2] for p in m.piezas if p.rol == "base")
        assert zb == cfg["elevacion"] + md["lado_liston"]
        assert md["profundidad_tierra"] == md["alto"] - md["lado_liston"] - md["espesor_base"]


def test_largo_de_pieza_coincide_con_caja(macetas):
    for m in macetas:
        for p in m.piezas:
            dims = [p.caja[i + 3] - p.caja[i] for i in range(3)]
            assert abs(max(dims) - p.largo) < 1e-6 or p.largo in [round(d) for d in dims]


def _todas_las_ids(m, n):
    return Counter(f"M{k}-{p.id}" for k in range(1, n + 1) for p in m.piezas)


@pytest.mark.parametrize("metodo", ["ffd", "cpsat"])
def test_cada_pieza_una_vez_en_plan(cfg, cat, macetas, metodo):
    for m in macetas[::17]:
        r = V.evaluar(m.variante, cfg, cat)
        if r is None:
            continue
        if metodo == "cpsat":
            V.refinar(r, cfg, cat)
        en_plan = Counter(pid for bs in r.plan.values() for b in bs for pid, _ in b.piezas)
        assert en_plan == _todas_las_ids(r.maceta, cfg["n_macetas"])
        assert all(v == 1 for v in en_plan.values())
        # y el despiece (cantidades x macetas) coincide con el plan, por sección y largo
        esperado = Counter()
        for d in despiece(r.maceta):
            esperado[(d["seccion"], d["largo"])] += d["cantidad"] * cfg["n_macetas"]
        real = Counter((s, l) for s, bs in r.plan.items() for b in bs for _, l in b.piezas)
        assert esperado == real
        # ninguna barra excede su largo con kerf y despuntes
        for bs in r.plan.values():
            for b in bs:
                assert b.usado(cfg["kerf"], cfg["despunte"]) <= b.largo
                assert b.largo in cat.secciones[b.seccion].largos


def test_capacidad_de_barra():
    b = corte.Barra("x", 3660, [("a", 907), ("b", 907), ("c", 907), ("d", 907)])
    assert b.usado(3, 10) == 4 * 907 + 3 * 3 + 20 <= 3660
    b.piezas.append(("e", 1))
    assert b.usado(3, 10) > 3660


def test_pie_cuadrado(cat):
    s12 = cat.secciones["1x12"]
    assert s12.pie2(304.8) == pytest.approx(1.0)               # 1" x 12" x 1 pie
    s6 = cat.secciones["1x6"]
    assert s6.pie2(3660) == pytest.approx(0.5 * 3660 / 304.8)  # 6,004 pie2
    assert s6.pie2(3660) == pytest.approx(6.0039, abs=1e-3)
    s2 = cat.secciones["2x2"]
    assert s2.pie2(304.8 * 3) == pytest.approx(1.0)            # 2"x2" = 1/3 pie2 por pie
    # se usa la medida nominal, no la real (19x140 daría otra cosa)
    assert s6.pie2(304.8) != pytest.approx(19 * 140 / (25.4 * 25.4 * 12))
    if s6.precio is not None and s6.precio_modo == "pie2":
        assert s6.precio_pieza(3660) == pytest.approx(s6.precio * 6.0039, rel=1e-3)


def test_cpsat_nunca_peor_que_ffd(cat):
    random.seed(1)
    for caso in range(12):
        sec = random.choice(["1x4", "1x6", "1.5x1.5"])
        tipos = [random.randint(200, 1400) for _ in range(random.randint(2, 4))]
        items = [(f"p{i}", random.choice(tipos)) for i in range(random.randint(5, 22))]
        f = corte.ffd(sec, items, cat, 3, 10)
        c, info = corte.cpsat(sec, items, cat, 3, 10, timeout=5, workers=4)
        cf = sum(b.costo for b in f)
        cc = sum(b.costo for b in c)
        assert cc <= cf + 1e-6, (caso, cf, cc, info)
        assert sorted(i for b in c for i in b.piezas) == sorted(items)


def test_plan_base():
    k, s, e = plan_base(862, 95, 5, 15)
    assert 5 <= s <= 15 and 0 <= e <= s
    assert k * 95 + (k - 1) * s + 2 * e == pytest.approx(862)
    assert plan_base(862, 290, 5, 15) is None or plan_base(862, 290, 5, 15)[0] >= 1
    k, s, e = plan_base(262, 240, 5, 15)
    assert k == 1 and e == pytest.approx(11)
