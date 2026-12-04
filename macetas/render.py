"""Renders con matplotlib (backend Agg) a partir del modelo de cajas."""
from __future__ import annotations

import math

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import Patch, Rectangle  # noqa: E402
from mpl_toolkits.mplot3d.art3d import Poly3DCollection  # noqa: E402

from .modelo import CODIGOS, bbox  # noqa: E402

COLORES = {"pared": "#d4a373", "base": "#6a994e", "poste": "#bc4749", "travesano": "#386fa4"}
NOMBRE_ROL = {"pared": "Pared", "base": "Base", "poste": "Poste / pata", "travesano": "Travesaño"}
DPI = 200


def _caras(c):
    x0, y0, z0, x1, y1, z1 = c
    v = [(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0),
         (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)]
    idx = [(0, 1, 2, 3), (4, 5, 6, 7), (0, 1, 5, 4), (2, 3, 7, 6), (1, 2, 6, 5), (0, 3, 7, 4)]
    return [[v[i] for i in f] for f in idx]


def _leyenda(ax_or_fig, roles, **kw):
    h = [Patch(facecolor=COLORES[r], edgecolor="k", label=NOMBRE_ROL[r]) for r in COLORES if r in roles]
    ax_or_fig.legend(handles=h, **kw)


def _desplazamiento(p, md, factor):
    """Vector de explosión por rol."""
    L, W = md["largo"], md["ancho"]
    cx = (p.caja[0] + p.caja[3]) / 2
    cy = (p.caja[1] + p.caja[4]) / 2
    f = factor
    if p.rol == "pared":
        if p.nombre == "Tabla pared larga":
            return (0, (-1 if cy < W / 2 else 1) * 0.45 * W * f, 0)
        return ((-1 if cx < L / 2 else 1) * 0.3 * L * f, 0, 0)
    if p.rol == "base":
        return (0, 0, 1.2 * md["alto"] * f)
    if p.rol == "travesano":
        return (0, 0, 0.5 * md["alto"] * f)
    return (0, 0, 0)


def _dir_camara(elev, azim):
    e, a = math.radians(elev), math.radians(azim)
    return (math.cos(e) * math.cos(a), math.cos(e) * math.sin(a), math.sin(e))


def _orden_pintor(cajas, d):
    """Orden de dibujo (de atrás hacia adelante) para cajas alineadas que no se
    solapan: si dos cajas están separadas en un eje, la que queda del lado de la
    cámara va después. Orden topológico; ante ciclos, por profundidad del centro."""
    n = len(cajas)
    prof = [sum(((c[i] + c[i + 3]) / 2) * d[i] for i in range(3)) for c in cajas]
    antes = [set() for _ in range(n)]  # antes[j] = cajas que deben dibujarse antes que j
    for i in range(n):
        a = cajas[i]
        for j in range(i + 1, n):
            b = cajas[j]
            for ax in range(3):
                if a[ax + 3] <= b[ax] + 1e-6:      # a está del lado negativo de b
                    if d[ax] > 0:
                        antes[j].add(i)
                    elif d[ax] < 0:
                        antes[i].add(j)
                    break
                if b[ax + 3] <= a[ax] + 1e-6:
                    if d[ax] > 0:
                        antes[i].add(j)
                    elif d[ax] < 0:
                        antes[j].add(i)
                    break
    orden, hecho = [], [False] * n
    pend = set(range(n))
    while pend:
        listos = [k for k in pend if all(hecho[q] for q in antes[k])]
        if not listos:  # ciclo: romper por profundidad
            listos = [min(pend, key=lambda k: prof[k])]
        listos.sort(key=lambda k: prof[k])
        for k in listos:
            hecho[k] = True
            orden.append(k)
            pend.discard(k)
    return orden


def isometrica(maceta, ruta, explosionada=False, titulo=None, elev=35.264, azim=-55):
    md = maceta.medidas
    fig = plt.figure(figsize=(7, 5.2))
    ax = fig.add_subplot(111, projection="3d", proj_type="ortho")
    ax.computed_zorder = False
    d = _dir_camara(elev, azim)
    normales = [(0, 0, -1), (0, 0, 1), (0, -1, 0), (0, 1, 0), (1, 0, 0), (-1, 0, 0)]
    cajas, roles = [], []
    for p in maceta.piezas:
        o = _desplazamiento(p, md, 1.0) if explosionada else (0, 0, 0)
        cajas.append((p.caja[0] + o[0], p.caja[1] + o[1], p.caja[2] + o[2],
                      p.caja[3] + o[0], p.caja[4] + o[1], p.caja[5] + o[2]))
        roles.append(p.rol)
    for z, k in enumerate(_orden_pintor(cajas, d)):
        caras = [f for f, nv in zip(_caras(cajas[k]), normales) if sum(a * b for a, b in zip(nv, d)) > 1e-9]
        pc = Poly3DCollection(caras, facecolors=COLORES[roles[k]], edgecolors="#222222", linewidths=0.35)
        pc.set_zorder(z + 1)
        ax.add_collection3d(pc)
    xs = [c[i] for c in cajas for i in (0, 3)]
    ys = [c[i] for c in cajas for i in (1, 4)]
    zs = [c[i] for c in cajas for i in (2, 5)]
    ax.set_xlim(min(xs), max(xs)); ax.set_ylim(min(ys), max(ys)); ax.set_zlim(min(zs), max(zs))
    ax.set_box_aspect((max(xs) - min(xs), max(ys) - min(ys), max(zs) - min(zs)))  # escala 1:1:1
    ax.view_init(elev=elev, azim=azim)
    ax.set_axis_off()
    _leyenda(ax, set(roles), loc="upper left", fontsize=8, frameon=False)
    if titulo:
        ax.set_title(titulo, fontsize=10)
    fig.subplots_adjust(0, 0, 1, 1)
    fig.savefig(ruta, dpi=DPI, bbox_inches="tight")
    plt.close(fig)


