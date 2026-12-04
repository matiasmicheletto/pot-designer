"""Generación del reporte LaTeX (Jinja2) y compilación a PDF."""
from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import jinja2

from .modelo import CODIGOS, despiece

_TEX = {
    "\\": r"\textbackslash{}", "&": r"\&", "%": r"\%", "$": r"\$", "#": r"\#", "_": r"\_",
    "{": r"\{", "}": r"\}", "~": r"\textasciitilde{}", "^": r"\textasciicircum{}",
    "≤": r"$\le$", "≥": r"$\ge$", "Δ": r"$\Delta$", "±": r"$\pm$", "→": r"$\rightarrow$",
    "≈": r"$\approx$", "·": r"$\cdot$", "ρ": r"$\rho$", "<": r"\textless{}", ">": r"\textgreater{}",
}
_TEX_RE = re.compile("|".join(re.escape(k) for k in _TEX))


class Raw(str):
    """Texto LaTeX que no se escapa."""


def tex(s) -> str:
    if isinstance(s, Raw):
        return s
    if s is None:
        return ""
    return _TEX_RE.sub(lambda m: _TEX[m.group()], str(s))


def num(x, dec=0) -> str:
    """Formato argentino: 12.345,6"""
    s = f"{x:,.{dec}f}"
    return s.replace(",", "§").replace(".", ",").replace("§", ".")


def dinero(x, cat) -> str:
    return f"$ {num(x, 0)}" if cat.con_precio else f"{num(x, 1)} dm³"


SECCION_NOMBRE = {"tabla": "Tabla", "liston": "Listón"}


def _tornillo(t, a):
    largo = 40 if t + 0.7 * a <= 45 else 50
    return f"4×{largo} mm"


def _agrupar_cortes(piezas):
    """[(id, largo)] -> '3× 862 (PL), 300 (PC)' respetando el orden de corte."""
    grupos = []
    for pid, l in piezas:
        cod = "".join(ch for ch in pid.split("-")[1] if ch.isalpha())
        if grupos and grupos[-1][0] == (l, cod):
            grupos[-1][1] += 1
        else:
            grupos.append([(l, cod), 1])
    return ", ".join(f"{'%d× ' % n if n > 1 else ''}{l} ({c})" for (l, c), n in grupos)


def notas_armado(r, cfg):
    m = r.maceta
    md = m.medidas
    v = r.variante
    t, a, tb = md["espesor_pared"], md["lado_liston"], md["espesor_base"]
    tor = _tornillo(t, a)
    tor_b = _tornillo(tb, a)
    notas = []
    notas.append("Cortar todas las piezas según el plan de corte y rotularlas con su código "
                 "(PL, PC, PE, PI, TL, TC, TT, B). Lijar cantos y aplicar protector para exterior "
                 "antes de armar, sobre todo en las patas.")
    rebajes = [(p, rb) for p in m.piezas for rb in p.rebajes]
    if rebajes:
        tablas = sorted({p.id for p, _ in rebajes}, key=lambda s: int(s[1:]))
        dims = sorted({rb.descripcion.split(" para")[0] for _, rb in rebajes})
        notas.append(f"Rebajes (sin material extra): las tablas de base {', '.join(tablas)} chocan con los postes; "
                     f"cortar en sus esquinas o cantos un rebaje de {' / '.join(dims)} en todo el espesor "
                     f"({len(rebajes)} rebajes por maceta). Marcarlos presentando la tabla en su lugar.")
    cubre = "las paredes largas cubren los cantos de las cortas" if v.esquina == "a" else \
        "las paredes cortas cubren los cantos de las largas"
    primero, segundo = ("cortas", "largas") if v.esquina == "a" else ("largas", "cortas")
    notas.append(f"Armar primero las dos paredes {primero}: atornillar cada tabla a los dos postes de esquina "
                 f"desde afuera, 2 tornillos {tor} por tabla y por poste, a {a // 2} mm del borde del poste. "
                 f"Las patas sobresalen {md['elevacion']:.0f} mm por debajo de la tabla inferior; usar una regla "
                 f"para que las cuatro queden iguales.")
    notas.append(f"Unir las paredes {segundo} ({cubre}): mismos tornillos {tor} contra los postes. "
                 f"Verificar escuadra midiendo diagonales.")
    if v.postes_int:
        notas.append(f"Atornillar los postes intermedios en el centro de cada pared larga (x = {md['largo'] / 2:.0f} mm), "
                     f"2 tornillos {tor} por tabla.")
    notas.append(f"Atornillar los travesaños largos (TL) a la cara interior de las paredes largas, al ras del "
                 f"borde inferior y entre postes, con tornillos {tor} desde afuera cada 150 mm aprox.")
    if v.orient_base == "longitudinal":
        notas.append(f"Colocar los travesaños de cabecera (TC) contra las paredes cortas y "
                     f"{m.base['n_travesanos']} travesaño(s) transversal(es) (TT) entre los travesaños largos, "
                     f"fijados con tornillos {tor} en diagonal (o con escuadras metálicas).")
    sep = f"{num(m.base['s'], 1)} mm de separación entre tablas y " if m.base["k"] > 1 else ""
    notas.append(f"Apoyar {'las' if m.base['k'] > 1 else 'la'} {m.base['k']} tabla(s) de base "
                 f"({v.orient_base}es) sobre los travesaños con {sep}{num(m.base['e'], 1)} mm de junta contra "
                 f"las paredes; fijar cada tabla con 2 tornillos {tor_b} por apoyo. Si quedan muy justas "
                 f"entre paredes, recortarlas 1–2 mm.")
    notas.append("Cubrir la base y las paredes interiores con geotextil o malla antes de cargar tierra "
                 "(las juntas de drenaje dejan pasar tierra fina). Evitar plástico cerrado contra la madera en la base.")
    return notas


