# Optimizador de macetas de madera: diseño, compra y corte

Quiero un proyecto en Python que diseñe macetas rectangulares de madera. Debe ajustar las medidas a las tablas y listones que se venden, optimizar la compra y el plan de corte, y generar un **reporte PDF en LaTeX** con esquemas 3D. Trabajá de forma autónoma: tomá decisiones razonables, documentalas en el reporte y no te detengas a preguntar, salvo para instalar paquetes del sistema (apt). Para eso, preguntame antes.

## 1. Datos de entrada (los edito en `config.yaml`)

- **Cantidad de macetas**: `n_macetas: 2`.
- **Medidas objetivo** (exteriores de la caja, sin contar patas):
  - largo 900 mm, ancho 300 mm, alto 300 mm.
  - Tolerancias por defecto: largo ±50 mm, ancho ±30 mm, alto ±30 mm. Son configurables.
- **Elevación**: el borde inferior de las paredes queda a 100 mm del piso (configurable). Las patas son las prolongaciones de los listones verticales del esqueleto.
- **Pérdida por corte de sierra (kerf)**: 3 mm. **Despunte**: 10 mm en cada extremo de cada tabla o listón comprado, para escuadrar.
- **Cortes**: si los hace la maderera, `costo_por_corte` (por defecto 0) y opción `minimizar_cortes`.
- **Pesos de la función objetivo**: desvío respecto de las medidas objetivo, costo y desperdicio. Configurables.

## 2. Catálogo (`data/catalogo.csv`)

Columnas: `tipo` (tabla|liston), `nombre_nominal` (ej. "1x6"), `espesor_real_mm`, `ancho_real_mm`, `largos_mm` (lista separada por `;`), `precio_modo` (unidad|pie2|metro), `precio`.

- Contemplá que en Argentina la madera suele cotizarse por **pie cuadrado**. Un pie² equivale a 1" × 12" × 1 pie en medidas *nominales*: calculalo a partir de la medida nominal, no de la real.
- Si no hay precio cargado, optimizá por volumen de madera comprada y aclaralo en el reporte.
- Cargá **valores de ejemplo** de pino cepillado, marcados como `# EJEMPLO – reemplazar con datos de la maderera`. Usá aproximadamente:
  - **Tablas** de 19 mm de espesor: 1x4 → 95 mm, 1x5 → 120 mm, 1x6 → 140 mm, 1x8 → 190 mm, 1x10 → 240 mm, 1x12 → 290 mm.
  - **Listones**: 1.5x1.5 → 33×33 mm, 2x2 → 45×45 mm.
  - **Largos**: 3050, 3660 y 4270 mm.

## 3. Modelo constructivo

Todas las piezas son prismas alineados a los ejes. Modelá cada pieza como una caja con nombre, rol, sección, largo y posición. Esa es la única fuente de verdad para geometría, despiece y renders.

- **Paredes**: 4 (2 largas y 2 cortas). Cada una se forma con `n` tablas horizontales apiladas, sin separación.
  - Probá n = 1…4. La altura resulta de n × ancho real y queda cuantizada.
  - Contemplá n = 1 con tablas anchas: es el caso de "una tabla por lado".
- **Encuentro en las esquinas**: dos variantes.
  - (a) Las paredes largas cubren los cantos de las cortas.
  - (b) Al revés.
  - Los largos de corte cambian en 2 × espesor.
- **Esqueleto**:
  - 4 listones verticales en las esquinas interiores, atornillados a las dos paredes que llegan a cada esquina.
  - Largo = alto de pared + elevación − `retiro_superior` (por defecto 0, es decir, al ras del borde).
  - Variante con **postes intermedios**: 0 o 1 en el centro de cada pared larga, porque una pared de 900 mm con tierra húmeda tiende a abombarse.
- **Apoyo de la base**: listones horizontales (travesaños) atornillados a la cara interior de las paredes largas, al ras del borde inferior y entre los postes.
- **Base**: `k` tablas apoyadas sobre los travesaños, con una separación `s` para drenaje.
  - Rango de `s`: [5, 15] mm.
  - Probá dos orientaciones: tablas transversales (salvan el ancho) y longitudinales (estas requieren travesaños transversales intermedios; modelalos).
  - Elegí k y s para cubrir el interior.
  - Las tablas de los extremos que chocan con los postes llevan un **rebaje**. Modelalo como operación: no agrega material, pero listalo en las instrucciones.
- **Salidas derivadas por variante**:
  - medidas exteriores finales;
  - medidas interiores útiles;
  - profundidad de tierra (alto de pared − travesaño − espesor de base);
  - volumen de tierra en litros;
  - altura total con patas.
- **Verificación estructural orientativa**, con supuestos explícitos en el reporte:
  - flecha de las tablas de base bajo tierra húmeda (ρ = 1200 kg/m³, E = 9 GPa, límite L/200);
  - flecha de la pared larga entre postes, como viga simplemente apoyada con presión hidrostática triangular.
  - Solo marca OK/advertencia. No es un cálculo de diseño.

## 4. Optimización

