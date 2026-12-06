"""Explorador del Rímac (mapa, serie por estación, cinta, veces el ECA, mezcla, tendencias y tabla).

Los gráficos se envían como HTML de plotly (solo datos); plotly.js se carga una vez en la página. El mapa se dibuja
una sola vez y los filtros solo recolorean las estaciones (mensaje «estaciones»).

Tema claro u oscuro: dentro del sitio (iframe del mismo origen) sigue el atributo data-theme de la página del sitio;
fuera, prefers-color-scheme. Las figuras se dibujan con los colores del tema claro y el navegador los cambia por los
del oscuro (rimac.mapear); los colores que no deben cambiar (relleno de las clases, texto sobre barras) no están en
esa tabla.

Idioma: español por defecto; con ?lang=en (en la app o en el index.html de Shinylive que la envuelve) todo lo
visible pasa al inglés: textos, números (punto decimal y coma de miles), tabla y CSV. Datos y cálculos no cambian.

Local:      shiny run app.py
Shinylive:  shinylive export <copia con app.py y datos/> <carpeta_web>   (sin preparar_datos.py; ver LEEME)
Datos: datos/*, generados por preparar_datos.py desde las salidas de p1..p5.
"""
import base64
import io
import json
from math import ceil, cos, floor, radians
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.offline import get_plotlyjs_version
from shiny import App, reactive, render, ui

D = Path(__file__).parent / "datos"
R = pd.read_csv(D / "resultados.csv", parse_dates=["fecha"])
E = pd.read_csv(D / "estaciones.csv", dtype={"est": str})
R["est"] = R.est.astype(str)
CAP = json.loads((D / "capas.json").read_text(encoding="utf-8"))
TEND = pd.read_csv(D / "tendencias.csv")
COD = dict(zip(E.est, E.codigo))
RELIEVE = "data:image/jpeg;base64," + base64.b64encode((D / "relieve.jpg").read_bytes()).decode()

METALES = {"As": "Arsénico", "Mn": "Manganeso", "Cd": "Cadmio", "Fe": "Hierro", "Sb": "Antimonio", "Pb": "Plomo"}
SIMB = {v: k for k, v in METALES.items()}
TRAMOS = CAP["tramos"]
AFLUENTES = sorted(t for t in R.tramo_rel.unique() if t.startswith("Afluente"))
# colores del tema claro; los que cambian en el oscuro están en OSCURO (JS)
INK, INK6, GRID, GRID2, NEUTRO = "#132019", "#56615a", "#e6e4dd", "#f1f0eb", "#969a92"
FONDO = "#fffffe"  # fondo de los gráficos (en el oscuro, --surface-000)
TINTA_FIJA = "#132018"  # texto sobre rellenos claros que no cambian de tema
ROJO, ROJO_T = "#b2332d", "#b2332e"  # ROJO: clase de color (fija); ROJO_T: línea y texto del ECA (cambia)
RIO, AGUA, SEÑAL, AFL_T = "#0075d2", "#628fbc", "#0f8a5f", "#305e8b"
CLASES = [("sin superaciones", "#d9d7cf"), ("hasta 25 %", "#e9a487"), ("25 a 50 %", "#d66c48"),
          ("50 a 75 %", "#b2332d"), ("75 % o más", "#6b1414")]
CLASES_EN = ["no exceedances", "up to 25%", "25 to 50%", "50 to 75%", "75% or more"]


def clases(en):
    return [(e if en else lab, c) for (lab, c), e in zip(CLASES, CLASES_EN)]
# escala discreta: cinco clases en z = 0..4 (zmin −0,5 y zmax 4,5)
ESCALA = [[b, c] for k, (_, c) in enumerate(CLASES) for b in (k / 5, (k + 1) / 5)]
FUENTE = ("OEFA: monitoreo de agua superficial en supervisiones (datos abiertos) · ANA: tramos clasificados "
          "(R.J. 056-2018-ANA) · ECA: D.S. 004-2017-MINAM · relieve: Copernicus DEM GLO-30 © DLR e.V. y Airbus, "
          "provisto por la UE y la ESA · contorno del Perú: Natural Earth (dominio público) · cifras exploratorias")
FUENTE_EN = ("OEFA, surface water monitoring during supervisions (open data) · ANA: classified reaches "
             "(R.J. 056-2018-ANA) · ECA: D.S. 004-2017-MINAM · terrain: Copernicus DEM GLO-30 © DLR e.V. and Airbus, "
             "provided by the EU and ESA · outline of Peru: Natural Earth (public domain) · exploratory figures")

# ---------- inglés ----------
def L(en, es, ing):
    """Texto en el idioma de la sesión."""
    return ing if en else es


# valores que vienen de los datos (nombres de metal, tramo, época, estado y lectura) y su versión en inglés
NOMBRE_EN = {
    "Arsénico": "Arsenic", "Manganeso": "Manganese", "Cadmio": "Cadmium", "Hierro": "Iron", "Antimonio": "Antimony",
    "Plomo": "Lead",
    "1 · Cabecera a río Blanco": "1 · Headwaters to the Blanco River",
    "2 · Río Blanco a Qda. Parac": "2 · Blanco River to Parac Creek",
    "3 · Parac a río Santa Eulalia": "3 · Parac to the Santa Eulalia River",
    "4 · Santa Eulalia a La Atarjea": "4 · Santa Eulalia to La Atarjea",
    "Afluente: Qda. Parac": "Tributary: Parac Creek", "Afluente: Río Santa Eulalia": "Tributary: Santa Eulalia River",
    "Río Santa Eulalia": "Santa Eulalia River", "Qda. Parac": "Parac Creek", "Río Blanco": "Blanco River",
    "cauce del Rímac": "Rímac main channel", "afluente clasificado": "classified tributary",
    "lluvias": "wet season", "estiaje": "dry season",
    "supera": "exceeds", "cumple": "meets", "no evaluable": "not assessable",
    "sube": "rising", "baja": "falling", "sin tendencia detectable": "no detectable trend",
    "datos insuficientes": "insufficient data",
}


def V(x, en):
    """Valor de los datos en el idioma de la sesión."""
    return NOMBRE_EN.get(x, x) if en else x
NB, FINO, MENOS = " ", " ", "−"  # espacio no separable, espacio fino no separable, signo menos


# estación por defecto de la serie: la del cauce con más fechas de muestreo
_c = R[R.ubicacion.eq("cauce del Rímac")]
EST_DEFECTO = str(_c.groupby("est").fecha.nunique().idxmax())
CFG = {"displaylogo": False, "responsive": True,
       "modeBarButtonsToRemove": ["select2d", "lasso2d", "autoScale2d", "toggleSpikelines"]}
PLOTLYJS = f"https://cdn.jsdelivr.net/npm/plotly.js-dist-min@{get_plotlyjs_version()}/plotly.min.js"

# encuadre del mapa: proporción alto/ancho del área visible, para que el mapa llene su tarjeta
_rb = CAP["relieve"]
ESC_Y = 1 / cos(radians(11.8))
MAPA_X = [_rb["x0"] + 0.02, _rb["x1"] - 0.02]
MAPA_Y = [_rb["y0"] + 0.02, _rb["y1"] - 0.02]
PROPORCION = (MAPA_Y[1] - MAPA_Y[0]) * ESC_Y / (MAPA_X[1] - MAPA_X[0])

# Idioma: Shinylive corre la app en un iframe interno (app_xxx/) que no recibe el ?lang=en de su index.html.
# Si la app no lo tiene y su página contenedora sí, se recarga con ?lang=en antes de que arranque Shiny,
# para que la interfaz se arme en inglés desde el servidor.
JS_IDIOMA = """
(function () {
  function q(w) { try { return new URLSearchParams(w.location.search).get('lang'); } catch (e) { return null; } }
  if (q(window) === null && window.parent !== window && q(window.parent) === 'en')
    location.replace(location.pathname + '?lang=en' + location.hash);
})();
"""

