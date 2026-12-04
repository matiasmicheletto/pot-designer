# Optimizador de macetas de madera

Diseña macetas rectangulares de madera ajustadas a tablas y listones comerciales. Optimiza la compra y el plan de corte (FFD + OR-Tools CP-SAT) y genera un reporte PDF en LaTeX con esquemas 3D.

## Instalación

El venv vive **fuera** de la carpeta de Dropbox:

```sh
python3 -m venv ~/.venvs/macetas
~/.venvs/macetas/bin/pip install -r requirements.txt
source ~/.venvs/macetas/bin/activate      # activar
```

Requiere `latexmk`/`pdflatex` con `babel-spanish`, `booktabs`, `siunitx`, `graphicx`, `geometry`, `hyperref` y `longtable`.

## Uso

```sh
python -m macetas run --config config.yaml           # pipeline completo
python -m macetas run --config config.yaml --sin-pdf # sin compilar LaTeX
pytest                                               # tests
```

Salidas en `out/`:
- `reporte.pdf` y `reporte.tex`;
- PNG: `v1_iso.png`, `v1_explosionada.png`, `v1_vistas.png`, `v1_corte.png`, … y `pareto.png`;
- `variantes.csv`: todas las variantes factibles con su puntaje;
- `solucion.json`: ranking, piezas, despiece y plan de corte.

## Archivos a editar

- `config.yaml`: cantidad, medidas objetivo, tolerancias, kerf, despunte, pesos, etc.
- `data/catalogo.csv`: secciones, largos y precios. **Los valores actuales son de ejemplo.** `precio_modo` puede ser `unidad`, `pie2` (pie² nominal) o `metro`. Si dejás `precio` vacío en alguna fila, se optimiza por volumen de madera.

## Paquete

`macetas/`:
- `modelo.py`: cajas, la única fuente de verdad;
- `catalogo.py`;
- `variantes.py`: enumeración, puntaje y Pareto;
- `corte.py`: FFD y CP-SAT;
- `estructura.py`: flechas orientativas;
- `render.py`;
- `reporte.py`;
- `cli.py`.

La plantilla del reporte está en `templates/reporte.tex.j2`.

Si `build123d` está instalado, también exporta STEP/STL de las 3 mejores variantes (opcional).