def _cota(ax, p1, p2, off, texto, vertical=False):
    (x1, y1), (x2, y2) = p1, p2
    if vertical:
        xa = x1 + off
        ax.plot([x1, xa], [y1, y1], lw=0.5, c="0.4"); ax.plot([x2, xa], [y2, y2], lw=0.5, c="0.4")
        ax.annotate("", (xa, y1), (xa, y2), arrowprops=dict(arrowstyle="<|-|>", lw=0.7, mutation_scale=7))
        ax.text(xa + (6 if off > 0 else -6), (y1 + y2) / 2, texto, rotation=90, va="center",
                ha="left" if off > 0 else "right", fontsize=7)
    else:
        ya = y1 + off
        ax.plot([x1, x1], [y1, ya], lw=0.5, c="0.4"); ax.plot([x2, x2], [y2, ya], lw=0.5, c="0.4")
        ax.annotate("", (x1, ya), (x2, ya), arrowprops=dict(arrowstyle="<|-|>", lw=0.7, mutation_scale=7))
        ax.text((x1 + x2) / 2, ya + (6 if off > 0 else -6), texto, ha="center",
                va="bottom" if off > 0 else "top", fontsize=7)


def _vista(ax, maceta, ejes, prof, invertir_prof):
    """Dibuja proyección ortogonal; ejes = (i, j) índices 0..2; prof = índice de profundidad."""
    piezas = sorted(maceta.piezas, key=lambda p: p.caja[prof] + p.caja[prof + 3], reverse=invertir_prof)
    for p in piezas:
        c = p.caja
        i, j = ejes
        ax.add_patch(Rectangle((c[i], c[j]), c[i + 3] - c[i], c[j + 3] - c[j], facecolor=COLORES[p.rol],
                               edgecolor="#222222", lw=0.4))
    ax.set_aspect("equal")
    ax.axis("off")


def vistas(maceta, ruta):
    md = maceta.medidas
    L, W, H, E = md["largo"], md["ancho"], md["alto"], md["elevacion"]
    Ht = md["altura_total"]
    fig, axs = plt.subplots(1, 3, figsize=(11, 3.0), gridspec_kw=dict(width_ratios=[L + 250, W + 250, L + 250]))
    # Frontal: mirando desde -y; se dibuja primero lo lejano (y grande)
    ax = axs[0]
    _vista(ax, maceta, (0, 2), 1, True)
    _cota(ax, (0, 0), (L, 0), -45, f"{L:.0f}")
    _cota(ax, (L, E), (L, E + H), 45, f"{H:.0f}", vertical=True)
    _cota(ax, (0, 0), (0, E), -45, f"{E:.0f}", vertical=True)
    _cota(ax, (0, 0), (0, Ht), -120, f"{Ht:.0f}", vertical=True)
    ax.set_xlim(-190, L + 110); ax.set_ylim(-110, Ht + 40)
    ax.set_title("Frontal", fontsize=9)
    # Lateral: mirando desde +x (proyección y-z)
    ax = axs[1]
    _vista(ax, maceta, (1, 2), 0, False)
    _cota(ax, (0, 0), (W, 0), -45, f"{W:.0f}")
    _cota(ax, (W, 0), (W, Ht), 45, f"{Ht:.0f}", vertical=True)
    zb = E + md["lado_liston"] + md["espesor_base"]
    _cota(ax, (0, zb), (0, E + H), -45, f"tierra {md['profundidad_tierra']:.0f}", vertical=True)
    ax.set_xlim(-130, W + 110); ax.set_ylim(-110, Ht + 40)
    ax.set_title("Lateral", fontsize=9)
    # Superior: lo más alto se dibuja último
    ax = axs[2]
    _vista(ax, maceta, (0, 1), 2, False)
    t = md["espesor_pared"]
    _cota(ax, (0, 0), (L, 0), -40, f"{L:.0f}")
    _cota(ax, (t, W), (L - t, W), 40, f"int. {md['largo_int']:.0f}")
    _cota(ax, (L, 0), (L, W), 40, f"{W:.0f}", vertical=True)
    _cota(ax, (0, t), (0, W - t), -40, f"int. {md['ancho_int']:.0f}", vertical=True)
    ax.set_xlim(-110, L + 110); ax.set_ylim(-100, W + 100)
    ax.set_title("Superior", fontsize=9)
    _leyenda(axs[1], {p.rol for p in maceta.piezas}, loc="upper center", bbox_to_anchor=(0.5, -0.02),
             ncol=4, fontsize=7, frameon=False)
    fig.subplots_adjust(left=0.01, right=0.99, top=0.92, bottom=0.02, wspace=0.05)
    fig.savefig(ruta, dpi=DPI, bbox_inches="tight")
    plt.close(fig)