JS = """
(function () {
  var OSCURO = {'#132019': '#f5f4f0', '#56615a': '#aab5ad', '#e6e4dd': '#303b34', '#f1f0eb': '#29342d',
                '#fffffe': '#212c25', '#f5f4f0': '#1a2620', '#305e8b': '#8fbbe6', '#0f8a5f': '#3de0a2',
                '#b2332e': '#f08a80', '#0075d2': '#4aa3ef', '#628fbc': '#7eaad6',
                'rgba(255,255,255,0.6)': 'rgba(33,44,37,0.75)'};
  var R = window.rimac = {pend: null, orig: new WeakMap(), oscuro: false, proporcion: %(proporcion)s, rx: %(rx)s, ry: %(ry)s};
  var doc = document.documentElement;

  // ¿está dentro de otra página? Shinylive ya mete la app en un iframe propio: ese no cuenta.
  function incrustada() {
    try {
      var p = window.parent;
      if (p === window) return false;
      if (!p.document.querySelector('script[src*="shinylive"]')) return true;
      return p.parent !== p;
    } catch (e) { return true; }
  }
  function sitio() { try { var t = window.top; return (t !== window && t.document) ? t : null; } catch (e) { return null; } }
  function temaActual() {
    var s = sitio(), a = s && s.document.documentElement.getAttribute('data-theme');
    if (a === 'dark' || a === 'light') return a;
    return window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
  }
  if (incrustada()) doc.classList.add('incrustada');

  R.mapear = function (o) {
    if (typeof o === 'string') return OSCURO[o.toLowerCase()] || o;
    if (Array.isArray(o)) return o.map(R.mapear);
    if (o && typeof o === 'object') {
      var r = {};
      for (var k in o) r[k] = (k === 'source' || k === 'customdata') ? o[k] : R.mapear(o[k]);
      return r;
    }
    return o;
  };
  function copia(o) { return JSON.parse(JSON.stringify(o)); }
  R.dibujar = function (gd) {
    var o = R.orig.get(gd);
    if (!o || !window.Plotly) return;
    var d = R.oscuro ? R.mapear(o.data) : copia(o.data), l = R.oscuro ? R.mapear(o.layout) : copia(o.layout);
    if (R.oscuro && l.images) l.images.forEach(function (i) { i.opacity = 0.55; });
    if (l.height) gd.style.height = l.height + 'px';
    // plotly guarda en layout el rango que amplió para respetar la proporción: el mapa vuelve siempre al encuadre fijo
    if (gd.classList.contains('es-mapa')) { l.xaxis.range = R.rx.slice(); l.yaxis.range = R.ry.slice(); }
    Plotly.react(gd, d, l, o.conf);
    gd.dataset.tema = R.oscuro ? 'dark' : 'light';
  };
  // cada figura, al terminar de dibujarse, guarda su versión clara y se pinta con el tema actual
  R.nueva = function (gd) {
    var c = gd._context || {};
    R.orig.set(gd, {data: copia(gd.data), layout: copia(gd.layout), conf: {displaylogo: false, responsive: true,
      displayModeBar: c.displayModeBar, modeBarButtonsToRemove: c.modeBarButtonsToRemove}});
    if (gd.closest('#mapa')) gd.classList.add('es-mapa');
    R.ajustar();
    if (R.oscuro || gd.classList.contains('es-mapa')) R.dibujar(gd);
  };
  R.aplicarTema = function () {
    var t = temaActual();
    R.oscuro = t === 'dark';
    doc.setAttribute('data-bs-theme', t);
    document.querySelectorAll('.js-plotly-plot').forEach(function (gd) {
      if ((gd.dataset.tema || 'light') !== t) R.dibujar(gd);
    });
  };
  // el mapa toma la altura que pide su ancho; la serie, a su lado, la misma (menos su leyenda)
  R.ajustar = function () {
    var gd = document.querySelector('#mapa .js-plotly-plot'), o = gd && R.orig.get(gd);
    if (!o || !gd.clientWidth) return;
    var h = Math.round(Math.min(gd.clientWidth * R.proporcion, Math.max(window.innerHeight - 90, 320)));
    if (Math.abs((o.layout.height || 0) - h) > 2) { o.layout.height = h; R.dibujar(gd); }
    var sg = document.querySelector('#serie .js-plotly-plot'), so = sg && R.orig.get(sg);
    if (!so) return;
    var lado = Math.abs(sg.getBoundingClientRect().top - gd.getBoundingClientRect().top) < 80;
    var lm = document.querySelector('.ley-mapa'), ls = document.querySelector('.ley-serie');
    var hs = lado ? h + (lm ? lm.offsetHeight : 0) - (ls ? ls.offsetHeight : 0) : 380;
    hs = Math.max(hs, 320);
    if (Math.abs((so.layout.height || 0) - hs) > 2) { so.layout.height = hs; R.dibujar(sg); }
  };
  R.aplicar = function () {
    var gd = document.querySelector('#mapa .js-plotly-plot'), m = R.pend, o = gd && R.orig.get(gd);
    if (!o || !m) return;
    var t = o.data[o.data.length - 1];
    t.marker.color = m.color; t.marker.size = m.size; t.marker.line = {color: m.borde, width: m.ancho};
    t.hovertext = m.txt;
    R.dibujar(gd);
  };
  // textos de la tabla de Shiny que no se pueden configurar desde Python (en inglés quedan como vienen)
  function traducir(raiz) {
    if (doc.lang === 'en') return;
    (raiz.querySelectorAll ? raiz : document).querySelectorAll('input[placeholder]').forEach(function (i) {
      var p = i.getAttribute('placeholder'), n = p.replace(/^Min\\b/, 'mín.').replace(/^Max\\b/, 'máx.')
        .replace(/(\\d)\\.(\\d)/g, '$1,$2');
      if (n !== p) i.setAttribute('placeholder', n);
    });
  }
  // en inglés, también la página de Shinylive que envuelve la app declara el idioma y el título
  function idiomaContenedor() {
    if (doc.lang !== 'en') return;
    try {
      var p = window.parent;
      if (p !== window && p.document.querySelector('script[src*="shinylive"]')) {
        p.document.documentElement.lang = 'en'; p.document.title = document.title;
      }
    } catch (e) {}
  }
  function iniciar() {
    idiomaContenedor();
    R.aplicarTema();
    var s = sitio();
    if (s) new s.MutationObserver(R.aplicarTema).observe(s.document.documentElement, {attributes: true, attributeFilter: ['data-theme']});
    if (window.matchMedia) window.matchMedia('(prefers-color-scheme: dark)').addEventListener('change', R.aplicarTema);
    new MutationObserver(function (ms) { ms.forEach(function (m) { traducir(m.target); }); })
      .observe(document.body, {subtree: true, childList: true, attributes: true, attributeFilter: ['placeholder']});
    window.addEventListener('resize', function () { clearTimeout(R._t); R._t = setTimeout(R.ajustar, 150); });
    document.addEventListener('shown.bs.tab', function () { setTimeout(R.ajustar, 50); });
  }
  doc.setAttribute('data-bs-theme', temaActual());
  R.oscuro = temaActual() === 'dark';
  function registrar() {
    if (R._reg || !(window.Shiny && Shiny.addCustomMessageHandler)) return;
    Shiny.addCustomMessageHandler('estaciones', function (m) { R.pend = m; R.aplicar(); });
    R._reg = true;
  }
  registrar();
  document.addEventListener('DOMContentLoaded', function () { registrar(); iniciar(); });
})();
""" % {"proporcion": round(PROPORCION, 4), "rx": json.dumps(MAPA_X), "ry": json.dumps(MAPA_Y)}

POST = "rimac.nueva(document.getElementById('{plot_id}'));"
# al terminar de dibujar el mapa: clic en una estación → input.estacion, y aplica los colores pendientes
POST_MAPA = """
var gd = document.getElementById('{plot_id}');
gd.on('plotly_click', function (e) {
  var p = e.points[0];
  if (p.curveNumber === gd.data.length - 1) Shiny.setInputValue('estacion', p.customdata, {priority: 'event'});
});
rimac.nueva(gd);
rimac.aplicar();
"""


def html(f, post=POST, barra=False):
    """Figura plotly como HTML (sin la librería, que ya está en la página). La barra de plotly, solo en el mapa."""
    return ui.HTML(f.to_html(full_html=False, include_plotlyjs=False, config={**CFG, "displayModeBar": "hover" if barra else False},
                             post_script=post,
                             default_width="100%", default_height=f"{f.layout.height}px"))


def base(f, alto, en=False, **kw):
    """Formato común: coma decimal y espacio fino en miles (en inglés, punto y coma), fondo y textos del tema claro."""
    f.update_layout(height=alto, separators=".," if en else "," + FINO, paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor=FONDO,
                    font=dict(family="IBM Plex Sans", color=INK6, size=12),
                    hoverlabel=dict(bgcolor=FONDO, bordercolor=GRID, font=dict(family="IBM Plex Sans", size=12, color=INK)),
                    modebar=dict(bgcolor="rgba(0,0,0,0)", color=INK6, activecolor=INK), **kw)
    return f


def eje_log(f, lo, hi, titulo):
    """Eje Y logarítmico con número solo en las décadas (0,001; 0,01; 0,1; 1) y las marcas intermedias como grilla."""
    a, b = np.log10(lo) - 0.25, np.log10(hi) + 0.25
    if floor(b) - ceil(a) < 1:  # menos de dos décadas a la vista: se amplía hasta tener dos
        a = min(a, floor(a) - 0.05)
        if floor(b) - ceil(a) < 1:
            b = ceil(b) + 0.05
    f.update_yaxes(type="log", range=[a, b], dtick=1, gridcolor=GRID, zeroline=False,
                   minor=dict(dtick="D1", showgrid=True, gridcolor=GRID2, ticks=""),
                   title=dict(text=titulo, standoff=6), automargin=True)


def linea_eca(f, eca, en=False):
    f.add_hline(y=eca, line=dict(color=ROJO_T, width=1.2, dash="dash"))
    # en un eje logarítmico, la posición de la anotación va en log10; a la derecha, sobre la línea
    f.add_annotation(x=1, xref="paper", y=np.log10(eca), text=f"ECA 1A2 · {coma(eca, 3, en)}{NB}mg/L", showarrow=False,
                     xanchor="right", yanchor="bottom", yshift=1, font=dict(size=11, color=ROJO_T),
                     bgcolor="rgba(255,255,255,0.6)")


def clase(p):
    return 0 if p == 0 else 1 + int(np.searchsorted([0.25, 0.5, 0.75], p, side="right"))


def coma(x, d=0, en=False):
    """Coma decimal, espacio fino no separable en los miles y signo menos tipográfico.
    En inglés: punto decimal y coma de miles (20,687; 21.2), con el mismo signo menos."""
    s = f"{abs(x):,.{d}f}"
    if not en:
        s = s.replace(",", FINO).replace(".", ",")
    cero = float(s.replace(FINO, "").replace(",", "" if en else ".")) == 0
    return (MENOS if x < 0 and not cero else "") + s


def num(v, en=False):
    """Número tal como viene (sin redondear), con coma decimal (punto en inglés)."""
    return "" if pd.isna(v) else (f"{v:g}" if en else f"{v:g}".replace(".", ","))


def pct(x, d=0, en=False):
    return f"{coma(x, d, en)}%" if en else f"{coma(x, d)}{NB}%"


def junta(lineas):
    xs, ys = [], []
    for ln in lineas:
        xs += [p[0] for p in ln] + [None]
        ys += [p[1] for p in ln] + [None]
    return xs, ys


# ---------- leyendas en HTML (siguen el tema por CSS) ----------
def punto(color, borde=None, tam=10, forma="circulo"):
    b = f"border:1.5px solid {borde};" if borde else ""
    r = "50%" if forma == "circulo" else "1px"
    return ui.tags.span(class_="sw", style=f"width:{tam}px;height:{tam}px;background:{color};border-radius:{r};{b}")


