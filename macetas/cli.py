"""CLI: python -m macetas run --config config.yaml"""
from __future__ import annotations

import argparse
import csv
import json
import shutil
import sys
import time
from pathlib import Path

import yaml

from . import render, reporte
from . import variantes as V
from .catalogo import cargar_catalogo
from .modelo import despiece

RAIZ = Path(__file__).resolve().parent.parent


def cargar_config(ruta):
    ruta = Path(ruta)
    cfg = yaml.safe_load(ruta.read_text(encoding="utf-8"))
    cfg.setdefault("retiro_superior", 0)
    cfg.setdefault("cortes", {}).setdefault("costo_por_corte", 0)
    cfg["cortes"].setdefault("minimizar_cortes", False)
    return cfg, ruta


def log(msg):
    print(f"[macetas] {msg}", flush=True)


def _alternativas(resultados):
    barata = min(resultados, key=lambda r: (r.metricas["costo"], r.desvio["mm"]))
    fiel = min(resultados, key=lambda r: (r.desvio["mm"], r.metricas["costo"]))
    menos = min(resultados, key=lambda r: (r.metricas["desperdicio_pct"], r.metricas["costo"]))
    return [("Más barata", barata), ("Más fiel a la medida", fiel), ("Menos desperdicio", menos)]


def exportar_cad(r, out: Path, nombre: str):
    """Opcional: STEP/STL con build123d si está instalado."""
    try:
        from build123d import Box, Compound, Location, export_step, export_stl  # type: ignore
    except Exception:
        return False
    sol = []
    for p in r.maceta.piezas:
        x0, y0, z0, x1, y1, z1 = p.caja
        b = Box(x1 - x0, y1 - y0, z1 - z0).locate(Location(((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2)))
        sol.append(b)
    c = Compound(children=sol)
    export_step(c, str(out / f"{nombre}.step"))
    export_stl(c, str(out / f"{nombre}.stl"))
    return True


def run(config_path, sin_pdf=False):
    t0 = time.time()
    cfg, cfg_path = cargar_config(config_path)
    base = cfg_path.parent
    cat = cargar_catalogo(base / cfg["catalogo"])
    out = base / cfg.get("salida", "out")
    out.mkdir(parents=True, exist_ok=True)
    if cat.es_ejemplo:
        log("ATENCIÓN: el catálogo contiene valores de EJEMPLO.")
    if not cat.con_precio:
        log("Catálogo sin precios completos: se optimiza por volumen de madera comprada.")

    # 1-2. Enumeración + filtrado FFD
    vs = list(V.enumerar(cfg, cat))
    log(f"{len(vs)} combinaciones; evaluando con FFD...")
    todos = [r for v in vs if (r := V.evaluar(v, cfg, cat)) is not None]
    log(f"{len(todos)} variantes factibles dentro de tolerancia ({time.time() - t0:.1f} s)")
    if not todos:
        log("No hay variantes factibles: revisar tolerancias o catálogo.")
        return 1
    V.puntuar(todos, cfg)

    # 3. CP-SAT sobre top-K (diverso) + alternativas destacadas
    K = cfg["optimizacion"]["top_k"]
    top = V.seleccionar_top(todos, K)
    for _, r in _alternativas(todos):
        if r not in top:
            top.append(r)
    log(f"Optimizando {len(top)} variantes con CP-SAT...")
    ffd_costo = {id(r): r.metricas["costo"] for r in top}
    for i, r in enumerate(top, 1):
        V.refinar(r, cfg, cat)
        log(f"  {i}/{len(top)} {r.variante.descripcion()} costo FFD {ffd_costo[id(r)]:.0f} -> CP-SAT {r.metricas['costo']:.0f}")

    # 4. Puntaje final (normalizado sobre todas las factibles) y ranking del conjunto refinado
    V.puntuar(todos, cfg)
    ranking = sorted(top, key=lambda r: r.puntaje)
    alternativas = [("Recomendada", ranking[0])] + _alternativas(ranking)
    frente = V.marcar_pareto(todos)

    # Salidas tabulares
    with open(out / "variantes.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["largo", "ancho", "alto", "sec_pared", "n_tablas", "esquina", "sec_base", "orient_base",
                    "sec_liston", "postes_int", "costo", "desperdicio_pct", "desvio_mm", "desvio_norm",
                    "litros", "estructura_ok", "puntaje", "metodo", "pareto"])
        for r in sorted(todos, key=lambda r: r.puntaje):
            v, md = r.variante, r.maceta.medidas
            w.writerow([md["largo"], md["ancho"], md["alto"], v.sec_pared, v.n_tablas, v.esquina, v.sec_base,
                        v.orient_base, v.sec_liston, v.postes_int, round(r.metricas["costo"], 2),
                        round(r.metricas["desperdicio_pct"], 2), r.desvio["mm"], round(r.desvio["norm"], 4),
                        round(md["volumen_litros"], 1), r.estructura["ok"], round(r.puntaje, 4), r.metodo, r.pareto])

    def a_json(r):
        return dict(
            variante=r.variante.__dict__, medidas=r.maceta.medidas, base=r.maceta.base,
            metricas={k: (v if k != "compras" else [dict(seccion=s, largo=l, cantidad=c) for (s, l), c in v.items()])
                      for k, v in r.metricas.items()},
            desvio=r.desvio, estructura=r.estructura, puntaje=r.puntaje, solver=r.info_solver,
            despiece=[{k: d[k] for k in ("codigo", "nombre", "seccion", "largo", "cantidad")} for d in despiece(r.maceta)],
            piezas=[dict(id=p.id, nombre=p.nombre, rol=p.rol, seccion=p.seccion, largo=p.largo, caja=p.caja,
                         rebajes=[dict(descripcion=rb.descripcion, caja=rb.caja) for rb in p.rebajes])
                    for p in r.maceta.piezas],
            plan_corte=[dict(seccion=s, largo=b.largo, piezas=b.piezas, sobrante=b.sobrante(cfg["kerf"], cfg["despunte"]))
                        for s, bs in r.plan.items() for b in bs],
        )
    sol = dict(catalogo_ejemplo=cat.es_ejemplo, unidad_costo=cat.unidad_costo,
               recomendada=a_json(ranking[0]), ranking=[a_json(r) for r in ranking],
               alternativas={et: ranking.index(r) + 1 for et, r in alternativas})
    (out / "solucion.json").write_text(json.dumps(sol, indent=1, ensure_ascii=False, default=str), encoding="utf-8")

    # Renders
    log("Generando figuras...")
    img = {}
    render.pareto(todos, frente, alternativas, cat.unidad_costo, out / "pareto.png")
    img["pareto"] = "pareto.png"
    for i, r in enumerate(ranking[:3], 1):
        p = f"v{i}"
        render.isometrica(r.maceta, out / f"{p}_iso.png")
        render.isometrica(r.maceta, out / f"{p}_explosionada.png", explosionada=True)
        render.vistas(r.maceta, out / f"{p}_vistas.png")
        render.plan_corte(r.plan, cat, cfg["kerf"], cfg["despunte"], out / f"{p}_corte.png")
        img[i] = dict(iso=f"{p}_iso.png", exp=f"{p}_explosionada.png", vistas=f"{p}_vistas.png",
                      corte=f"{p}_corte.png")
        if exportar_cad(r, out, f"variante{i}"):
            log(f"  STEP/STL exportados para variante {i}")

    if sin_pdf:
        log(f"Listo sin PDF ({time.time() - t0:.1f} s)")
        return 0

    # Reporte
    faltan = reporte.latex_disponible()
    if faltan:
        log("Faltan componentes de LaTeX: " + ", ".join(faltan))
        log("Instalar, por ejemplo: sudo pacman -S texlive-basic texlive-latexextra texlive-langspanish "
            "(Manjaro/Arch) o sudo apt install latexmk texlive-latex-extra texlive-lang-spanish texlive-science")
        return 2
    shutil.copy(cfg_path, out / "config_usado.yaml")
    ctx = reporte.contexto(cfg, cat, ranking, alternativas, todos, frente, img, "config_usado.yaml", len(vs))
    tex_path = out / "reporte.tex"
    reporte.renderizar_tex(ctx, RAIZ / "templates", tex_path)
    log("Compilando LaTeX...")
    res = reporte.compilar(tex_path)
    for e in res["errores"]:
        log(f"  LaTeX: {e}")
    grandes = [o for o in res["overfull"] if o[0] > 5]
    for o in grandes:
        log(f"  {o[1]}")
    if not res["ok"]:
        log("La compilación falló; ver out/reporte.log")
        return 3
    rec = ranking[0]
    log(f"Recomendada: {rec.variante.descripcion()} | {rec.maceta.medidas['largo']}x{rec.maceta.medidas['ancho']}x"
        f"{rec.maceta.medidas['alto']} mm | costo {rec.metricas['costo']:.0f} {cat.unidad_costo} | "
        f"desperdicio {rec.metricas['desperdicio_pct']:.1f} %")
    log(f"PDF: {res['pdf']}  ({time.time() - t0:.1f} s)")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="macetas", description="Optimizador de macetas de madera")
    sub = ap.add_subparsers(dest="cmd", required=True)
    pr = sub.add_parser("run", help="corre el pipeline completo")
    pr.add_argument("--config", default="config.yaml")
    pr.add_argument("--sin-pdf", action="store_true", help="no compila el reporte")
    a = ap.parse_args(argv)
    if a.cmd == "run":
        return run(a.config, a.sin_pdf)


if __name__ == "__main__":
    sys.exit(main())