1. **Espacio de variantes**: sección de pared × n × tipo de esquina × sección de base × orientación de base × sección de listón × postes intermedios × largo y ancho finos.
   - Para largo y ancho usá una grilla de 5 mm dentro de la tolerancia.
   - Agregá además los **puntos de quiebre** donde las piezas encajan justo en un largo comercial. Ejemplo: 4 piezas + kerf + despuntes = 3660 mm.
   - Descartá las variantes fuera de tolerancia.
2. **Filtrado rápido**: para todas las variantes, plan de corte con first-fit decreasing por sección. Tiene que ser rápido.
3. **Optimización exacta**: para el top-K (por defecto K = 15), resolvé el *1D cutting stock* con **OR-Tools CP-SAT**.
   - Piezas de todas las macetas, agrupadas por sección.
   - Se pueden comprar distintos largos de la misma sección.
   - Objetivo: costo total, más costo de cortes si corresponde, minimizando el desperdicio como desempate.
   - Restricción: suma de piezas + kerf por corte + despuntes ≤ largo de la tabla.
   - Timeout configurable. Si no alcanza el óptimo, reportá la brecha.
4. **Puntaje final**: suma ponderada normalizada de desvío, costo y desperdicio.
   - Además, calculá el **frente de Pareto** costo vs. desvío.
   - Recomendá una variante y mostrá alternativas: la más barata, la más fiel a la medida y la de menos desperdicio.

## 5. Reporte PDF (LaTeX)

- Generalo con plantillas Jinja2 en `templates/` y compilalo con `latexmk -pdf` (o `pdflatex` dos veces).
- Antes, verificá que estén instalados `latexmk`/`pdflatex` y los paquetes `babel-spanish`, `booktabs`, `siunitx`, `graphicx`, `geometry`, `hyperref`, `longtable`. Si falta algo, decime el comando apt exacto y esperá.
- Escapá correctamente los caracteres especiales de LaTeX en todos los textos.

Contenido, en español:

1. **Resumen**: variante recomendada, medidas finales vs. objetivo, costo total, tablas y listones a comprar, desperdicio %.
2. **Supuestos y catálogo usado**, con advertencia si son valores de ejemplo.
3. **Ranking de variantes** (tabla) y **gráfico de Pareto**.
4. **Para cada una de las 3 mejores variantes**:
   - Vista isométrica 3D con colores por rol (pared, base, poste, travesaño).
   - Vista explosionada.
   - Vistas frontal, lateral y superior acotadas (cotas principales).
   - Despiece: pieza, sección, largo, cantidad por maceta y total.
   - **Lista de compra**.
   - **Plan de corte**: un diagrama de barras por tabla comprada, con las piezas y las etiquetas, el kerf y el sobrante. Agregá una tabla "pedido a la maderera" con los cortes en orden para cada tabla.
   - Verificación estructural orientativa.
   - Notas de armado: orden sugerido, rebajes, dónde van los tornillos.
5. **Anexo**: `config.yaml` completo usado en la corrida.

**Renders**:
- Hacelos con **matplotlib 3D** (`Poly3DCollection`) desde el modelo de cajas, con proyección isométrica, aspecto 1:1:1, aristas visibles y backend `Agg` (sin pantalla). Exportá PNG a 200 dpi o PDF vectorial.
- Opcional: si `build123d` instala sin problemas, exportá también STEP y STL de cada variante a `out/`. Que no sea un requisito para que el reporte se genere.

## 6. Estructura y uso

```
macetas/
  config.yaml
  data/catalogo.csv
  macetas/        # paquete: modelo.py, catalogo.py, variantes.py, corte.py, estructura.py, render.py, reporte.py, cli.py
  templates/      # reporte.tex.j2
  tests/
  out/            # resultados
```

- Comando único: `python -m macetas run --config config.yaml`. Genera `out/reporte.pdf` más los PNG, un CSV de variantes y un JSON con la solución.
- Usá un venv y un `requirements.txt` (numpy, matplotlib, pyyaml, ortools, jinja2, pytest). Agregá un README breve.

## 7. Cómo verificar tu propio trabajo (obligatorio)

- **Tests con pytest**:
  - Las piezas no se solapan (intersección de cajas con volumen > 0, salvo contactos).
  - Las medidas exteriores del modelo coinciden con las reportadas.
  - Cada pieza del despiece aparece exactamente una vez en el plan de corte.
  - Ninguna tabla excede su largo, contando kerf y despuntes.
  - El cálculo de pie² está bien en un caso conocido.
  - CP-SAT nunca es peor que first-fit decreasing en el mismo caso.
- Corré el pipeline completo y **abrí los PNG generados para mirarlos**. Comprobá que la geometría tiene sentido: patas abajo, base adentro, postes en las esquinas, nada flotando.
- Revisá el log de LaTeX y corregí todos los errores y los overfull boxes grandes.
- Para terminar, mostrame:
  - un resumen de la variante recomendada;
  - la ruta del PDF;
  - qué valores del catálogo tengo que reemplazar con datos reales de la maderera;
  - cualquier decisión de diseño que hayas tomado y que convenga que revise.