def item(simbolo, texto):
    return ui.tags.span(simbolo, texto, class_="it")


def ley_mapa(en):
    return ui.div(
        ui.div(ui.tags.span(L(en, "% que supera el ECA", "% exceeding the ECA"), class_="ley-tit"),
               *[item(punto(c, "var(--ink)"), lab) for lab, c in clases(en)],
               item(punto("var(--s000)", "#969a92"), L(en, "sin resultados con estos filtros", "no results with these filters")),
               class_="ley-col"),
        ui.div(item(ui.tags.span(punto("#d9d7cf", "var(--ink)", 8), punto("#d9d7cf", "var(--ink)", 14), class_="dos"),
                    L(en, "tamaño: número de resultados", "size: number of results")),
               item(punto("transparent", "var(--sel)", 12), L(en, "estación elegida", "selected station")),
               item(punto("var(--s000)", "var(--ink)", 11), L(en, "confluencia", "confluence")),
               item(ui.tags.span("◆", class_="sim"), "La Atarjea"),
               item(punto("var(--ink)", None, 7, "cuadrado"), L(en, "poblado", "populated place")),
               item(ui.tags.span("1", class_="tramo-n"), L(en, "tramo del Rímac", "Rímac reach")), class_="ley-col"),
        class_="leyenda ley-mapa")


def ley_serie(en):
    return ui.div(
        item(punto(NEUTRO), L(en, "detectado, bajo el ECA", "detected, below the ECA")),
        item(punto(ROJO), L(en, "supera el ECA", "exceeds the ECA")),
        item(ui.tags.span("▽", class_="sim gris"), L(en, "bajo el límite de detección", "below the detection limit")),
        item(ui.tags.span(class_="raya eca"), "ECA 1A2"), class_="leyenda ley-serie")


def ley_tend(en):
    return ui.div(
        item(punto(NEUTRO), L(en, "mediana de la campaña, bajo el ECA", "campaign median, below the ECA")),
        item(punto(ROJO), L(en, "sobre el ECA", "above the ECA")),
        item(ui.tags.span("▽", class_="sim gris"),
             L(en, "campaña con todo bajo el límite de detección", "campaign entirely below the detection limit")),
        item(ui.tags.span(class_="raya sig"), L(en, "tendencia significativa", "significant trend")),
        item(ui.tags.span(class_="raya nosig"), L(en, "sin tendencia detectable", "no detectable trend")), class_="leyenda")


# ---------- mapa de ubicación (común a los casos 1 a 4) ----------
# Contorno del Perú: Natural Earth 1:50m, Admin 0 (dominio público), simplificado a 0,03°.
# Generado con docs/presentaciones/ubicacion_peru.py; x = (lon − lon0)·k·escala, y = (lat1 − lat)·escala.
UB_VB = "0 0 100 146.56"
UB_D = "M89.9,33.6L89.8,34.1L89.2,34.4L88.6,34.0L87.7,34.1L86.4,32.9L83.3,33.1L81.9,34.5L75.0,35.7L71.0,38.0L68.3,40.2L66.8,40.7L66.1,44.8L64.0,48.5L64.8,50.5L64.8,51.4L64.0,52.2L61.9,53.2L59.9,55.0L59.5,56.4L60.2,58.2L58.3,58.8L58.3,59.8L58.0,60.2L60.2,62.0L59.8,63.2L60.8,64.3L61.6,66.5L63.0,67.6L63.5,69.0L66.1,71.7L66.1,72.7L64.2,75.0L67.4,75.0L70.8,75.8L71.3,76.2L71.7,77.9L72.4,78.5L72.4,79.8L79.8,79.5L85.3,75.2L84.9,76.1L85.1,77.4L84.6,78.3L84.5,87.8L85.4,87.3L86.5,88.2L87.3,88.3L89.9,87.2L92.9,87.4L100.0,99.8L99.4,100.6L99.4,101.3L97.7,102.8L97.6,107.7L96.9,109.2L98.5,113.1L97.5,113.9L97.4,114.8L95.7,116.5L95.3,117.7L94.7,118.1L94.6,119.5L96.1,121.7L94.2,124.9L95.8,129.0L96.5,129.6L98.2,129.9L98.8,130.5L97.3,131.6L97.3,132.9L95.9,133.9L94.0,136.5L92.6,137.4L92.4,137.8L93.4,138.9L93.5,139.8L92.1,141.0L90.8,141.4L91.2,143.7L90.2,145.4L88.2,146.4L86.3,146.6L79.0,141.3L78.5,139.2L77.5,138.1L72.9,135.8L70.1,133.5L67.5,132.7L62.7,130.2L60.1,129.4L56.8,127.1L55.0,126.5L49.3,123.1L45.9,119.0L42.7,116.8L40.8,113.6L39.9,112.8L39.8,111.4L39.2,110.7L40.1,110.2L40.7,107.9L40.4,106.7L38.2,103.6L35.6,98.5L33.1,96.2L32.5,93.1L31.8,92.0L29.3,90.1L28.5,86.4L24.9,80.5L22.9,74.7L21.1,71.5L20.3,68.7L18.4,65.4L15.5,62.4L13.6,58.1L10.6,53.9L9.7,52.9L4.1,50.0L1.5,48.2L1.4,46.7L1.9,46.2L2.7,46.6L3.2,46.4L3.6,44.8L3.1,43.5L1.3,41.0L1.8,39.9L0.0,37.1L0.8,33.6L4.3,29.5L8.0,26.8L8.4,27.1L9.1,30.7L8.2,31.7L7.1,31.5L6.7,31.8L6.7,33.0L7.8,33.4L6.8,35.1L7.5,35.4L9.5,34.1L12.2,35.5L13.4,35.3L14.4,36.0L14.5,37.1L15.9,39.1L18.2,39.5L19.1,38.6L19.2,37.4L21.0,36.2L21.2,35.4L21.0,34.3L23.1,29.9L23.6,26.9L24.1,26.9L24.6,27.6L25.1,27.4L24.9,26.5L27.5,23.5L36.8,20.2L41.5,16.7L45.6,11.9L46.9,7.1L47.3,7.4L48.1,7.3L48.0,4.4L45.1,0.6L47.4,0.8L48.3,0.0L49.0,0.1L50.5,1.2L51.7,1.3L52.0,2.1L53.1,2.6L54.7,4.3L55.3,6.5L56.0,7.4L57.6,7.9L59.1,9.2L60.6,9.7L61.8,11.3L62.0,13.2L64.3,14.3L64.9,16.3L64.7,17.9L66.4,18.8L68.9,18.5L70.7,19.1L72.1,18.9L73.9,18.3L75.8,16.9L78.6,18.4L80.2,18.2L82.0,17.3L88.9,21.0L89.0,21.7L83.8,29.9L85.4,30.6L86.9,30.2Z"
UB_LON0, UB_LAT1, UB_K, UB_ESC = -81.336621, -0.041748, 0.987136, 8.007288


def ubicacion(lon_min, lat_min, lon_max, lat_max, minimo=4.0, en=False):
    """SVG pequeño del Perú con un recuadro sobre el ámbito (lon/lat en grados)."""
    x0, x1 = ((v - UB_LON0) * UB_K * UB_ESC for v in (lon_min, lon_max))
    y0, y1 = ((UB_LAT1 - v) * UB_ESC for v in (lat_max, lat_min))
    if x1 - x0 < minimo:
        c = (x0 + x1) / 2; x0, x1 = c - minimo / 2, c + minimo / 2
    if y1 - y0 < minimo:
        c = (y0 + y1) / 2; y0, y1 = c - minimo / 2, c + minimo / 2
    t = "Location of the study area in Peru" if en else "Ubicación del ámbito en el Perú"
    return ui.HTML(f'<svg class="ubicacion" viewBox="{UB_VB}" role="img" aria-label="{t}"><title>{t}</title>'
                   f'<path class="ub-peru" d="{UB_D}"/><rect class="ub-caja" x="{x0:.2f}" y="{y0:.2f}" '
                   f'width="{x1 - x0:.2f}" height="{y1 - y0:.2f}"/></svg>')


_lon, _lat = zip(*CAP["ambito"])
UB_CAJA = (min(_lon), min(_lat), max(_lon), max(_lat))  # unidad hidrográfica 137554