def contexto(cfg, cat, ranking, alternativas, todos, frente, imagenes, config_texto, n_variantes):
    unidad = cat.unidad_costo
    kerf, desp = cfg["kerf"], cfg["despunte"]

    def res_variante(r, idx):
        m = r.maceta
        md = m.medidas
        dsp = []
        for d in despiece(m):
            dsp.append(dict(codigo=d["codigo"], nombre=d["nombre"], seccion=d["seccion"], largo=d["largo"],
                            cant=d["cantidad"], total=d["cantidad"] * cfg["n_macetas"],
                            rebajes=("sí" if d["rebajes"] else "")))
        compras = []
        for (sec, ls), c in sorted(r.metricas["compras"].items(), key=lambda kv: (cat.secciones[kv[0][0]].tipo, kv[0])):
            s = cat.secciones[sec]
            cu = cat.costo_barra(sec, ls)
            compras.append(dict(tipo=SECCION_NOMBRE[s.tipo], seccion=sec, real=f"{s.espesor}×{s.ancho}",
                                largo=ls, cant=c, pie2=num(s.pie2(ls) * c, 2), unit=dinero(cu, cat),
                                sub=dinero(cu * c, cat)))
        pedido = []
        i = 0
        for sec in sorted(r.plan, key=lambda s: (cat.secciones[s].tipo, s)):
            for b in r.plan[sec]:
                i += 1
                pedido.append(dict(n=i, seccion=sec, largo=b.largo,
                                   cortes=_agrupar_cortes(b.piezas),
                                   piezas=", ".join(pid for pid, _ in b.piezas),
                                   sobra=b.sobrante(kerf, desp)))
        est = r.estructura
        solver = []
        for sec, inf in r.info_solver.items():
            g = inf.get("gap")
            solver.append(dict(seccion=sec, estado=inf.get("estado", ""),
                               gap="" if g is None else f"{100 * g:.1f} %".replace(".", ",")))
        v = r.variante
        return dict(
            idx=idx, desc=v.descripcion(), v=v, md={k: (num(x, 1) if isinstance(x, float) else num(x))
                                                      for k, x in md.items()},
            lit=num(md["volumen_litros"], 0), costo=dinero(r.metricas["costo"], cat),
            desp=num(r.metricas["desperdicio_pct"], 1), puntaje=num(r.puntaje, 3),
            barras=r.metricas["n_barras"], cortes=r.metricas["n_cortes"],
            despiece=dsp, compras=compras, pedido=pedido, solver=solver,
            base=dict(k=m.base["k"], s=num(m.base["s"], 1), e=num(m.base["e"], 1), ntt=m.base["n_travesanos"]),
            est=dict(
                base_luz=num(est["base"]["luz"]), base_f=num(est["base"]["flecha"], 2),
                base_lim=num(est["base"]["limite"], 1), base_ok="OK" if est["base"]["ok"] else "ADVERTENCIA",
                base_q=num(est["base"]["carga"], 0),
                par_luz=num(est["pared"]["luz"]), par_f=num(est["pared"]["flecha"], 2),
                par_lim=num(est["pared"]["limite"], 1), par_ok="OK" if est["pared"]["ok"] else "ADVERTENCIA",
                par_q=num(est["pared"]["carga"], 0), par_tabla=est["pared"]["tabla"]),
            notas=notas_armado(r, cfg), img=imagenes.get(idx, {}),
            dL=f"{md['largo'] - cfg['objetivo']['largo']:+.0f}", dW=f"{md['ancho'] - cfg['objetivo']['ancho']:+.0f}",
            dH=f"{md['alto'] - cfg['objetivo']['alto']:+.0f}",
        )

    top3 = [res_variante(r, i + 1) for i, r in enumerate(ranking[:3])]
    filas_rank = []
    for i, r in enumerate(ranking):
        v = r.variante
        filas_rank.append(dict(
            n=i + 1, pared=f"{v.n_tablas}×{v.sec_pared}", esq=v.esquina, base=f"{v.sec_base} {v.orient_base[0].upper()}",
            liston=v.sec_liston, pi=v.postes_int, med=f"{r.maceta.medidas['largo']}×{r.maceta.medidas['ancho']}×{r.maceta.medidas['alto']}",
            costo=dinero(r.metricas["costo"], cat), desp=num(r.metricas["desperdicio_pct"], 1),
            desv=num(r.desvio["mm"]), lit=num(r.maceta.medidas["volumen_litros"]),
            est="OK" if r.estructura["ok"] else "Adv.", punt=num(r.puntaje, 3)))
    alts = []
    for et, r in alternativas:
        md = r.maceta.medidas
        alts.append(dict(et=et, desc=r.variante.descripcion(), med=f"{md['largo']}×{md['ancho']}×{md['alto']}",
                         costo=dinero(r.metricas["costo"], cat), desp=num(r.metricas["desperdicio_pct"], 1),
                         desv=num(r.desvio["mm"]), pos=ranking.index(r) + 1 if r in ranking else "–"))
    catalogo = []
    for s in cat.secciones.values():
        catalogo.append(dict(tipo=SECCION_NOMBRE[s.tipo], nombre=s.nombre, real=f"{s.espesor}×{s.ancho}",
                             largos=", ".join(str(x) for x in s.largos), modo=s.precio_modo,
                             precio="—" if s.precio is None else num(s.precio, 0)))
    gaps = [inf for r in ranking for inf in r.info_solver.values()]
    n_opt = sum(1 for g in gaps if g.get("estado") == "OPTIMAL")
    return dict(
        cfg=cfg, cat=cat, unidad=unidad, top3=top3, rec=top3[0], ranking=filas_rank, alts=alts,
        catalogo=catalogo, ejemplo=cat.es_ejemplo, con_precio=cat.con_precio,
        n_variantes=num(n_variantes), n_factibles=num(len(todos)), n_pareto=len(frente),
        pareto_img=imagenes.get("pareto"), config_texto=config_texto,
        n_opt=n_opt, n_sec=len(gaps), max_gap=num(100 * max((g.get("gap") or 0) for g in gaps), 1) if gaps else "0",
        obj=cfg["objetivo"], tol=cfg["tolerancias"],
    )