def plan_corte(plan, cat, kerf, desp, ruta):
    filas = [(sec, b) for sec in sorted(plan, key=lambda s: (cat.secciones[s].tipo, s)) for b in plan[sec]]
    n = len(filas)
    lmax = max(b.largo for _, b in filas)
    fig, ax = plt.subplots(figsize=(10, 0.42 * n + 0.9))
    for i, (sec, b) in enumerate(filas):
        y = n - 1 - i
        x = 0
        ax.add_patch(Rectangle((x, y), desp, 0.7, facecolor="0.55", lw=0))
        x += desp
        for j, (pid, l) in enumerate(b.piezas):
            pz = pid.split("-")[1]
            cod = "".join(ch for ch in pz if ch.isalpha())
            rol = {"PL": "pared", "PC": "pared", "PE": "poste", "PI": "poste", "TL": "travesano",
                   "TC": "travesano", "TT": "travesano", "B": "base"}[cod]
            ax.add_patch(Rectangle((x, y), l, 0.7, facecolor=COLORES[rol], edgecolor="#222222", lw=0.4))
            ax.text(x + l / 2, y + 0.35, f"{pid}\n{l}", ha="center", va="center", fontsize=5.2)
            x += l
            if j < len(b.piezas) - 1:
                ax.add_patch(Rectangle((x, y), kerf, 0.7, facecolor="k", lw=0))
                x += kerf
        sob = b.largo - desp - x
        if sob > 0:
            ax.add_patch(Rectangle((x, y), sob, 0.7, facecolor="white", edgecolor="0.5", hatch="////", lw=0.4))
            if sob > 120:
                ax.text(x + sob / 2, y + 0.35, f"sobra {sob:.0f}", ha="center", va="center", fontsize=5.5,
                        bbox=dict(facecolor="white", edgecolor="none", pad=0.5))
        ax.add_patch(Rectangle((b.largo - desp, y), desp, 0.7, facecolor="0.55", lw=0))
        ax.text(-30, y + 0.35, f"#{i + 1}  {sec} × {b.largo}", ha="right", va="center", fontsize=7)
    ax.set_xlim(-430, lmax + 20)
    ax.set_ylim(-0.4, n)
    ax.set_yticks([])
    ax.set_xlabel("mm")
    for s in ("left", "right", "top"):
        ax.spines[s].set_visible(False)
    h = [Patch(facecolor="0.55", label=f"despunte {desp} mm"), Patch(facecolor="k", label=f"kerf {kerf} mm"),
         Patch(facecolor="white", edgecolor="0.5", hatch="////", label="sobrante")]
    h += [Patch(facecolor=COLORES[r], edgecolor="k", label=NOMBRE_ROL[r]) for r in COLORES]
    ax.legend(handles=h, loc="lower center", bbox_to_anchor=(0.5, 1.0),
              ncol=7, fontsize=7, frameon=False)
    fig.savefig(ruta, dpi=DPI, bbox_inches="tight")
    plt.close(fig)


def pareto(resultados, frente, destacados, unidad, ruta):
    fig, ax = plt.subplots(figsize=(7, 4.2))
    xs = [r.desvio["mm"] for r in resultados]
    ys = [r.metricas["costo"] for r in resultados]
    ax.scatter(xs, ys, s=3, c="0.75", label="variantes (FFD)", rasterized=True)
    fx = [r.desvio["mm"] for r in frente]
    fy = [r.metricas["costo"] for r in frente]
    ax.step(fx, fy, where="post", c="#386fa4", lw=1)
    ax.scatter(fx, fy, s=14, c="#386fa4", label="frente de Pareto", zorder=3)
    marcas = ["*", "o", "s", "D", "^", "v"]
    for (et, r), mk in zip(destacados, marcas):
        ax.scatter([r.desvio["mm"]], [r.metricas["costo"]], s=70, marker=mk, edgecolor="k",
                   facecolor="#bc4749", zorder=4, label=et)
    ax.set_xlabel("Desvío total |ΔL|+|ΔA|+|ΔH| (mm)")
    ax.set_ylabel(f"Costo total ({unidad})")
    ax.grid(alpha=0.3)
    ax.legend(fontsize=7)
    fig.tight_layout()
    fig.savefig(ruta, dpi=DPI)
    plt.close(fig)