# ---------- interfaz ----------
CSS = """
@import url('https://fonts.googleapis.com/css2?family=Sora:wght@600;700&family=IBM+Plex+Sans:wght@400;500;600&family=JetBrains+Mono:wght@500;700&display=swap');
:root, [data-bs-theme=light] { --s100: #f5f4f0; --s000: #ffffff; --s200: #e7e6e0; --ink: #132019; --ink6: #56615a;
  --map-land: #f5f4f0; --map-boundary: #969a92; --map-highlight: #0f8a5f; --ub-fondo: var(--s000);
  --acc: #006f4c; --sel: #0f8a5f; --rojo: #b2332d; --lado: #132019; --afl: #305e8b; }
[data-bs-theme=dark] { --s100: #132019; --s000: #212c25; --s200: #303b34; --ink: #f5f4f0; --ink6: #aab5ad;
  --map-land: #212c25; --map-boundary: #56615a; --map-highlight: #3de0a2; --ub-fondo: var(--s100);
  --acc: #3de0a2; --sel: #3de0a2; --rojo: #f08a80; --lado: #0c1410; --afl: #8fbbe6; }
html, body { min-height: 100vh; }
body { font-family: 'IBM Plex Sans', system-ui, sans-serif; color: var(--ink); background: var(--s100);
  --bs-body-bg: var(--s100); --bs-body-color: var(--ink); --bs-border-color: var(--s200); }
h1, h2, h3, h4, .navbar-brand { font-family: 'Sora', system-ui, sans-serif; color: var(--ink); }
.navbar { background: var(--s000); border-bottom: 1px solid var(--s200); }
.incrustada .navbar { display: none; }
.bslib-page-main { padding-bottom: 0 !important; margin-bottom: 0 !important; gap: 0 !important; background: var(--lado); }
.bslib-page-main > .bslib-sidebar-layout { flex: 1 0 auto; min-height: 100vh; margin-bottom: 0 !important; --_main-bg: var(--s100);
  --_sidebar-bg: var(--lado); --bslib-sidebar-bg: var(--lado); --_sidebar-fg: #e9efe9; }
.bslib-sidebar-layout > .main { background: var(--s100); }
.eyebrow { font-family: 'JetBrains Mono', monospace; font-size: .72rem; letter-spacing: .12em; text-transform: uppercase; color: var(--acc); font-weight: 700; }
.bajada { color: var(--ink6); margin: 0; }
.bslib-sidebar-layout > .sidebar { background: var(--lado); color: #e9efe9; }
.sidebar .control-label, .sidebar label { color: #e9efe9; }
.sidebar input[type=radio], .sidebar input[type=checkbox] { accent-color: #3de0a2; }
/* los radios y casillas de Shiny no llevan la clase form-check-input: se pintan con el verde del sitio */
.sidebar input[type=radio]:checked, .sidebar input[type=checkbox]:checked { background-color: #3de0a2 !important; border-color: #3de0a2 !important; }
.sidebar input[type=radio]:checked { background-image: radial-gradient(circle, #132019 32%, transparent 36%) !important; }
.sidebar input[type=checkbox]:checked { background-image: url("data:image/svg+xml,%3csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 20 20'%3e%3cpath fill='none' stroke='%23132019' stroke-linecap='round' stroke-linejoin='round' stroke-width='3' d='m6 10 3 3 6-6'/%3e%3c/svg%3e") !important; }
.sidebar input[type=radio]:focus, .sidebar input[type=checkbox]:focus { box-shadow: 0 0 0 .2rem rgba(61,224,162,.3); border-color: #3de0a2; }
.sidebar .form-check-input:checked { background-color: #3de0a2 !important; border-color: #3de0a2 !important; }
.sidebar .form-check-input[type=radio]:checked { background-image: radial-gradient(circle, #132019 32%, transparent 36%) !important; }
.bslib-sidebar-layout > .sidebar .form-check-input:focus { box-shadow: 0 0 0 .2rem rgba(61,224,162,.3); border-color: #3de0a2; }
.sidebar .irs--shiny .irs-bar { background: #3de0a2; border-color: #3de0a2; }
.sidebar .irs--shiny .irs-handle { border-color: #3de0a2; background: #3de0a2 !important; }
.sidebar .irs--shiny .irs-from, .sidebar .irs--shiny .irs-to, .sidebar .irs--shiny .irs-single { background: #3de0a2; color: #132019; }
.sidebar .irs--shiny .irs-min, .sidebar .irs--shiny .irs-max { background: #303b34; color: #e9efe9; }
.sidebar .help { color: #9fb0a5; font-size: .8rem; }
.btn-group .btn-check:checked + .btn { background: #3de0a2; color: #132019; border-color: #3de0a2; }
.kpi { font-family: 'JetBrains Mono', monospace; font-variant-numeric: tabular-nums; }
.kpi b { font-size: 1.6rem; display: block; color: var(--ink); }
.kpi span { color: var(--ink6); font-size: .8rem; font-family: 'IBM Plex Sans', sans-serif; }
.fuente { font-size: .72rem; color: var(--ink6); }
.card { --bs-card-bg: var(--s000); --bs-card-border-color: var(--s200); --bs-card-cap-bg: var(--s000); color: var(--ink); }
.card-header { color: var(--ink); font-weight: 600; font-size: .9rem; }
/* pestañas internas con el acento del sitio */
.nav-tabs { --bs-nav-tabs-border-color: var(--s200); --bs-nav-tabs-link-active-bg: var(--s000);
  --bs-nav-tabs-link-active-color: var(--ink); --bs-nav-tabs-link-active-border-color: var(--s200) var(--s200) var(--s000);
  --bs-nav-link-color: var(--acc); --bs-nav-link-hover-color: var(--acc); }
.nav-tabs .nav-link { color: var(--acc); font-weight: 600; }
.nav-tabs .nav-link.active { color: var(--ink); }
.nav-tabs .nav-link:focus-visible { box-shadow: 0 0 0 .2rem color-mix(in srgb, var(--acc) 35%, transparent); }
/* mapa: leyenda sobre la esquina vacía (noroeste) de la cuenca; en pantallas angostas, debajo */
.mapa-caja { position: relative; }
.mapa-plot { position: relative; }
.ubicacion { position: absolute; right: 10px; bottom: 10px; width: 90px; height: auto; pointer-events: none;
  overflow: visible; z-index: 2; padding: 5px; box-sizing: border-box; background: var(--ub-fondo);
  border: 1px solid var(--s200); border-radius: 4px; }
.ub-peru { fill: var(--map-land); stroke: var(--map-boundary); stroke-width: 1px; vector-effect: non-scaling-stroke; }
.ub-caja { fill: none; stroke: var(--map-highlight); stroke-width: 1.75px; vector-effect: non-scaling-stroke; }
@media (max-width: 520px) { .ubicacion { display: none; } }
.leyenda { font-size: .72rem; color: var(--ink6); line-height: 1.25; }
.leyenda .it { display: inline-flex; align-items: center; gap: .35rem; margin-right: .9rem; white-space: nowrap; }
.leyenda .sw { display: inline-block; flex: none; box-sizing: border-box; }
.leyenda .dos { display: inline-flex; align-items: center; gap: 2px; }
.leyenda .sim { font-size: .8rem; color: var(--ink); width: 12px; text-align: center; }
.leyenda .sim.gris { color: #969a92; }
.leyenda .tramo-n { background: #0075d2; color: #fff; font-weight: 700; font-size: .62rem; padding: 0 4px; border-radius: 2px; }
.leyenda .raya { display: inline-block; width: 22px; height: 0; border-top: 2px solid var(--ink6); }
.leyenda .raya.eca { border-top: 1.5px dashed var(--rojo); }
.leyenda .raya.sig { border-top: 2.5px solid #0075d2; }
.leyenda .raya.nosig { border-top: 2px dashed #969a92; }
.ley-mapa { padding: .35rem 0 0; }
.ley-mapa .ley-col { display: flex; flex-wrap: wrap; gap: .2rem 0; margin-top: .15rem; }
.ley-mapa .ley-tit { display: inline; font-weight: 600; color: var(--ink); margin-right: .7rem; }
.ley-serie { padding: .3rem 0 0; }
/* tendencias: los nombres de tramo no se parten */
.tramos-t .form-check-label { white-space: nowrap; }
.tabla-t td, .tabla-t th { background: transparent; color: var(--ink); }
.lec-sube { color: var(--rojo) !important; } .lec-baja { color: var(--sel) !important; }
.lec-sin { color: var(--ink6) !important; } .lec-ins { color: #969a92 !important; }
/* tabla */
.shiny-data-grid { --shiny-datagrid-grid-gap: 0; }
.shiny-data-grid td, .shiny-data-grid th { white-space: nowrap; }
.shiny-data-grid .num-tramo { border-bottom: 1px dotted var(--ink6); cursor: help; }
"""