def renderizar_tex(ctx, plantilla_dir: Path, salida: Path):
    env = jinja2.Environment(
        loader=jinja2.FileSystemLoader(str(plantilla_dir)),
        block_start_string="((*", block_end_string="*))",
        variable_start_string="(((", variable_end_string=")))",
        comment_start_string="((=", comment_end_string="=))",
        trim_blocks=True, lstrip_blocks=True, autoescape=False,
        finalize=tex, undefined=jinja2.StrictUndefined,
    )
    env.filters["raw"] = Raw
    tpl = env.get_template("reporte.tex.j2")
    salida.write_text(tpl.render(**ctx), encoding="utf-8")


def compilar(tex_path: Path) -> dict:
    d = tex_path.parent
    if shutil.which("latexmk"):
        cmd = ["latexmk", "-pdf", "-interaction=nonstopmode", "-halt-on-error", tex_path.name]
        p = subprocess.run(cmd, cwd=d, capture_output=True, text=True, errors="replace")
    else:
        for _ in range(2):
            p = subprocess.run(["pdflatex", "-interaction=nonstopmode", tex_path.name], cwd=d,
                               capture_output=True, text=True, errors="replace")
    log = (d / tex_path.with_suffix(".log").name).read_text(encoding="latin-1", errors="replace")
    errores = [l for l in log.splitlines() if l.startswith("!")]
    overfull = []
    for mt in re.finditer(r"Overfull \\hbox \(([\d.]+)pt too wide\)[^\n]*", log):
        overfull.append((float(mt.group(1)), mt.group(0)))
    return dict(ok=p.returncode == 0 and not errores, errores=errores, overfull=overfull,
                pdf=d / tex_path.with_suffix(".pdf").name)


def latex_disponible():
    faltan = []
    if not (shutil.which("latexmk") or shutil.which("pdflatex")):
        faltan.append("pdflatex/latexmk")
    if shutil.which("kpsewhich"):
        for f in ["spanish.ldf", "booktabs.sty", "siunitx.sty", "graphicx.sty", "geometry.sty",
                  "hyperref.sty", "longtable.sty"]:
            r = subprocess.run(["kpsewhich", f], capture_output=True, text=True, errors="replace")
            if not r.stdout.strip():
                faltan.append(f)
    return faltan