def interfaz(request):
    en = request.query_params.get("lang") == "en"
    tramos_ui = {t: V(t, en) for t in TRAMOS}
    return ui.page_sidebar(
        ui.sidebar(
            ui.div({"class": "eyebrow", "style": "color:#3de0a2"}, L(en, "Filtros", "Filters")),
            ui.input_radio_buttons("metal", "Metal", {k: f"{k} · {V(v, en).lower()}" for k, v in METALES.items()},
                                   selected="As"),
            ui.input_checkbox_group("tramos", L(en, "Tramos del Rímac", "Rímac reaches"), tramos_ui, selected=TRAMOS),
            ui.input_switch("afluentes", L(en, "Incluir afluentes (río Blanco, Qda. Parac, río Santa Eulalia)",
                                           "Include tributaries (Blanco River, Parac Creek, Santa Eulalia River)"), True),
            ui.input_checkbox_group("epoca", L(en, "Época", "Season"),
                                    {"lluvias": L(en, "Lluvias (dic. a abr.)", "Wet season (Dec to Apr)"),
                                     "estiaje": L(en, "Estiaje (may. a nov.)", "Dry season (May to Nov)")},
                                    selected=["lluvias", "estiaje"], inline=True),
            ui.input_slider("anios", L(en, "Años", "Years"), min=int(R.fecha.dt.year.min()), max=int(R.fecha.dt.year.max()),
                            value=(int(R.fecha.dt.year.min()), int(R.fecha.dt.year.max())), sep=""),
            ui.input_switch("evento", L(en, f"Incluir la supervisión del 14{NB}feb{NB}2024 (km{NB}27)",
                                        f"Include the supervision of 14{NB}Feb{NB}2024 (km{NB}27)"), True),
            ui.div({"class": "help"}, L(en, "Diez muestras de un mismo día que concentran los máximos de Pb, Fe, Cd, Mn y As.",
                                        "Ten samples from a single day that hold the maxima for Pb, Fe, Cd, Mn and As.")),
            width=300,
        ),
        ui.head_content(ui.tags.script(JS_IDIOMA), ui.tags.script(JS), ui.tags.script(src=PLOTLYJS)),
        ui.tags.style(CSS),
        ui.div(
            ui.div({"class": "eyebrow"}, L(en, "Laboratorio M&T · Caso 1", "M&T Lab · Case 1")),
            ui.h2(L(en, "Explorador del Rímac", "Rímac explorer"), style="margin:.15rem 0 .2rem"),
            ui.p(L(en, "Calidad del agua frente al ECA 1A2, de la cordillera a La Atarjea. Haz clic en una estación para ver su serie.",
                   "Water quality against ECA 1A2, from the Andes to La Atarjea. Click a station to see its series."),
                 class_="bajada"),
        ),
        ui.layout_columns(ui.output_ui("kpi1"), ui.output_ui("kpi2"), ui.output_ui("kpi3"), ui.output_ui("kpi4"),
                          col_widths=[3, 3, 3, 3]),
        ui.layout_columns(
            ui.card(ui.card_header(L(en, "Mapa · % de resultados del metal elegido que supera el ECA",
                                     "Map · % of results for the selected metal that exceed the ECA")),
                    ui.div(ui.div(ui.output_ui("mapa"), ubicacion(*UB_CAJA, en=en), class_="mapa-plot"), ley_mapa(en),
                           class_="mapa-caja"), full_screen=True),
            ui.card(ui.card_header(ui.output_text("titulo_serie")), ui.output_ui("serie"), ley_serie(en), full_screen=True),
            col_widths=[7, 5],
        ),
        ui.navset_card_tab(
            ui.nav_panel(L(en, "Cinta del río", "River strip"), ui.output_ui("cinta"),
                         ui.p(L(en, "Cauce del Rímac, cada 2 km. Celdas tenues: menos de 3 resultados; en blanco, sin datos. "
                                "Las líneas verticales marcan las confluencias de los afluentes, que son los límites entre "
                                "tramos, y el fin del cauce analizado en La Atarjea. Pasa el cursor para ver el detalle.",
                                "Rímac main channel, every 2 km. Faint cells: fewer than 3 results; blank, no data. "
                                "The vertical lines mark the tributary confluences, which are the boundaries between "
                                "reaches, and the end of the analysed main channel at La Atarjea. Hover to see the detail."),
                              class_="fuente"), value="cinta"),
            ui.nav_panel(L(en, "Veces el ECA", "Multiples of the ECA"), ui.output_ui("veces"),
                         ui.p(L(en, "Cada punto es un resultado detectado, en veces el ECA (escala logarítmica); en rojo, los que superan. "
                                "Incluye cauce y afluentes según los filtros. Pasa el cursor para ver estación, fecha y expediente.",
                                "Each dot is a detected result, in multiples of the ECA (logarithmic scale); in red, those that exceed it. "
                                "Includes main channel and tributaries according to the filters. Hover to see station, date and case file."),
                              class_="fuente"), value="veces"),
            ui.nav_panel(L(en, "Mezcla", "Mixture"), ui.output_ui("mezcla"),
                         ui.p(L(en, "Cuántos de los seis metales superan el ECA a la vez en cada muestra del cauce (estación y fecha con "
                                "al menos cinco metales analizados). Con asterisco, rayados y atenuados, tramos con menos de "
                                "10 muestras.",
                                "How many of the six metals exceed the ECA at once in each main-channel sample (station and date with "
                                "at least five metals analysed). Marked with an asterisk, hatched and faded: reaches with fewer than "
                                "10 samples."), class_="fuente"), value="mezcla"),
            ui.nav_panel(L(en, "Tendencias", "Trends"),
                         ui.layout_columns(
                             ui.div(ui.input_radio_buttons("tramo_t", L(en, "Tramo", "Reach"), tramos_ui, selected=TRAMOS[1]),
                                    ui.output_ui("lectura_t"), class_="tramos-t"),
                             ui.div(ui.output_ui("tendencia"), ley_tend(en)),
                             col_widths={"md": (5, 7), "xxl": (4, 8)}),
                         ui.output_ui("tabla_t"),
                         ui.p(L(en, "Kendall regional estacional (estación × época) con los resultados bajo el límite de detección como "
                                "intervalos; se exige que coincida con Kendall estacional sobre la mediana por campaña. Pendiente de "
                                "Theil-Sen con intervalo de Gilbert al 90 %. Se calcula con todos los datos: no depende de los filtros.",
                                "Regional seasonal Kendall test (station × season) with results below the detection limit treated as "
                                "intervals; it must agree with the seasonal Kendall test on the median per campaign. Theil-Sen slope "
                                "with a 90% Gilbert interval. Calculated with all the data: it does not depend on the filters."),
                              class_="fuente"), value="tendencias"),
            ui.nav_panel(L(en, "Tabla y descarga", "Table and download"),
                         ui.div(ui.download_button("descargar", L(en, "Descargar CSV filtrado", "Download filtered CSV"),
                                                   class_="btn-sm"),
                                ui.output_text("n_filas", inline=True), style="display:flex;gap:1rem;align-items:center;margin:.5rem 0"),
                         ui.output_data_frame("tabla"),
                         ui.p(L(en, "Resultados de los seis metales con los filtros de la izquierda. En la columna Tramo, pasa el "
                                "cursor por el número para ver su nombre. El CSV usa punto decimal e incluye la fuente y los "
                                "filtros aplicados.",
                                "Results for the six metals with the filters on the left. In the Reach column, hover over the "
                                "number to see its name. The CSV uses a decimal point and includes the source and the "
                                "filters applied."), class_="fuente"), value="tabla"),
        ),
        ui.p(L(en, FUENTE, FUENTE_EN), class_="fuente"),
        title=L(en, "Explorador del Rímac · M&T", "Rímac explorer · M&T"),
        window_title=L(en, "Explorador · Calidad del agua en el Rímac · M&T", "Explorer · Water quality in the Rímac · M&T"),
        lang="en" if en else "es",
        fillable=False,
    )


def server(input, output, session):
    with reactive.isolate():
        en = "lang=en" in (session.input[".clientdata_url_search"]() or "")

    def c_(x, d=0):
        return coma(x, d, en)

    def p_(x, d=0):
        return pct(x, d, en)

    def m_(nombre):  # nombre del metal en minúscula para frases
        return V(nombre, en).lower()

    FECHA = "%d %b %Y" if en else "%d-%m-%Y"

    def n_en(n, uno, varios):  # «1 result», «3 results» (en español el texto no cambia)
        return f"{n} {uno if n == 1 else varios}"
    elegida = reactive.value(EST_DEFECTO)
    por_defecto = reactive.value(True)

    @reactive.effect
    @reactive.event(input.estacion)
    def _clic():
        elegida.set(str(input.estacion()))
        por_defecto.set(False)

    @reactive.calc
    def filtrado():
        d = R[R.fecha.dt.year.between(*input.anios()) & R.epoca.isin(input.epoca())]
        ok = d.tramo_rel.isin(input.tramos())
        if input.afluentes():
            ok |= d.tramo_rel.isin(AFLUENTES)
        d = d[ok]
        if not input.evento():
            d = d[~d.evento_2024]
        return d

    @reactive.calc
    def del_metal():
        return filtrado()[filtrado().param == METALES[input.metal()]]

    # ---------- indicadores ----------
    def kpi(valor, texto):
        return ui.div({"class": "kpi"}, ui.tags.b(valor), ui.tags.span(texto))

    @render.ui
    def kpi1():
        return kpi(c_(len(del_metal())), L(en, f"resultados de {m_(METALES[input.metal()])}",
                                            f"{m_(METALES[input.metal()])} results"))

    @render.ui
    def kpi2():
        d = del_metal()
        return kpi(p_(100 * (d.estado == 'supera').mean()) if len(d) else "–", L(en, "superan el ECA", "exceed the ECA"))

    @render.ui
    def kpi3():
        d = del_metal()
        return kpi(f"{c_(d.veces.max(), 0 if len(d) and d.veces.max() >= 10 else 1) if len(d) else '–'}×",
                   L(en, "peor resultado, en veces el ECA", "worst result, in multiples of the ECA"))

    @render.ui
    def kpi4():
        return kpi(c_(del_metal().est.nunique()), L(en, "estaciones con datos", "stations with data"))

    # ---------- mapa ----------
    @render.ui
    def mapa():  # no lee filtros: se dibuja una sola vez
        rb = CAP["relieve"]
        f = go.Figure()
        f.add_layout_image(source=RELIEVE, xref="x", yref="y", x=rb["x0"], y=rb["y1"], sizex=rb["x1"] - rb["x0"],
                           sizey=rb["y1"] - rb["y0"], sizing="stretch", layer="below")
        ax, ay = zip(*CAP["ambito"])
        f.add_scatter(x=ax, y=ay, mode="lines", line=dict(color=INK, width=1.2), hoverinfo="skip", name=L(en, "ámbito", "study area"))
        x, y = junta(CAP["lima"])
        f.add_scatter(x=x, y=y, mode="lines", line=dict(color=NEUTRO, width=1.4, dash="dash"), hoverinfo="skip")
        for af in CAP["afluentes"]:
            x, y = junta(af["lineas"])
            f.add_scatter(x=x, y=y, mode="lines", line=dict(color=AGUA, width=1.6), hoverinfo="text",
                          hovertext=V(af["nombre"], en))
        x, y = junta(CAP["rimac"])
        f.add_scatter(x=x, y=y, mode="lines", line=dict(color=RIO, width=3), hoverinfo="text", hovertext=L(en, "río Rímac", "Rímac River"))
        cf = CAP["confluencias"]
        f.add_scatter(x=[c["lon"] for c in cf], y=[c["lat"] for c in cf], mode="markers",
                      marker=dict(size=10, color=FONDO, line=dict(color=INK, width=2)), hoverinfo="text",
                      hovertext=[f"{L(en, 'Confluencia', 'Confluence')}: {V(c['nombre'], en)} · km {c_(c['km'], 1)}" for c in cf])
        # nombre de cada afluente: (fracción del trazo desde la confluencia, desplazamiento x/y en px, anclaje)
        sitio_afl = {"Río Santa Eulalia": (0.3, -8, 0, "right"), "Qda. Parac": (0.55, 8, -8, "left"),
                     "Río Blanco": (0.5, 8, 4, "left")}  # arriba del mapa de ubicación
        for af in CAP["afluentes"]:
            ln = max(af["lineas"], key=len)
            fr, sx, sy, an = sitio_afl.get(af["nombre"], (0.5, 0, 0, "center"))
            fin = ln if np.hypot(ln[-1][0] - af_conf(af["nombre"])[0], ln[-1][1] - af_conf(af["nombre"])[1]) < \
                np.hypot(ln[0][0] - af_conf(af["nombre"])[0], ln[0][1] - af_conf(af["nombre"])[1]) else ln[::-1]
            q = fin[::-1][int(fr * (len(fin) - 1))]  # desde la confluencia hacia la naciente
            corto = {"Río Blanco": "Blanco R.", "Qda. Parac": "Parac Cr.", "Río Santa Eulalia": "Santa Eulalia R."}
            nom = corto.get(af["nombre"], af["nombre"]) if en else af["nombre"]  # en el mapa, abreviado como «Qda.»
            f.add_annotation(x=q[0], y=q[1], text=f"<i>{nom}</i>", showarrow=False, xshift=sx, yshift=sy,
                             xanchor=an, font=dict(size=12, color=AFL_T), bgcolor="rgba(255,255,255,0.6)")
        for b_, (bx, by) in zip(CAP["numeros"], [(-16, 4), (-20, -10), (0, 14), (0, 14)]):
            f.add_annotation(x=b_["lon"], y=b_["lat"], text=f"<b>{b_['n']}</b>", showarrow=False, xshift=bx, yshift=by,
                             font=dict(size=11, color="#ffffff"), bgcolor=RIO, borderpad=3,
                             hovertext=V(TRAMOS[b_["n"] - 1], en))
        pb = CAP["pueblos"]
        # en la cabecera, Casapalca y San Mateo se rotulan aparte, con línea guía, para no pisarse con las estaciones
        guia = {"Casapalca": (-50, -40, "right"), "San Mateo": (-70, -30, "right")}
        f.add_scatter(x=[p["lon"] for p in pb], y=[p["lat"] for p in pb], mode="markers+text",
                      marker=dict(symbol="square", size=6, color=INK),
                      text=["" if p["nombre"] in guia else p["nombre"] for p in pb],
                      textposition="middle right", textfont=dict(size=11, color=INK), hoverinfo="skip")
        for p in pb:
            if p["nombre"] in guia:
                gx, gy, an = guia[p["nombre"]]
                f.add_annotation(x=p["lon"], y=p["lat"], text=p["nombre"], showarrow=True, ax=gx, ay=gy, arrowhead=0,
                                 arrowwidth=1, arrowcolor=INK, standoff=4, xanchor=an, font=dict(size=11, color=INK),
                                 bgcolor="rgba(255,255,255,0.6)")
        at = CAP["atarjea"]
        f.add_scatter(x=[at["lon"]], y=[at["lat"]], mode="markers+text", marker=dict(symbol="diamond", size=10, color=INK),
                      text=[f"La Atarjea · km {c_(CAP['km_cat3'])}"], textposition="bottom right",
                      textfont=dict(size=11, color=INK), hoverinfo="skip")
        # estaciones: la última traza, la actualiza el efecto de abajo
        f.add_scatter(x=E.lon, y=E.lat, mode="markers", customdata=E.est, hoverinfo="text", name=L(en, "estaciones", "stations"),
                      marker=dict(size=9, color="#d9d7cf", line=dict(color=INK, width=0.8)))
        base(f, 420, en, showlegend=False, margin=dict(l=0, r=0, t=0, b=0), dragmode="pan")
        f.update_xaxes(range=MAPA_X, visible=False)
        f.update_yaxes(range=MAPA_Y, visible=False, scaleanchor="x", scaleratio=ESC_Y)
        return html(f, POST_MAPA, barra=True)

    def af_conf(nombre):
        c = next((c for c in CAP["confluencias"] if c["nombre"] == nombre), None)
        return (c["lon"], c["lat"]) if c else (0, 0)

    @reactive.effect
    async def pintar_estaciones():
        d = del_metal()
        g = d.groupby("est").agg(n=("estado", "size"), sup=("estado", lambda s: (s == "supera").mean()),
                                 fechas=("fecha", "nunique"), vmax=("veces", "max"))
        m = E.join(g, on="est")
        col, size, txt, borde = [], [], [], []
        sel = elegida()
        for r in m.itertuples():
            if pd.isna(r.n):
                col.append(FONDO); size.append(7); borde.append(NEUTRO)
                txt.append(f"<b>{r.codigo}</b><br>{L(en, 'sin resultados con estos filtros', 'no results with these filters')}")
                continue
            k = clase(r.sup)
            col.append(CLASES[k][1]); size.append(8 + min(r.n, 40) ** 0.5 * 1.6)
            borde.append(SEÑAL if r.est == sel else INK)
            km = (L(en, f"km {c_(r.km_cauce, 1)} del cauce", f"main channel km {c_(r.km_cauce, 1)}")
                  if pd.notna(r.km_cauce) else V(r.ubicacion, en))
            txt.append(f"<b>{r.codigo}</b> · {km}<br>{V(METALES[input.metal()], en)}: "
                       + L(en, f"{int(r.n)} resultados en {int(r.fechas)} fechas<br>superan el ECA: {p_(100 * r.sup)} · "
                               f"máx. {c_(r.vmax, 1)}×",
                           f"{n_en(int(r.n), 'result', 'results')} on {n_en(int(r.fechas), 'date', 'dates')}<br>"
                           f"exceeding the ECA: {p_(100 * r.sup)} · "
                           f"max. {c_(r.vmax, 1)}×"))
        await session.send_custom_message("estaciones", {
            "color": col, "size": [float(x) for x in size], "borde": borde,
            "ancho": [3 if b == SEÑAL else 0.8 for b in borde], "txt": txt})

    # ---------- serie de la estación elegida ----------
    @render.text
    def titulo_serie():
        s = elegida()
        if s is None:
            return L(en, "Serie · elige una estación en el mapa", "Series · choose a station on the map")
        r = E[E.est == s].iloc[0]
        km = f" · km {c_(r.km_cauce, 1)}" if pd.notna(r.km_cauce) else ""
        nota = L(en, " · la serie más larga", " · the longest series") if por_defecto() else ""
        return f"{L(en, 'Serie', 'Series')} · {r.codigo}{km} · {m_(METALES[input.metal()])}{nota}"

    @render.ui
    def serie():
        f = base(go.Figure(), 420, en, margin=dict(l=10, r=10, t=10, b=10), showlegend=False)
        s = elegida()
        d = del_metal()
        d = d[d.est == s] if s is not None else d.iloc[0:0]
        if d.empty:
            f.add_annotation(text=L(en, "Elige una estación en el mapa.", "Choose a station on the map.") if s is None
                             else L(en, "Sin resultados con estos filtros.", "No results with these filters."),
                             showarrow=False, font=dict(size=14, color=INK6), x=0.5, y=0.5, xref="paper", yref="paper")
            f.update_xaxes(visible=False); f.update_yaxes(visible=False)
            return html(f)
        eca = d.eca_valor.iloc[0]
        det, cen = d[~d.censurado], d[d.censurado]
        linea_eca(f, eca, en)
        f.add_scatter(x=det.fecha.dt.strftime("%Y-%m-%d"), y=det.valor, mode="markers",
                      marker=dict(size=9, color=np.where(det.estado == "supera", ROJO, NEUTRO),
                                  line=dict(color=FONDO, width=1)),
                      hovertemplate="%{x|" + FECHA + "}<br>%{y:.4f}" + NB + "mg/L<extra></extra>")
        if len(cen):
            f.add_scatter(x=cen.fecha.dt.strftime("%Y-%m-%d"), y=cen.valor, mode="markers",
                          marker=dict(size=9, symbol="triangle-down-open", color=NEUTRO),
                          hovertemplate="%{x|" + FECHA + "}<br>" + L(en, "bajo el límite de detección", "below the detection limit")
                          + " (< %{y:.4f}" + NB + "mg/L)<extra></extra>")
        # el rango siempre incluye el ECA, con aire arriba y abajo
        eje_log(f, min(d.valor.min(), eca), max(d.valor.max(), eca), L(en, "mg/L (escala logarítmica)", "mg/L (logarithmic scale)"))
        f.update_xaxes(type="date", gridcolor=GRID, tickformat="%Y")
        return html(f)

    # ---------- cinta del río ----------
    @render.ui
    def cinta():
        W = 2.0
        d = filtrado()
        d = d[d.ubicacion.eq("cauce del Rímac")].copy()
        d["celda"] = (d.km_cauce // W).astype(int)
        km_fin = CAP["km_cat3"]
        n_cel = int(km_fin // W) + 1
        orden = list(METALES.values())
        f = go.Figure()
        for c in CAP["confluencias"]:  # debajo de las celdas: se ven en los huecos
            f.add_vline(x=c["km"], line=dict(color=INK6, width=1), layer="below")
        f.add_vline(x=km_fin, line=dict(color=INK6, width=1), layer="below")
        for tenue in (False, True):
            z = np.full((len(orden), n_cel), None, dtype=object)  # None: celda sin muestras (JSON no admite NaN)
            hv = np.full((len(orden), n_cel), "", dtype=object)
            for i, m in enumerate(orden):
                g = d[d.param == m].groupby("celda").agg(n=("estado", "size"), sup=("estado", lambda s: (s == "supera").mean()),
                                                         f=("fecha", "nunique"))
                for c, r in g.iterrows():
                    if c < n_cel and ((r.n < 3) == tenue):
                        z[i, c] = clase(r.sup)
                        hv[i, c] = L(en, f"<b>{m}</b> · km {int(c * W)} a {int(c * W + W)}<br>{int(r.n)} resultados en "
                                         f"{int(r.f)} fechas<br>superan el ECA: {p_(100 * r.sup)}",
                                     f"<b>{V(m, en)}</b> · km {int(c * W)} to {int(c * W + W)}<br>"
                                     f"{n_en(int(r.n), 'result', 'results')} on {n_en(int(r.f), 'date', 'dates')}<br>"
                                     f"exceeding the ECA: {p_(100 * r.sup)}")
            f.add_heatmap(z=z, x=np.arange(n_cel) * W + W / 2, y=[SIMB[m] for m in orden], zmin=-0.5, zmax=4.5,
                          colorscale=ESCALA,
                          showscale=False, xgap=2, ygap=4, opacity=0.4 if tenue else 1, text=hv,
                          hovertemplate="%{text}<extra></extra>", hoverongaps=False)
        # nombres de las confluencias: río Blanco (km 21,5) y Parac (km 29,4) están cerca, se abren hacia los lados
        lado = {"Río Blanco": ("right", -3), "Qda. Parac": ("left", 3)}
        for c in CAP["confluencias"]:
            an, sx = lado.get(c["nombre"], ("center", 0))
            f.add_annotation(x=c["km"], y=1.0, yref="paper", text=f"<i>{V(c['nombre'], en)}</i>", showarrow=False,
                             xanchor=an, xshift=sx, font=dict(size=11, color=AFL_T), yanchor="bottom", yshift=4)
        f.add_annotation(x=km_fin, y=1.0, yref="paper", text="La Atarjea", showarrow=False, xanchor="right", xshift=-3,
                         font=dict(size=11, color=INK), yanchor="bottom", yshift=4)
        for lab, colr in clases(en):
            f.add_scatter(x=[None], y=[None], mode="markers", marker=dict(symbol="square", size=12, color=colr),
                          name=lab, showlegend=True)
        f.add_scatter(x=[None], y=[None], mode="markers", showlegend=True,
                      name=L(en, "tenue: menos de 3 resultados", "faint: fewer than 3 results") + NB + NB,
                      marker=dict(symbol="square", size=12, color=CLASES[3][1], opacity=0.4))
        f.add_scatter(x=[None], y=[None], mode="markers", name=L(en, "sin datos", "no data"), showlegend=True,
                      marker=dict(symbol="square-open", size=11, color=NEUTRO, line=dict(width=1.2)))
        sel = input.metal()
        f.update_yaxes(autorange="reversed", tickfont=dict(size=13, color=INK), showgrid=False, zeroline=False,
                       ticktext=[f"<b>{s}</b>" if s == sel else s for s in METALES], tickvals=list(METALES))
        f.update_xaxes(range=[0, km_fin + 1], tickvals=list(range(0, 120, 20)),
                       ticktext=[f"km {k}" for k in range(0, 120, 20)], showgrid=False, zeroline=False)
        base(f, 340, en, margin=dict(l=10, r=10, t=30, b=10),
             legend=dict(orientation="h", y=-0.14, x=0, font=dict(size=11), itemclick=False, itemdoubleclick=False))
        return html(f)

    # ---------- veces el ECA ----------
    @render.ui
    def veces():
        todos = filtrado()  # el % que supera usa todos los resultados, también los bajo el límite de detección
        d = todos[~todos.censurado].copy()
        orden = list(METALES.values())
        f = go.Figure()
        f.add_vrect(x0=-4, x1=0, fillcolor="#f5f4f0", line_width=0, layer="below")
        sel = METALES[input.metal()]
        for i, m in enumerate(orden):
            g = d[d.param == m]
            if g.empty:
                continue
            jit = (np.random.default_rng(i).uniform(-0.3, 0.3, len(g)))
            sup = g.estado.eq("supera").to_numpy()
            op = 0.75 if m == sel else 0.35
            f.add_scatter(x=np.log10(g.veces), y=i + jit, mode="markers",
                          marker=dict(size=8 if m == sel else 6, color=np.where(sup, ROJO, NEUTRO), opacity=op,
                                      line=dict(width=0)),
                          text=[f"<b>{V(m, en)}</b> · {COD.get(e, e)}<br>{fe.strftime(FECHA)} · {num(float(f'{v:.4g}'), en)}{NB}mg/L · "
                                f"{num(float(f'{r:.3g}'), en)}× {L(en, 'el ECA', 'the ECA')}<br>{V(t, en)}"
                                + (f"<br>{L(en, 'exp.', 'case file')} {x}" if pd.notna(x) else "")
                                for e, fe, v, r, t, x in zip(g.est, g.fecha, g.valor, g.veces, g.tramo_rel, g.expediente)],
                          hovertemplate="%{text}<extra></extra>")
            top = g.loc[g.veces.idxmax()]
            f.add_annotation(x=np.log10(top.veces), y=i, text=f"<b>{c_(top.veces, 0 if top.veces >= 10 else 1)}×</b>",
                             showarrow=False, xshift=26, font=dict(size=12, color=INK))
            f.add_annotation(x=1.0, xref="paper", y=i, text=p_(100 * todos[todos.param == m].estado.eq('supera').mean()),
                             showarrow=False, xanchor="left", font=dict(size=12, color=INK))
        f.add_vline(x=0, line=dict(color=INK, width=1.2))
        f.add_annotation(x=0, y=-0.75, text="ECA 1A2", showarrow=False, xanchor="left", xshift=4, font=dict(size=11, color=INK))
        f.add_annotation(x=1.0, xref="paper", y=-0.75, text=L(en, "supera", "exceed"), showarrow=False, xanchor="left", font=dict(size=10, color=INK6))
        f.update_yaxes(tickvals=list(range(len(orden))), autorange="reversed",
                       ticktext=[f"<b>{V(m, en)}</b>" if m == sel else V(m, en) for m in orden], tickfont=dict(size=13, color=INK),
                       showgrid=False, zeroline=False)
        f.update_xaxes(tickvals=[-2, -1, 0, 1, 2], ticktext=["1/100", "1/10", "1×", "10×", "100×"], range=[-2.7, 2.9],
                       gridcolor=GRID, zeroline=False,
                       title_text=L(en, "veces el ECA (escala logarítmica)", "multiples of the ECA (logarithmic scale)"))
        base(f, 430, en, margin=dict(l=10, r=60, t=20, b=10), showlegend=False)
        return html(f)

    # ---------- mezcla ----------
    @render.ui
    def mezcla():
        d = filtrado()
        d = d[d.ubicacion.eq("cauce del Rímac")]
        mu = d.groupby(["est", "fecha"]).agg(k=("estado", lambda s: int((s == "supera").sum())),
                                            tramo=("tramo_rel", "first"), np_=("param", "nunique"))
        mu = mu[mu.np_ >= 5]
        f = go.Figure()
        tramos = [t for t in TRAMOS if t in input.tramos()]
        nn = mu.tramo.value_counts()
        pocos = [nn.get(t, 0) < 10 for t in tramos]
        etiq = [f"{V(t, en)}{' *' if p else ''}<br><span style='font-size:11px'>{c_(nn.get(t, 0))} "
                f"{L(en, 'muestras', 'samples')}</span>" for t, p in zip(tramos, pocos)]
        labs = (["none", "1 metal", "2 metals", "3 metals", "4 or more"] if en else
                ["ninguno", "1 metal", "2 metales", "3 metales", "4 o más"])
        for k in range(5):
            pc, txt = [], []
            for t in tramos:
                g = mu[mu.tramo == t]
                c = int((g.k.clip(upper=4) == k).sum())
                pc.append(100 * c / len(g) if len(g) else 0)
                txt.append(f"{V(t, en)}<br>{labs[k]}: {c} {L(en, 'de', 'of')} {len(g)} {L(en, 'muestras', 'samples')} ({p_(pc[-1])})")
            f.add_bar(y=tramos, x=pc, orientation="h", name=labs[k],
                      marker=dict(color=CLASES[k][1], line=dict(color=FONDO, width=2),
                                  opacity=[0.45 if p else 1 for p in pocos],
                                  pattern=dict(shape=["/" if p else "" for p in pocos], fgcolor="#ffffff",
                                               fgopacity=0.7, size=7, solidity=0.25)),
                      text=[p_(v) if v >= 7 else "" for v in pc], textposition="inside", insidetextanchor="middle",
                      textfont=dict(color="#ffffff" if k >= 2 else TINTA_FIJA, size=12), hovertext=txt, hoverinfo="text")
        base(f, 380, en, barmode="stack", margin=dict(l=10, r=10, t=40, b=10), bargap=0.35,
             legend=dict(orientation="h", y=1.1, x=0, font=dict(size=11), traceorder="normal", itemclick=False,
                         itemdoubleclick=False))
        f.update_xaxes(range=[0, 100], visible=False)
        f.update_yaxes(autorange="reversed", tickfont=dict(size=13, color=INK), tickvals=tramos, ticktext=etiq)
        return html(f)

    # ---------- tendencias ----------
    @reactive.calc
    def fila_t():
        r = TEND[(TEND.tramo == input.tramo_t()) & (TEND.param == METALES[input.metal()])]
        return r.iloc[0] if len(r) else None

    CLASE_LEC = {"sube": "lec-sube", "baja": "lec-baja", "sin tendencia detectable": "lec-sin",
                 "datos insuficientes": "lec-ins"}

    @render.ui
    def lectura_t():
        r = fila_t()
        if r is None:
            return ui.p(L(en, "Sin datos para este tramo.", "No data for this reach."), class_="fuente")
        det = []
        if pd.notna(r.sen_pct_anio):
            v_ = f"{'+' if r.sen_pct_anio > 0 else ''}{c_(r.sen_pct_anio, 1)}"
            det.append(ui.p(L(en, f"Pendiente: {v_}{NB}% al año", f"Slope: {v_}% per year")))
        if pd.notna(r.ic_bajo):
            a_, b_ = c_(r.ic_bajo, 1), f"{'+' if r.ic_alto > 0 else ''}{c_(r.ic_alto, 1)}"
            det.append(ui.p(L(en, f"Intervalo al 90 %: {a_} a {b_}{NB}% al año", f"90% interval: {a_} to {b_}% per year")))
        det.append(ui.p(L(en, f"{int(r.campanas)} campañas, {int(r.anio_ini)}–{int(r.anio_fin)} · "
                              f"{p_(r.pct_censurado)} bajo el límite de detección",
                          f"{int(r.campanas)} campaigns, {int(r.anio_ini)}–{int(r.anio_fin)} · "
                          f"{p_(r.pct_censurado)} below the detection limit"), class_="fuente"))
        return ui.div(ui.h4(V(r.lectura, en).capitalize(), class_=CLASE_LEC.get(r.lectura, ""),
                            style="font-family:Sora;margin:.6rem 0 .4rem"), *det)

    @render.ui
    def tendencia():
        m = METALES[input.metal()]
        d = R[(R.tramo_rel == input.tramo_t()) & (R.param == m)]
        n_tramo = input.tramo_t().split(" · ")[0]
        f = base(go.Figure(), 360, en, margin=dict(l=10, r=10, t=40, b=10), showlegend=False,
                 title=dict(text=f"{V(m, en)} · {L(en, 'tramo', 'reach')} {n_tramo}", x=0, xref="paper", y=0.98, yanchor="top",
                            font=dict(family="Sora", size=14, color=INK)))
        if d.empty:
            f.add_annotation(text=L(en, "Sin resultados en este tramo.", "No results in this reach."), showarrow=False, x=0.5, y=0.5, xref="paper", yref="paper")
            return html(f)
        det = d[~d.censurado]
        camp = det.groupby("fecha").valor.median().reset_index()
        cen = d[d.censurado & ~d.fecha.isin(camp.fecha)].groupby("fecha").valor.max().reset_index()
        eca = d.eca_valor.iloc[0]
        linea_eca(f, eca, en)
        f.add_scatter(x=camp.fecha.dt.strftime("%Y-%m-%d"), y=camp.valor, mode="markers",
                      marker=dict(size=8, color=np.where(camp.valor > eca, ROJO, NEUTRO), line=dict(color=FONDO, width=1)),
                      hovertemplate="%{x|" + FECHA + "}<br>" + L(en, "mediana de la campaña", "campaign median")
                      + ": %{y:.4g}" + NB + "mg/L<extra></extra>")
        if len(cen):
            f.add_scatter(x=cen.fecha.dt.strftime("%Y-%m-%d"), y=cen.valor, mode="markers",
                          marker=dict(size=8, symbol="triangle-down-open", color=NEUTRO),
                          hovertemplate="%{x|" + FECHA + "}<br>" + L(en, "todo bajo el límite de detección",
                                                                      "all below the detection limit") + "<extra></extra>")
        r = fila_t()
        if r is not None and pd.notna(r.sen_mg_L_anio) and len(camp) > 1:
            t = camp.fecha.dt.year + (camp.fecha.dt.dayofyear - 1) / 365.25
            b = np.median(camp.valor - r.sen_mg_L_anio * t)
            tt = np.array([t.min(), t.max()])
            yy = np.clip(b + r.sen_mg_L_anio * tt, camp.valor.min() / 3, None)
            xs = [f"{int(x)}-{1 + int((x % 1) * 12):02d}-01" for x in tt]
            # misma condición que el veredicto (columna lectura de tendencias.csv): solo «sube» o «baja» va continua
            sig = r.lectura in ("sube", "baja")
            estilo = dict(color={"sube": ROJO_T, "baja": SEÑAL}[r.lectura], width=2.5) if sig else \
                dict(color=NEUTRO, width=2, dash="dash")
            f.add_scatter(x=xs, y=yy, mode="lines", line=estilo, hoverinfo="skip")
        vis = pd.concat([camp.valor, cen.valor])
        eje_log(f, min(vis.min(), eca), max(vis.max(), eca), L(en, "mediana por campaña, mg/L", "median per campaign, mg/L"))
        f.update_xaxes(type="date", tickformat="%Y", gridcolor=GRID)
        return html(f)

    @render.ui
    def tabla_t():
        t = TEND[TEND.param.isin(METALES.values())]
        filas = []
        for m in METALES.values():
            celdas = [ui.tags.td(ui.tags.b(SIMB[m]) if m == METALES[input.metal()] else SIMB[m])]
            for tr_ in TRAMOS:
                r = t[(t.tramo == tr_) & (t.param == m)]
                lec = r.lectura.iloc[0] if len(r) else "datos insuficientes"
                celdas.append(ui.tags.td(V(lec, en), class_=CLASE_LEC.get(lec, "lec-sin")))
            filas.append(ui.tags.tr(*celdas))
        return ui.tags.table(ui.tags.thead(ui.tags.tr(ui.tags.th("Metal"), *[ui.tags.th(V(t_, en)) for t_ in TRAMOS])),
                             ui.tags.tbody(*filas), class_="table table-sm tabla-t", style="font-size:.85rem;margin-top:1rem")

    # ---------- tabla y descarga ----------
    @reactive.calc
    def tabla_df():  # nombres técnicos y punto decimal: es lo que va al CSV (en inglés, nombres y valores en inglés)
        d = filtrado().sort_values(["fecha", "est", "param"], ascending=[False, True, True])
        t = pd.DataFrame({
            "estación": d.est.map(COD), "fecha": d.fecha.dt.strftime("%Y-%m-%d"), "tramo": d.tramo_rel,
            "km": d.km_cauce.round(1), "época": d.epoca, "metal": d.param,
            "valor_mg_L": np.where(d.censurado, "<" + d.valor.astype(str), d.valor.astype(str)),
            "eca_mg_L": d.eca_valor, "veces_eca": d.veces.round(2), "estado": d.estado, "expediente": d.expediente})
        if en:
            for c in ("tramo", "época", "metal", "estado"):
                t[c] = t[c].map(lambda x: V(x, True))
            t = t.rename(columns={"estación": "station", "fecha": "date", "tramo": "reach", "época": "season",
                                  "valor_mg_L": "value_mg_L", "veces_eca": "multiples_of_eca", "estado": "status",
                                  "expediente": "case_file"})
        return t

    @render.text
    def n_filas():
        return f"{c_(len(tabla_df()))} {L(en, 'resultados', 'results')}"

    @render.data_frame
    def tabla():
        t = tabla_df().copy()  # copia: el calc lo comparte con la descarga
        t.columns = ["estación", "fecha", "tramo", "km", "época", "metal", "valor_mg_L", "eca_mg_L", "veces_eca",
                     "estado", "expediente"]
        # en pantalla: cabeceras legibles, coma decimal (punto en inglés) y el tramo como número (nombre completo al
        # pasar el cursor)
        n_ = (lambda v: num(v, en))
        v = pd.DataFrame({
            L(en, "Estación", "Station"): t["estación"], L(en, "Fecha", "Date"): t.fecha,
            L(en, "Tramo", "Reach"): [ui.tags.span(x.split(" · ")[0], title=x, class_="num-tramo") if x[:1].isdigit()
                                      else ui.tags.span(L(en, "af.", "trib."), title=x, class_="num-tramo") for x in t.tramo],
            "km": t.km.map(n_), L(en, "Época", "Season"): t["época"], "Metal": t.metal,
            L(en, "Valor (mg/L)", "Value (mg/L)"): t.valor_mg_L if en else t.valor_mg_L.str.replace(".", ",", regex=False),
            "ECA (mg/L)": t.eca_mg_L.map(n_), L(en, "Veces el ECA", "Multiples of the ECA"): t.veces_eca.map(n_),
            L(en, "Estado", "Status"): t.estado, L(en, "Expediente", "Case file"): t.expediente})
        return render.DataGrid(v, filters=True, height="520px", width="100%",
                               summary=L(en, "Filas {start} a {end} de {total}", "Rows {start} to {end} of {total}"))

    @render.download_button(filename=lambda: L(en, f"rimac_resultados_{input.metal()}_filtrado.csv",
                                                f"rimac_results_{input.metal()}_filtered.csv"))
    def descargar():
        b = io.StringIO()
        if en:
            b.write("# Rímac explorer · M&T Nature Intelligence\n")
            b.write("# Source: OEFA, surface water monitoring during supervisions (National Open Data Platform). "
                    "Comparison with ECA 1A2 of D.S. 004-2017-MINAM and ANA reaches (R.J. 056-2018-ANA). Exploratory figures.\n")
            b.write(f"# Filters: years {input.anios()[0]}-{input.anios()[1]}; season "
                    f"{', '.join(V(e, True) for e in input.epoca())}; reaches {', '.join(t.split(' · ')[0] for t in input.tramos())}; "
                    f"tributaries {'yes' if input.afluentes() else 'no'}; supervision 14-02-2024 "
                    f"{'included' if input.evento() else 'excluded'}\n")
            tabla_df().to_csv(b, index=False)
            yield b.getvalue()
            return
        b.write("# Explorador del Rímac · M&T Nature Intelligence\n")
        b.write("# Fuente: OEFA, monitoreo de agua superficial en supervisiones (Plataforma Nacional de Datos Abiertos). "
                "Comparación con el ECA 1A2 del D.S. 004-2017-MINAM y tramos de la ANA (R.J. 056-2018-ANA). Cifras exploratorias.\n")
        b.write(f"# Filtros: años {input.anios()[0]}-{input.anios()[1]}; época {', '.join(input.epoca())}; "
                f"tramos {', '.join(t.split(' · ')[0] for t in input.tramos())}; afluentes {'sí' if input.afluentes() else 'no'}; "
                f"supervisión 14-02-2024 {'incluida' if input.evento() else 'excluida'}\n")
        tabla_df().to_csv(b, index=False)
        yield b.getvalue()


app = App(interfaz, server)
