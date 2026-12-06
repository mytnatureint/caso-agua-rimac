"""Figuras del caso 1 · Río Rímac, con datos reales (primera corrida, cifras exploratorias).

Lee las salidas de scripts/pipeline/p1..p5.
Uso: python -I scripts/figuras/figuras.py datos/procesados datos/crudos figuras
Genera las figuras real_*.png y cifras.json.
Ámbito del relato: el Rímac y sus afluentes hasta el fin de la categoría 1A2 (km 114, a la altura de La Atarjea).
Relieve: teselas Copernicus GLO-30 de datos/crudos/dem.
Tipografías: IBM Plex Sans y JetBrains Mono de fuentes/ (SIL OFL 1.1).
"""
import json
import sys
from pathlib import Path

import geopandas as gpd
import matplotlib as mpl
import matplotlib.patheffects as pe
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib import font_manager as fm
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.lines import Line2D
from matplotlib.patches import Rectangle
from shapely.ops import substring, unary_union
import rasterio
from rasterio.enums import Resampling
from rasterio.features import geometry_mask
from rasterio.merge import merge

P, C, OUT = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
OUT.mkdir(parents=True, exist_ok=True)
_fuentes = [Path(__file__).resolve().parents[2] / "fuentes", Path.home() / "Library/Fonts"]
for f in (x for d in _fuentes if d.exists() for x in d.glob("*")):
    if any(k in f.name for k in ("Sora", "IBMPlexSans", "JetBrainsMono")):
        try:
            fm.fontManager.addfont(str(f))
        except Exception:
            pass
mpl.rcParams.update({"font.family": "IBM Plex Sans", "axes.edgecolor": "#757d74", "axes.labelcolor": "#56615a",
                     "xtick.color": "#56615a", "ytick.color": "#56615a", "axes.spines.top": False,
                     "axes.spines.right": False})
MONO = "JetBrains Mono"
HALO = [pe.withStroke(linewidth=3, foreground="#ffffff")]
MENOS = "−"

# Tokens de marca
INK, INK6, GRID = "#132019", "#56615a", "#e6e4dd"
OK, ALERT, NEUTRO = "#0e8050", "#ba3630", "#969a92"
CAT1A2, CAT3 = "#0075d2", "#a28300"  # categoría ECA del tramo
INFO, AGUA = "#305e8b", "#628fbc"
SURF100, LINE200 = "#f5f4f0", "#dcdad2"
SEQ = ["#d0faf6", "#b1e7e2", "#8ad4cd", "#56bfb6", "#04a69d", "#008a82", "#006c66", "#02524d", "#0a3835"]
PARAM_C = {"Arsénico": "#c66b00", "Manganeso": "#006c66", "Cadmio": "#0075d2"}
SIMB = {"Arsénico": "As", "Antimonio": "Sb", "Cadmio": "Cd", "Hierro": "Fe", "Manganeso": "Mn", "Plomo": "Pb", "Zinc": "Zn"}
UTM = 32718


def coma(x, d=0):
    return f"{x:,.{d}f}".replace(",", " ").replace(".", ",").replace("-", MENOS)


def pct(x, d=0):
    return f"{coma(x, d)}\u00a0%"


def fmt_log(v, _):
    return coma(v, 3 if v < 0.01 else 2 if v < 0.1 else 1 if v < 1 else 0)


# ---------- datos ----------
amb = gpd.read_file(P / "ambito_137554.gpkg").to_crs(4326)
tr = gpd.read_file(P / "tramos_rimac.gpkg").to_crs(4326)
cauce = gpd.read_file(P / "cauce_rimac.gpkg").to_crs(UTM)
est = gpd.read_file(P / "estaciones.gpkg")
cmp_ = pd.read_csv(P / "comparacion_eca.csv", parse_dates=["fecha"], low_memory=False)
cmp_ = cmp_[cmp_.estado != "en revisión"]
cmp_["tramo"] = cmp_.tramo.map(lambda v: str(int(v)) if pd.notna(v) else None)
# época: lluvias de diciembre a abril; estiaje de mayo a noviembre (régimen andino del Pacífico)
LLUVIAS = (12, 1, 2, 3, 4)
cmp_["epoca"] = np.where(cmp_.fecha.dt.month.isin(LLUVIAS), "lluvias", "estiaje")
er = json.loads((P / "estaciones_resumen.json").read_text())
CONF = {k: v for k, v in er["confluencias"].items() if k != "1375542"}  # sin la Qda. Jicamarca
L_CAUCE = cauce.km_ini.iloc[-1] + cauce.geometry.iloc[-1].length / 1000
u_cauce = unary_union(list(cauce.geometry))


def km_de(pt):
    t = min(cauce.itertuples(), key=lambda t: t.geometry.distance(pt))
    return t.km_ini + t.geometry.project(pt) / 1000


# inicio de la categoría 3 dentro del tramo 1375541
seg3 = tr[(tr.CODIGO_CA == "1375541") & tr.CATEGORIA.str.endswith("3")].to_crs(UTM).geometry
pts3 = [km_de(p) for g in seg3 for p in [gpd.points_from_xy([g.coords[0][0]], [g.coords[0][1]])[0],
                                          gpd.points_from_xy([g.coords[-1][0]], [g.coords[-1][1]])[0]]]
KM_CAT3 = min(pts3)
L_TOTAL = L_CAUCE
L_CAUCE = KM_CAT3  # el relato llega hasta el fin de la categoría 1A2

cp = gpd.read_file(C / "limites/centros_poblados_contexto.geojson").to_crs(UTM)
PUEBLOS = {"CASAPALCA": "Casapalca", "SAN MATEO": "San Mateo", "MATUCANA": "Matucana", "CHOSICA": "Chosica",
           "CHACLACAYO": "Chaclacayo"}
pueblos = {}
for k, n in PUEBLOS.items():
    y = cp[(cp.NOM_POBLAD.str.upper() == k) & (cp.distance(u_cauce) < 1500)]
    if len(y):
        pueblos[n] = (km_de(y.geometry.iloc[0]), y.to_crs(4326).geometry.iloc[0])

# ---------- Fig. 1 · mapa ----------
# relieve: teselas Copernicus GLO-30 del Rímac (scripts/descarga/descargar.py)
gb = amb.total_bounds
VENT = (gb[0] - 0.06, gb[1] - 0.06, gb[2] + 0.06, gb[3] + 0.06)
fuentes_dem = sorted((C / "dem").glob("*.tif"))
if not fuentes_dem:
    sys.exit("Faltan las teselas del relieve en datos/crudos/dem: corre scripts/descarga/descargar.py figuras")
srcs = [rasterio.open(f) for f in fuentes_dem]
F = 3
z, tr_ = merge(srcs, bounds=VENT, res=(srcs[0].res[0] * F, srcs[0].res[1] * F), resampling=Resampling.average,
               nodata=-9999, dtype="float32")
for s_ in srcs:
    s_.close()
zz = np.where(z[0] <= -9000, np.nan, z[0])
RELIEVE_COMPLETO = bool(fuentes_dem)
dx = abs(tr_.a) * 111320 * np.cos(np.radians(11.8))
dy = abs(tr_.e) * 110540
gy, gx = np.gradient(zz, dy, dx)
slope = np.pi / 2 - np.arctan(np.hypot(gx, gy))
asp = np.arctan2(-gx, gy)
az, alt = np.radians(315), np.radians(40)
hs = np.sin(alt) * np.sin(slope) + np.cos(alt) * np.cos(slope) * np.cos(az - asp)
fuera = geometry_mask(amb.geometry, out_shape=hs.shape, transform=tr_)
ext = [tr_.c, tr_.c + tr_.a * hs.shape[1], tr_.f + tr_.e * hs.shape[0], tr_.f]

pe_est = cmp_.groupby("est").agg(ncmp=("estado", "size"), sup=("estado", lambda s: (s == "supera").mean()))
g = est.join(pe_est, on="est").dropna(subset=["ncmp"])
fig, ax = plt.subplots(figsize=(7.6, 6.6), dpi=220)
land = LinearSegmentedColormap.from_list("l", ["#bebeb8", "#f5f4f0"])
amb.plot(ax=ax, color=SURF100, edgecolor="none", zorder=0)
ax.imshow(np.where(fuera, np.nan, hs), extent=ext, cmap=land, vmin=0.15, vmax=1.05, interpolation="bilinear", zorder=1)
ax.imshow(np.where(fuera, hs, np.nan), extent=ext, cmap=land, vmin=-0.6, vmax=1.05, interpolation="bilinear", alpha=0.35, zorder=1)
amb.boundary.plot(ax=ax, color=INK, lw=0.9, zorder=2)
# río fuera del caso: el Rímac río abajo del km 114 (en Lima)
c4 = cauce.to_crs(4326)
abajo = substring(cauce.geometry.iloc[-1],
                  (KM_CAT3 - cauce.km_ini.iloc[-1]) * 1000, cauce.geometry.iloc[-1].length)
xy = np.array(gpd.GeoSeries([abajo], crs=UTM).to_crs(4326).iloc[0].coords)
ax.plot(xy[:, 0], xy[:, 1], color=NEUTRO, lw=1.2, ls=(0, (3, 2)), zorder=3)
dentro = tr[(tr.CODIGO_CA != "1375542") & tr.CATEGORIA.str.contains("1A2")]
dentro[dentro.CODIGO_CA.isin(CONF)].plot(ax=ax, color=AGUA, lw=1.3, capstyle="round", zorder=3)
dentro[~dentro.CODIGO_CA.isin(CONF)].plot(ax=ax, color=CAT1A2, lw=2.4, capstyle="round", zorder=3)


def pt_km(km):
    t = cauce[cauce.km_ini <= km].iloc[-1]
    return gpd.GeoSeries([t.geometry.interpolate((km - t.km_ini) * 1000)], crs=UTM).to_crs(4326).iloc[0]


# confluencias que separan los tramos del relato, y número de cada tramo
for cod in ("1375549", "1375546", "1375544"):
    q = pt_km(CONF[cod]["km_confluencia"])
    ax.plot(q.x, q.y, "o", ms=6.5, mfc="#ffffff", mec=INK, mew=1.3, zorder=8)
BADGE = {1: (11, (-16, 0)), 2: (25.5, (-26, 12)), 3: (55, (0, 13)), 4: (96, (0, 12))}
for n, (km, off) in BADGE.items():
    q = pt_km(km)
    ax.annotate(str(n), (q.x, q.y), xytext=off, textcoords="offset points", ha="center", va="center", fontsize=8.5,
                fontweight="bold", color="#ffffff", zorder=10,
                bbox=dict(boxstyle="circle,pad=0.25", fc=CAT1A2, ec="#ffffff", lw=0.8),
                arrowprops=dict(arrowstyle="-", color=CAT1A2, lw=0.9, shrinkA=0, shrinkB=1) if n == 2 else None)
o = g[g.sup == 0]
ax.scatter(o.geometry.x, o.geometry.y, s=13, facecolor="#ffffff", edgecolor=OK, lw=0.9, zorder=5)
m = g[(g.sup > 0) & (g.sup < 0.10)]
ax.scatter(m.geometry.x, m.geometry.y, s=13, facecolor=ALERT, edgecolor="#ffffff", lw=0.4, alpha=0.75, zorder=6)
h = g[g.sup >= 0.10]
ax.scatter(h.geometry.x, h.geometry.y, s=30, facecolor=ALERT, edgecolor="#ffffff", lw=0.5, zorder=7)
OFF = {"Casapalca": (6, -3), "San Mateo": (6, -3), "Matucana": (6, 3), "Chosica": (-6, 5), "Chaclacayo": (5, 5)}
for n, (_, p) in pueblos.items():
    ax.plot(p.x, p.y, "s", color=INK, ms=3.5, zorder=8)
    dx_, dy_ = OFF.get(n, (5, 4))
    ax.annotate(n, (p.x, p.y), xytext=(dx_, dy_), textcoords="offset points", fontsize=9, color=INK,
                fontweight="medium", path_effects=HALO, zorder=9, ha="right" if dx_ < 0 else "left")
pa = gpd.GeoSeries([cauce.geometry.iloc[-1].interpolate((KM_CAT3 - cauce.km_ini.iloc[-1]) * 1000)], crs=UTM).to_crs(4326).iloc[0]
ax.plot(pa.x, pa.y, marker="D", color=INK, ms=5.5, mec="#ffffff", mew=0.8, zorder=9)
ax.annotate("La Atarjea\nfin de la cat. 1A2 · km " + coma(KM_CAT3), (pa.x, pa.y), xytext=(6, -7), textcoords="offset points",
            fontsize=9, color=INK, fontweight="semibold", path_effects=HALO, zorder=9, ha="left", va="top", linespacing=1.15)
fin = c4.geometry.iloc[-1].coords[-1]
ax.annotate("Lima · mar", fin, xytext=(4, -12), textcoords="offset points", fontsize=9, color=INK6, ha="left",
            path_effects=HALO, zorder=9)
for cod, v in CONF.items():
    gg = tr[tr.CODIGO_CA == cod].geometry.union_all()
    pt = gg.interpolate(0.08 if cod == "1375546" else 0.5, normalized=True)
    dxy = {"1375546": (-7, -3), "1375549": (22, 4), "1375544": (0, 8)}.get(cod, (0, 0))
    ax.annotate(v["nombre"].replace("Quebrada", "Qda."), (pt.x, pt.y), xytext=dxy, textcoords="offset points", fontsize=9.5,
                color=INFO, style="italic", path_effects=HALO, zorder=9, ha="right" if cod == "1375546" else "center")
ax.set_xlim(gb[0] - 0.03, gb[2] + 0.03)
ax.set_ylim(gb[1] - 0.03, gb[3] + 0.03)
ax.set_aspect(1 / np.cos(np.radians(11.8)))
ax.set_axis_off()
ax.text(0.015, 0.985, "Tramos del Rímac\n1  Cabecera a río Blanco\n2  Río Blanco a Qda. Parac\n"
        "3  Parac a río Santa Eulalia\n4  Santa Eulalia a La Atarjea", transform=ax.transAxes, va="top", ha="left",
        fontsize=9, color=INK, linespacing=1.45, zorder=10,
        bbox=dict(boxstyle="round,pad=0.5", fc="#ffffff", ec=LINE200, lw=0.8))
ley = [Line2D([], [], color=CAT1A2, lw=2.4, label="Río Rímac, categoría 1A2"),
       Line2D([], [], color=AGUA, lw=1.3, label="Afluente, categoría 1A2"),
       Line2D([], [], marker="o", ls="", mfc="#ffffff", mec=INK, mew=1.3, ms=6, label="Confluencia: límite de tramo"),
       Line2D([], [], color=NEUTRO, lw=1.2, ls=(0, (3, 2)), label="Rímac en Lima (fuera del caso)"),
       Line2D([], [], marker="o", ls="", mfc="#ffffff", mec=OK, ms=5, label="Estación sin resultados sobre el ECA"),
       Line2D([], [], marker="o", ls="", mfc=ALERT, mec="#ffffff", ms=4.5, alpha=0.75, label="Menos del 10 % sobre el ECA"),
       Line2D([], [], marker="o", ls="", mfc=ALERT, mec="#ffffff", ms=7, label="10 % o más sobre el ECA")]
ax.legend(handles=ley, loc="lower right", frameon=True, facecolor="#ffffff", edgecolor=LINE200, fontsize=8.6)
fig.savefig(OUT / "real_mapa.png", bbox_inches="tight", pad_inches=0.03, facecolor="#ffffff")
plt.close(fig)

# ---------- Fig. 2 · perfil (arsénico) ----------
PARAM = "Arsénico"
mc = cmp_[(cmp_.ubicacion == "cauce del Rímac") & (cmp_.param == PARAM)]
fig = plt.figure(figsize=(12, 5.6), dpi=200)
ax = fig.add_axes([0.07, 0.30, 0.91, 0.56])
rng = np.random.default_rng(20261109)
estilo = {"supera": dict(marker="o", s=34, c=ALERT, edgecolors="#ffffff", linewidths=0.6, zorder=5),
          "cumple": dict(marker="o", s=30, facecolors="#ffffff", edgecolors=OK, linewidths=1.4, zorder=4)}
FORMA = {"estiaje": "o", "lluvias": "^"}
for st, kw in estilo.items():
    for ep, mk in FORMA.items():
        s = mc[(mc.estado == st) & (mc.epoca == ep)]
        ax.scatter(s.km_cauce + rng.uniform(-0.4, 0.4, len(s)), s.valor, **{**kw, "marker": mk, "s": kw["s"] * (1.25 if mk == "^" else 1)})
ax.set_yscale("log")
ax.set_ylim(0.0008, 1.5)
ax.set_xlim(0, L_CAUCE)
e1 = mc.eca_valor.max()
ax.hlines(0.01, 0, L_CAUCE, color=INK, lw=1.6, ls=(0, (6, 4)), zorder=3)
ax.text(48, 0.0125, "ECA cat. 1A2: 0,01 mg/L", ha="left", fontsize=8.5, family=MONO, color=INK)
kms = np.sort(est.loc[est.ubicacion == "cauce del Rímac", "km_cauce"].dropna().values)
cortes = np.r_[0, kms, L_CAUCE]
for a_, b_ in zip(cortes[:-1], cortes[1:]):
    if b_ - a_ > 8:
        ax.add_patch(Rectangle((a_ + 0.8, 0.0008), b_ - a_ - 1.6, 1.5, facecolor=SURF100, edgecolor="none", zorder=0))
        if b_ - a_ > 14:
            ax.text((a_ + b_) / 2, 0.0011, "sin estaciones OEFA\nen el cauce", ha="center", fontsize=7.5, color=INK6, zorder=1)
pm = cmp_[cmp_.param == PARAM]
for i_, (cod, v) in enumerate(sorted(CONF.items(), key=lambda kv: kv[1]["km_confluencia"])):
    k = v["km_confluencia"]
    alto = 1.5 if i_ % 2 == 0 else 0.55
    sub = pm[pm.tramo == cod]
    nom = v["nombre"].replace("Quebrada", "Qda.")
    txt = (f"{nom}\nAs sobre el ECA: {coma(100 * (sub.estado == 'supera').mean())} %\nde {len(sub)} resultados"
           if len(sub) >= 10 else f"{nom}\n{len(sub)} resultados de As" if len(sub) else f"{nom}\nsin resultados de As")
    ax.axvline(k, color=AGUA, lw=1, ls=(0, (1, 3)), zorder=1)
    if alto == 1.5:
        ax.annotate(txt, (k, 1.5), xytext=(4, 2), textcoords="offset points", fontsize=7.6, color=INFO, va="bottom",
                    ha="left", fontweight="medium", annotation_clip=False)
    else:
        ax.annotate(txt, (k, 1.5), xytext=(4, -6), textcoords="offset points", fontsize=7.6, color=INFO, va="top",
                    ha="left", fontweight="medium", annotation_clip=False, path_effects=HALO)
    ax.plot(k, 1.5, marker="v", color=AGUA, ms=7, clip_on=False, zorder=6)
ax.set_ylabel("Arsénico total (mg/L, escala log.)")
ax.yaxis.set_major_formatter(mpl.ticker.FuncFormatter(fmt_log))
ax.grid(axis="y", color=GRID, lw=0.8)
ax.set_xticks([])
ax.spines["bottom"].set_visible(False)
axb = fig.add_axes([0.07, 0.17, 0.91, 0.05], sharex=ax)
axb.add_patch(Rectangle((0, 0), L_CAUCE, 1, color=CAT1A2))
axb.set_ylim(0, 1)
axb.set_axis_off()
marcas = {"Cabecera": 0, **{n: k for n, (k, _) in pueblos.items()}, "La Atarjea": L_CAUCE}
for n, k in marcas.items():
    axb.plot([k, k], [1.0, -0.6], color=INK, lw=1.2, clip_on=False)
    axb.text(k, -1.2, f"{n}\nkm {coma(k)}", ha="left" if k < 3 else "right" if k > L_CAUCE - 3 else "center",
             va="top", fontsize=8.3, color=INK, fontweight="semibold")
fig.text(0.525, 0.035, "Distancia a lo largo del Rímac desde la cabecera del tramo 1375548 (km) · franja: categoría 1A2 en todo el tramo (ANA)",
         ha="center", fontsize=8.5, color=INK6)
ley = [Line2D([], [], marker="o", ls="", mfc=ALERT, mec="#ffffff", ms=6.5, label="Sobre el ECA"),
       Line2D([], [], marker="o", ls="", mfc="#ffffff", mec=OK, mew=1.4, ms=6, label="Cumple"),
       Line2D([], [], marker="o", ls="", mfc=INK6, mec="none", ms=5.5, label="Estiaje (may–nov)"),
       Line2D([], [], marker="^", ls="", mfc=INK6, mec="none", ms=6.5, label="Lluvias (dic–abr)")]
fig.legend(handles=ley, loc="upper right", ncol=4, frameon=False, fontsize=8.5, bbox_to_anchor=(0.985, 1.0))
fig.text(0.07, 0.965, f"Resultados OEFA en el cauce del Rímac, {mc.fecha.min().year}–{mc.fecha.max().year}", fontsize=9,
         color=INK6, family=MONO)
fig.savefig(OUT / "real_perfil.png", facecolor="#ffffff")
plt.close(fig)

# ---------- Fig. 3 · tabla ----------
SECC = [(0, CONF["1375549"]["km_confluencia"], "Rímac, cabecera a río Blanco"),
        (CONF["1375549"]["km_confluencia"], CONF["1375546"]["km_confluencia"], "Rímac, río Blanco a Qda. Parac"),
        (CONF["1375546"]["km_confluencia"], CONF["1375544"]["km_confluencia"], "Rímac, Parac a Santa Eulalia"),
        (CONF["1375544"]["km_confluencia"], L_CAUCE, "Rímac, Santa Eulalia a La Atarjea")]
filas = []
cc = cmp_[cmp_.ubicacion == "cauce del Rímac"]
for a_, b_, n in SECC:
    filas.append((n, cc[(cc.km_cauce >= a_) & (cc.km_cauce < b_)], True))
for cod in sorted(CONF, key=lambda k: CONF[k]["km_confluencia"]):
    d_ = cmp_[cmp_.tramo == cod]
    if d_.est.nunique():
        filas.append((CONF[cod]["nombre"].replace("Quebrada", "Qda."), d_, False))
orden = []
for n, d, en in filas:
    km = d.km_cauce.min() if len(d) else 999
    orden.append((km + (0.01 if not en else 0), n, d, en))
orden.sort(key=lambda t: t[0])
cols = list(SIMB)
fig, ax = plt.subplots(figsize=(9.6, 5.4), dpi=220)
ax.set_xlim(-4.75, len(cols) + 3.2)
ax.set_ylim(len(orden) + 1.4, -1.0)
ax.set_axis_off()
tabla, tabla_pocos, pocos, sin_datos = {}, {}, {}, False
for i, (_, n, d, en) in enumerate(orden):
    poco_fila = 0 < d[d.param.isin(cols)].groupby("param").size().max() < 10
    ax.text(-0.15, i + 0.5, n + (" *" if poco_fila else ""), ha="right", va="center", fontsize=9, color=INK, fontweight="semibold" if en else "normal")
    ax.text(len(cols) + 0.15, i + 0.5, coma(d.est.nunique()), ha="left", va="center", fontsize=8.5, family=MONO, color=INK6)
    fe = d.drop_duplicates("fecha").epoca.value_counts()
    ax.text(len(cols) + 2.25, i + 0.5, f"{fe.get('lluvias', 0)} · {fe.get('estiaje', 0)}", ha="center", va="center", fontsize=8.5,
            family=MONO, color=INK6)
    if en:
        ax.plot([-4.7, -4.55], [i + 0.5, i + 0.5], color=CAT1A2, lw=3)
    for j, p in enumerate(cols):
        s = d[d.param == p]
        if len(s) == 0:
            sin_datos = True
            ax.add_patch(Rectangle((j + 0.04, i + 0.06), 0.92, 0.88, facecolor=SURF100, edgecolor="#bebeb8", hatch="////", lw=0))
            continue
        v = (s.estado == "supera").mean()
        poco = len(s) < 10
        if poco:
            pocos[n] = (len(s), s.fecha.nunique())
            tabla_pocos.setdefault(n, {})[p] = round(100 * v, 3)
        else:
            tabla.setdefault(n, {})[p] = round(100 * v, 3)
        ax.add_patch(Rectangle((j + 0.04, i + 0.06), 0.92, 0.88, facecolor=SEQ[min(int(v * 9), 8)] if v > 0 else "#ffffff",
                               edgecolor=LINE200 if v == 0 else "none", lw=0.6))
        ax.text(j + 0.5, i + 0.5, coma(100 * v), ha="center", va="center", fontsize=8.5, family=MONO,
                color="#ffffff" if v >= 0.45 else INK)
for j, p in enumerate(cols):
    ax.text(j + 0.5, -0.35, SIMB[p], ha="center", va="center", fontsize=12, family=MONO, fontweight="bold", color=INK)
ax.text(len(cols) + 0.15, -0.35, "est.", ha="left", va="center", fontsize=8.5, family=MONO, color=INK6)
ax.text(len(cols) + 2.25, -0.35, "fechas\nlluvia · estiaje", ha="center", va="center", fontsize=7.8, family=MONO, color=INK6,
        linespacing=1.2)
yl = len(orden) + 0.75
for k, c_ in enumerate(SEQ):
    ax.add_patch(Rectangle((0.4 + k * 0.42, yl - 0.05), 0.42, 0.28, facecolor=c_, edgecolor="none", clip_on=False))
ax.text(0.4, yl + 0.55, "0 %", fontsize=8, family=MONO, color=INK6, va="center")
ax.text(0.4 + 9 * 0.42, yl + 0.55, "100 %", fontsize=8, family=MONO, color=INK6, va="center", ha="right")
ax.text(0.4, yl - 0.35, "% de resultados sobre el ECA", fontsize=8.5, color=INK6, va="center")
if sin_datos:
    ax.add_patch(Rectangle((5.0, yl - 0.05), 0.42, 0.28, facecolor=SURF100, edgecolor="#bebeb8", hatch="////", lw=0, clip_on=False))
    ax.text(5.55, yl + 0.09, "Sin resultados", fontsize=8.5, color=INK6, va="center")
if pocos:
    nota = "* Menos de 10 resultados por parámetro:\n" + "\n".join(f"{n_}: {k_} resultados en {f_} fechas" for n_, (k_, f_) in pocos.items()) + "\nÉpoca de lluvias: diciembre a abril; estiaje: mayo a noviembre."
    ax.text(-4.7, yl + 1.15, nota, fontsize=8.5, color=INK6, va="top", ha="left", linespacing=1.4)
fig.savefig(OUT / "real_matriz.png", bbox_inches="tight", pad_inches=0.05, facecolor="#ffffff")
plt.close(fig)

# ---------- Fig. 4 · series ----------
SERIES = ["PM-4", "M-2", "P13", "P14"]
fig, axs = plt.subplots(2, 2, figsize=(12, 6.2), dpi=200, sharex=True, sharey=True)
series_info = {}
for ax, cod in zip(axs.flat, SERIES):
    e = est[(est.codigo == cod) & (est.ubicacion == "cauce del Rímac")].sort_values("fechas").iloc[-1]
    s = cmp_[(cmp_.est == e.est) & cmp_.param.isin(PARAM_C)]
    for p, c_ in PARAM_C.items():
        q = s[(s.param == p) & (s.valor > 0)]
        q = q.groupby("fecha").agg(razon=("razon", "median"),
                                   SIGNO_PARAMETRO=("SIGNO_PARAMETRO", lambda x: "<" if x.eq("<").all() else "=")).reset_index()
        if q.empty:
            continue
        ax.plot(q.fecha, q.razon, color=c_, lw=1.2, alpha=0.8)
        cen = q.SIGNO_PARAMETRO.eq("<")
        ax.scatter(q.fecha[~cen], q.razon[~cen], s=16, color=c_, zorder=4)
        ax.scatter(q.fecha[cen], q.razon[cen], s=16, facecolors="#ffffff", edgecolors=c_, zorder=4)
    ax.axhline(1, color=INK, lw=1.3, ls=(0, (6, 4)))
    ax.set_yscale("log")
    ax.grid(axis="y", color=GRID, lw=0.8)
    cerca = min(pueblos.items(), key=lambda kv: abs(kv[1][0] - e.km_cauce))[0]
    ax.set_title(f"{cod} · km {coma(e.km_cauce)}, cerca de {cerca}", loc="left", fontsize=10, color=INK,
                 fontweight="semibold", pad=16)
    ax.text(0, 1.0, f"{int(e.fechas)} fechas · {str(e.desde)[:4]}–{str(e.hasta)[:4]}", transform=ax.transAxes, fontsize=8,
            color=INK6, va="bottom")
    series_info[cod] = {"km": round(float(e.km_cauce), 1), "fechas": int(e.fechas), "cerca_de": cerca}
    ax.yaxis.set_major_formatter(mpl.ticker.FuncFormatter(lambda v, _: coma(v, 2 if v < 0.1 else 1 if v < 1 else 0)))
axs[0, 0].set_ylabel("Veces el ECA")
axs[1, 0].set_ylabel("Veces el ECA")
ley = [Line2D([], [], color=c_, marker="o", ms=4, lw=1.2, label=p) for p, c_ in PARAM_C.items()]
ley += [Line2D([], [], color=INK6, marker="o", mfc="#ffffff", ls="", ms=4, label="Bajo el LD (se dibuja el LD)"),
        Line2D([], [], color=INK, ls=(0, (6, 4)), lw=1.3, label="ECA cat. 1A2")]
fig.legend(handles=ley, loc="upper center", ncol=5, frameon=False, fontsize=8.5, bbox_to_anchor=(0.5, 1.0))
fig.tight_layout(rect=(0, 0, 1, 0.95))
fig.savefig(OUT / "real_series.png", facecolor="#ffffff")
plt.close(fig)

# ---------- Fig. 5 · tendencia del arsénico por tramo (p5_tendencias.py) ----------
TEND = pd.DataFrame(json.loads((P / "tendencias.json").read_text())["resultados"])
TR3 = ["Rímac, cabecera a río Blanco", "Rímac, río Blanco a Qda. Parac", "Rímac, Parac a Santa Eulalia"]
lim = [0] + [CONF[c]["km_confluencia"] for c in ("1375549", "1375546", "1375544")]
fig, axs = plt.subplots(1, 3, figsize=(12, 4.8), dpi=200, sharey=True, sharex=True)
tend_info = {}
for k_, (ax, nom) in enumerate(zip(axs, TR3)):
    d = cmp_[(cmp_.ubicacion == "cauce del Rímac") & (cmp_.param == "Arsénico") & (cmp_.km_cauce >= lim[k_]) & (cmp_.km_cauce < lim[k_ + 1])]
    d = d[d.valor > 0]
    camp = []
    for f_, g_ in d.groupby("fecha"):
        det = g_[g_.SIGNO_PARAMETRO.ne("<")]
        camp.append((f_, det.valor.median() if len(det) else g_.valor.max(), len(det) == 0, g_.epoca.iloc[0]))
    camp = pd.DataFrame(camp, columns=["fecha", "v", "cens", "epoca"])
    # campañas con todo bajo el límite de detección: ▽ hueco en el límite (no es un valor medido)
    q = camp[camp.cens]
    ax.scatter(q.fecha, q.v, marker="v", s=40, facecolors="#ffffff", edgecolors=NEUTRO, linewidths=1.3, zorder=4)
    for ep, mk in (("estiaje", "o"), ("lluvias", "^")):
        for sup in (True, False):
            q = camp[~camp.cens & (camp.epoca == ep) & ((camp.v > 0.01) == sup)]
            if sup:
                ax.scatter(q.fecha, q.v, marker=mk, s=36 if mk == "o" else 44, c=ALERT, edgecolors="#ffffff", linewidths=0.6, zorder=5)
            else:
                ax.scatter(q.fecha, q.v, marker=mk, s=32 if mk == "o" else 40, facecolors="#ffffff", edgecolors=OK, linewidths=1.3, zorder=4)
    ax.axhline(0.01, color=INK, lw=1.4, ls=(0, (6, 4)), zorder=3)
    r_ = TEND[(TEND.tramo == nom) & (TEND.param == "Arsénico")].iloc[0]
    t0 = camp.fecha.min() + (camp.fecha.max() - camp.fecha.min()) / 2
    tt = pd.date_range(camp.fecha.min(), camp.fecha.max(), periods=50)
    yy = r_.mediana_mg_L + r_.sen_mg_L_anio * ((tt - t0).days / 365.25)
    sig = r_.lectura in ("sube", "baja")  # misma condición que el veredicto: discontinua si no hay tendencia
    ax.plot(tt, np.clip(yy, 1e-4, None), color=INK6, lw=1.6, ls="-" if sig else (0, (5, 3)), zorder=6)
    ax.set_yscale("log")
    ax.set_ylim(0.0008, 2)
    ax.grid(axis="y", color=GRID, lw=0.8)
    ax.yaxis.set_major_formatter(mpl.ticker.FuncFormatter(fmt_log))
    ax.set_xlim(pd.Timestamp("2014-01-01"), pd.Timestamp("2026-12-31"))  # mismo eje en los tres paneles
    ax.xaxis.set_major_locator(mpl.dates.YearLocator(4, month=1, day=1))
    ax.xaxis.set_major_formatter(mpl.dates.DateFormatter("%Y"))
    ax.tick_params(labelsize=10)
    ic = r_.ic90_pct_anio
    lect = {"sube": "Sube", "baja": "Baja", "sin tendencia detectable": "Sin tendencia detectable"}[r_.lectura]
    ax.set_title({"Rímac, cabecera a río Blanco": "Cabecera a río Blanco", "Rímac, río Blanco a Qda. Parac": "Río Blanco a Qda. Parac",
                  "Rímac, Parac a Santa Eulalia": "Parac a Santa Eulalia"}[nom], loc="left", fontsize=11.5, color=INK, fontweight="semibold", pad=38)
    sg = lambda x: ("+" if round(x) > 0 else "") + coma(x, 0)
    ax.text(0, 1.02, f"{lect}\n{sg(r_.sen_pct_anio)} %/año · IC 90 %: {sg(ic[0])} a {sg(ic[1])}",
            transform=ax.transAxes, fontsize=9.5, color=INK6, va="bottom", family=MONO)
    tend_info[nom] = {"sen_pct_anio": r_.sen_pct_anio, "ic90_pct_anio": ic, "lectura": r_.lectura, "campanas": len(camp),
                      "pct_campanas_sobre_eca": round(100 * (camp.v > 0.01).mean(), 1),
                      "anios": [int(camp.fecha.dt.year.min()), int(camp.fecha.dt.year.max())]}
axs[0].set_ylabel("Arsénico total, mediana por campaña (mg/L)", fontsize=10)
axs[1].text(pd.Timestamp("2017-03-01"), 0.0072, "ECA 1A2: 0,01", fontsize=9.5, family=MONO, color=INK)
ley = [Line2D([], [], marker="o", ls="", mfc=ALERT, mec="#ffffff", ms=6.5, label="Sobre el ECA"),
       Line2D([], [], marker="o", ls="", mfc="#ffffff", mec=OK, mew=1.3, ms=6, label="Cumple"),
       Line2D([], [], marker="o", ls="", mfc=INK6, mec="none", ms=5.5, label="Estiaje"),
       Line2D([], [], marker="^", ls="", mfc=INK6, mec="none", ms=6.5, label="Lluvias"),
       Line2D([], [], marker="v", ls="", mfc="#ffffff", mec=NEUTRO, mew=1.3, ms=6.5,
              label="Todo bajo el límite de detección (se dibuja el límite)"),
       Line2D([], [], color=INK6, lw=1.6, ls=(0, (5, 3)), label="Theil-Sen, sin tendencia detectable")]
fig.legend(handles=ley, loc="lower center", ncol=4, frameon=False, fontsize=9.5, bbox_to_anchor=(0.5, -0.01))
fig.tight_layout(rect=(0, 0.11, 1, 1), w_pad=2.5)
fig.savefig(OUT / "real_tendencia.png", facecolor="#ffffff")
plt.close(fig)

# ---------- Fig. 6 · huecos: OEFA frente a la red de la ANA a lo largo del cauce ----------
pm_ana = gpd.read_file(C / "ana_hidrografia/puntosdemuestreo_ana/PuntosMuestreo.shp").to_crs(UTM)
pm_ana = pm_ana[pm_ana.distance(u_cauce) < 300].copy()
pm_ana["km"] = pm_ana.geometry.map(km_de)
pm_ana = pm_ana[(pm_ana.km <= L_CAUCE) & pm_ana.CODIGO.str.startswith("RRima")].sort_values("km")
ec = est[est.ubicacion == "cauce del Rímac"].copy()
ec = ec.join(cmp_[cmp_.ubicacion == "cauce del Rímac"].groupby("est").fecha.nunique().rename("nf"), on="est").dropna(subset=["nf"])
fig = plt.figure(figsize=(12, 3.9), dpi=200)
ax = fig.add_axes([0.04, 0.30, 0.94, 0.58])
ax.set_xlim(-1, L_CAUCE + 1)
ax.set_ylim(-1.6, 1.6)
ax.set_axis_off()
ax.add_patch(Rectangle((0, -0.07), L_CAUCE, 0.14, color=CAT1A2, zorder=2))
K_MAT = pueblos["Matucana"][0]
ax.add_patch(Rectangle((K_MAT, -1.45), L_CAUCE - K_MAT, 2.9, facecolor=SURF100, edgecolor="none", zorder=0))
ax.text((K_MAT + L_CAUCE) / 2, 1.42, "Sin monitoreo frecuente: de Matucana a La Atarjea", ha="center", va="top", fontsize=10, color=INK, fontweight="semibold")
mx = ec.nf.max()
for r in ec.itertuples():
    h = 0.15 + 0.95 * r.nf / mx
    ax.plot([r.km_cauce, r.km_cauce], [0.1, 0.1 + h], color=INK, lw=1.2, alpha=0.75, zorder=3)
ax.text(-0.5, 0.75, "OEFA\nestaciones\n(alto = fechas)", ha="right", va="center", fontsize=9.5, color=INK6)
for r in pm_ana.itertuples():
    en_hueco = r.km > K_MAT
    ax.plot(r.km, -0.45, marker="v", ms=8 if en_hueco else 6, color=INFO if en_hueco else AGUA, zorder=4)
    if en_hueco:
        ax.text(r.km, -0.75, r.CODIGO, ha="center", va="top", fontsize=9, color=INFO, family=MONO, fontweight="semibold")
ax.text(-0.5, -0.45, "Red ANA\n(puntos)", ha="right", va="center", fontsize=9.5, color=INK6)
for n, (k, _) in {**pueblos}.items():
    ax.text(k, -1.25, n, ha="center", va="center", fontsize=9.5, color=INK6)
ax.text(L_CAUCE, -1.25, "La Atarjea", ha="right", va="center", fontsize=9.5, color=INK, fontweight="semibold")
fig.text(0.04, 0.95, "Cauce del Rímac, km 0 a 114", fontsize=10, color=INK6, family=MONO)
fig.savefig(OUT / "real_huecos.png", facecolor="#ffffff", bbox_inches="tight", pad_inches=0.05)
plt.close(fig)
huecos = {"oefa_estaciones_hueco": int((ec.km_cauce > K_MAT).sum()), "oefa_fechas_max_hueco": int(ec[ec.km_cauce > K_MAT].nf.max()),
          "ana_puntos_hueco": pm_ana[pm_ana.km > K_MAT][["CODIGO", "km"]].round(1).to_dict("records"),
          "ana_puntos_cauce": int(len(pm_ana)), "km_matucana": round(K_MAT, 1)}

# ---------- Figs. 7 a 9 · seis metales: veces el estándar, cinta del río y mezcla por muestra ----------
METALES = ["Arsénico", "Manganeso", "Cadmio", "Hierro", "Antimonio", "Plomo"]
CUMPLE = "#d9d7cf"
SEV = ["#e9a487", "#d66c48", "#b2332d", "#6b1414"]  # rampa ordinal validada (un tono, luminosidad monótona)
mt = cmp_[cmp_.param.isin(METALES)].copy()
mt["r"] = mt.valor / mt.eca_valor
mt["sup"] = mt.estado.eq("supera")
mtc = mt[mt.ubicacion.eq("cauce del Rímac")].copy()
HITOS = [(CONF["1375549"]["km_confluencia"], "río Blanco"), (CONF["1375546"]["km_confluencia"], "Qda. Parac"),
         (CONF["1375544"]["km_confluencia"], "río Santa Eulalia"), (KM_CAT3, "La Atarjea")]


def leyenda_fig(fig, x0, y0, items, paso, tam=8.5, fila=None):
    """Cuadros de color con su texto; con fila=n, salta de línea cada n elementos."""
    w_, h_ = 0.016, 0.03
    for j, (col, lab, hatch) in enumerate(items):
        c_, r_ = (j % fila, j // fila) if fila else (j, 0)
        x, y = x0 + c_ * paso, y0 - r_ * 0.065
        fig.patches.append(Rectangle((x, y), w_, h_, transform=fig.transFigure, facecolor=col,
                                     edgecolor=GRID if hatch else "none", hatch=hatch, lw=0.6))
        fig.text(x + w_ + 0.006, y + h_ / 2, lab, fontsize=tam, color=INK6, va="center")


# Fig. 7 · veces el ECA, todos los resultados detectados (cauce y afluentes clasificados)
rng = np.random.default_rng(7)
orden_m = mt.groupby("param").sup.mean().loc[METALES].sort_values().index.tolist()
fig, ax = plt.subplots(figsize=(7.2, 4.6), dpi=280)
ax.axvspan(1e-4, 1, color=SURF100, zorder=0)
veces_max = {}
for y, m in enumerate(orden_m):
    d = mt[mt.param.eq(m) & ~mt.censurado]
    ax.scatter(d.r, y + rng.uniform(-0.28, 0.28, len(d)), s=9, c=np.where(d.sup, SEV[2], NEUTRO), alpha=0.55, lw=0,
               zorder=2)
    top = d.loc[d.r.idxmax()]
    veces_max[m] = {"veces": round(float(top.r), 1), "est": top.est, "fecha": str(top.fecha.date()),
                    "ubicacion": top.ubicacion}
    ax.scatter([top.r], [y], s=46, color=SEV[3], edgecolor="#ffffff", lw=1.2, zorder=4)
    ax.text(top.r * 1.3, y, f"{coma(top.r)}×", va="center", ha="left", fontsize=10.5, fontweight="bold", color=INK,
            path_effects=HALO, zorder=5)
    ax.text(2.6e3, y, f"{coma(mt[mt.param.eq(m)].sup.mean() * 100)} %", va="center", ha="right", fontsize=11, color=INK)
ax.text(2.6e3, len(orden_m) - 0.35, "supera", va="bottom", ha="right", fontsize=9.5, color=INK6)
ax.axvline(1, color=INK, lw=1, zorder=3)
ax.text(1.08, len(orden_m) - 0.35, "ECA 1A2", fontsize=9.5, color=INK, va="bottom")
ax.set_xscale("log")
ax.set_xlim(2e-3, 3e3)
ax.set_ylim(-0.6, len(orden_m) - 0.1)
ax.set_yticks(range(len(orden_m)))
ax.set_yticklabels([f"{m}  {SIMB[m]}" for m in orden_m], fontsize=11, color=INK)
ax.set_xticks([0.01, 0.1, 1, 10, 100])
ax.set_xticklabels(["1/100", "1/10", "1×", "10×", "100×"], fontsize=10)
ax.minorticks_off()
ax.tick_params(axis="y", length=0)
ax.spines["left"].set_visible(False)
ax.grid(axis="x", color=GRID, lw=0.6, zorder=0)
ax.set_xlabel("veces el ECA (escala logarítmica)", fontsize=10)
fig.tight_layout()
fig.savefig(OUT / "real_veces.png", facecolor="#ffffff")
plt.close(fig)

# Fig. 8 · cinta del río: parte de los resultados que supera, cada 2 km del cauce
W = 2.0
mtc["celda"] = (mtc.km_cauce // W).astype(int)
cel = mtc.groupby(["param", "celda"]).agg(n=("r", "size"), sup=("sup", "mean")).reset_index()
# 8,4 pulgadas de ancho: a 670 px en la web, 1 pt ≈ 1,1 px; ningún texto baja de 10 pt
fig, ax = plt.subplots(figsize=(8.4, 5.0), dpi=240)
for i, m in enumerate(METALES):
    y = len(METALES) - 1 - i
    ax.add_patch(Rectangle((0, y + 0.12), KM_CAT3, 0.76, facecolor="#ffffff", edgecolor=GRID, lw=0.6, hatch="////",
                           zorder=0))
    for t in cel[cel.param.eq(m)].itertuples():
        k = 0 if t.sup == 0 else 1 + int(np.searchsorted([0.25, 0.5, 0.75], t.sup, side="right"))
        h = 0.76 if t.n >= 3 else 0.3  # barra baja: menos de 3 resultados en la celda
        ax.add_patch(Rectangle((t.celda * W + 0.15, y + 0.5 - h / 2), W - 0.3, h,
                               facecolor=CUMPLE if k == 0 else SEV[k - 1], lw=0, zorder=1))
    ax.text(-1.5, y + 0.5, SIMB[m], ha="right", va="center", fontsize=12, fontweight="bold", color=INK)
    ax.text(-8, y + 0.5, m.lower(), ha="right", va="center", fontsize=10, color=INK6)
    ax.text(KM_CAT3 + 1.5, y + 0.5, pct(mtc[mtc.param.eq(m)].sup.mean() * 100), ha="left", va="center",
            fontsize=10.5, color=INK)
ax.text(KM_CAT3 + 1.5, len(METALES) + 0.02, "total", ha="left", va="bottom", fontsize=10, color=INK6)
# esquema del río arriba de la cinta: el Rímac de izquierda a derecha y los afluentes que llegan en diagonal
Y0 = len(METALES) + 0.75
for km, n in HITOS[:3]:
    ax.plot([km, km], [-0.05, Y0], color=NEUTRO, lw=0.6, zorder=3)
ax.plot([0, KM_CAT3], [Y0, Y0], color=CAT1A2, lw=2.6, solid_capstyle="round", zorder=4)
ax.text(-1.5, Y0, "río Rímac", ha="right", va="center", fontsize=10, color=CAT1A2, fontweight="bold")
for (km, n), (dx_, h_) in zip(HITOS[:3], [(-3.5, 0.95), (3.5, 0.95), (-3.5, 0.95)]):
    ax.plot([km + dx_, km], [Y0 + h_, Y0], color=AGUA, lw=1.4, solid_capstyle="round", zorder=4)
    ax.plot(km, Y0, "o", ms=6, mfc="#ffffff", mec=INK, mew=1.1, zorder=6)
    ax.text(km + dx_ + (-0.6 if dx_ < 0 else 0.6), Y0 + h_, n, ha="right" if dx_ < 0 else "left", va="center",
            fontsize=10, color=INFO, style="italic")
ax.plot(KM_CAT3, Y0, "D", ms=6, color=INK, mec="#ffffff", mew=0.8, zorder=6)
ax.text(KM_CAT3, Y0 + 0.3, "La Atarjea", ha="right", va="bottom", fontsize=10, color=INK)
lim_t = [0] + [h[0] for h in HITOS]
for i_ in range(4):
    ax.annotate(str(i_ + 1), ((lim_t[i_] + lim_t[i_ + 1]) / 2, Y0), ha="center", va="center", fontsize=8.5,
                fontweight="bold", color="#ffffff", zorder=7,
                bbox=dict(boxstyle="circle,pad=0.22", fc=CAT1A2, ec="#ffffff", lw=0.8))
k_mat = pueblos.get("Matucana", (40, None))[0]
ax.plot([k_mat, KM_CAT3], [-0.45, -0.45], color=INK6, lw=0.6)
ax.text((k_mat + KM_CAT3) / 2, -0.6, "de Matucana a La Atarjea casi no hay muestras", ha="center", va="top",
        fontsize=10, color=INK6, style="italic")
ax.set_xlim(-21, KM_CAT3 + 12)
ax.set_ylim(-1.3, len(METALES) + 1.95)
ax.set_xticks([0, 20, 40, 60, 80, 100])
ax.set_xticklabels([f"km {k}" for k in [0, 20, 40, 60, 80, 100]], fontsize=10)
ax.tick_params(axis="x", length=0, pad=-2)
ax.set_yticks([])
for s_ in ax.spines.values():
    s_.set_visible(False)
# sin título: el pie de la página ya lo dice. Leyenda en dos filas
leyenda_fig(fig, 0.03, 0.945, [(CUMPLE, "ninguno", None), (SEV[0], "hasta 25\u00a0%", None), (SEV[1], "25 a 50\u00a0%", None),
                               (SEV[2], "50 a 75\u00a0%", None), (SEV[3], "75\u00a0% o más", None),
                               ("#ffffff", "sin muestras", "////")], 0.16, tam=10, fila=4)
fig.text(0.03 + 2 * 0.16, 0.945 - 0.065 + 0.015, "barra baja: menos de 3 resultados", fontsize=10, color=INK6, va="center")
fig.subplots_adjust(left=0.01, right=0.99, top=0.85, bottom=0.06)
fig.savefig(OUT / "real_cinta.png", facecolor="#ffffff")
plt.close(fig)

# Fig. 9 · mezcla: cuántos de los seis metales superan a la vez en cada muestra del cauce (≥ 5 metales analizados)
TRM = [(0, HITOS[0][0], "Cabecera\na río Blanco"), (HITOS[0][0], HITOS[1][0], "Río Blanco\na Qda. Parac"),
       (HITOS[1][0], HITOS[2][0], "Parac a\nSanta Eulalia"), (HITOS[2][0], KM_CAT3 + 1, "Santa Eulalia\na La Atarjea")]
mu = mtc.groupby(["est", "fecha"]).agg(k=("sup", "sum"), km=("km_cauce", "first"), np_=("param", "nunique"))
mu = mu[mu.np_ >= 5]
mu["tramo"] = pd.cut(mu.km, [t[0] for t in TRM] + [TRM[-1][1]], labels=[t[2] for t in TRM], right=False)
mu["kc"] = mu.k.clip(upper=4).astype(int)
tab_m = pd.crosstab(mu.tramo, mu.kc, normalize="index").reindex(columns=range(5), fill_value=0)
nn = mu.tramo.value_counts().reindex(tab_m.index)
COLC = [CUMPLE] + SEV
fig, ax = plt.subplots(figsize=(7.2, 3.9), dpi=280)
for i, (tr_m, row) in enumerate(tab_m.iterrows()):
    y = len(tab_m) - 1 - i
    x = 0
    for k in range(5):
        w = row[k] * 100
        if w > 0:
            ax.barh(y, w - 0.4, left=x + 0.2, height=0.62, color=COLC[k], lw=0)
            if w >= 7:
                ax.text(x + w / 2, y, f"{coma(w)} %", ha="center", va="center", fontsize=10,
                        color="#ffffff" if k >= 2 else INK)
        x += w
    ax.text(101.5, y, f"{nn[tr_m]}\nmuestras", va="center", fontsize=9.5, color=INK6, linespacing=1.1)
ax.set_yticks(range(len(tab_m)))
ax.set_yticklabels([t[2] + (" *" if nn[t[2]] < 10 else "") for t in TRM][::-1], fontsize=10.5, color=INK)
ax.set_xlim(0, 113)
ax.set_xticks([])
for s_ in ("left", "bottom"):
    ax.spines[s_].set_visible(False)
ax.tick_params(axis="y", length=0)
# sin título: el pie de la página ya lo dice
leyenda_fig(fig, 0.23, 0.93, [(COLC[k], l, None) for k, l in
                              enumerate(["ninguno", "1 metal", "2 metales", "3 metales", "4 o más"])], 0.15, tam=9.5)
fig.text(0.23, 0.02, "* Menos de 10 muestras: solo como referencia.", fontsize=9.5, color=INK6)
fig.subplots_adjust(left=0.23, right=0.98, top=0.88, bottom=0.1)
fig.savefig(OUT / "real_mezcla.png", facecolor="#ffffff")
plt.close(fig)
seis_metales = {
    "pct_supera": {m: round(100 * mt[mt.param.eq(m)].sup.mean(), 1) for m in METALES},
    "pct_supera_cauce": {m: round(100 * mtc[mtc.param.eq(m)].sup.mean(), 1) for m in METALES},
    "veces_max": veces_max,
    "mezcla": {t.replace("\n", " "): {"n": int(nn[t]), "pct": {str(k): round(100 * float(tab_m.loc[t, k]), 1) for k in range(5)}}
               for t in tab_m.index},
    "mezcla_cauce": {"n": int(len(mu)), "pct_ninguno": round(100 * (mu.k == 0).mean(), 1),
                     "pct_2_o_mas": round(100 * (mu.k >= 2).mean(), 1)},
}

# ---------- cifras ----------
res = json.loads((P / "comparacion_resumen.json").read_text())
ctl = json.loads((P / "ambito_control.json").read_text())
asx = cc[cc.param == PARAM]
def pct_epoca(d, prm):
    x = d[d.param == prm]
    return {ep: {"n": int((x.epoca == ep).sum()),
                 "pct_supera": round(100 * (x[x.epoca == ep].estado == "supera").mean(), 1) if (x.epoca == ep).any() else None}
            for ep in ("lluvias", "estiaje")}


estacionalidad = {n: {"Arsénico": pct_epoca(d, "Arsénico"), "Manganeso": pct_epoca(d, "Manganeso"),
                      "fechas": d.drop_duplicates("fecha").epoca.value_counts().to_dict()} for _, n, d, en in orden}
medio = pd.concat([d for _, n, d, en in orden if n in ("Rímac, río Blanco a Qda. Parac", "Rímac, Parac a Santa Eulalia")])
estacionalidad["Rímac, río Blanco a Santa Eulalia"] = {"Arsénico": pct_epoca(medio, "Arsénico"), "Manganeso": pct_epoca(medio, "Manganeso")}
por_secc = {n: {"n": int(len(d[d.param == PARAM])), "est": int(d[d.param == PARAM].est.nunique()),
                "pct_supera": round(100 * (d[d.param == PARAM].estado == "supera").mean(), 1) if len(d[d.param == PARAM]) else None,
                "mediana_mg_L": round(float(d[d.param == PARAM].valor.median()), 4) if len(d[d.param == PARAM]) else None}
            for _, n, d, en in orden if en}
cifras = {
    "area_km2": ctl["area_km2_ANA"], "cauce_km": round(L_CAUCE, 1), "cauce_total_km": round(L_TOTAL, 1), "km_cat3": round(KM_CAT3, 1),
    "estaciones": er["estaciones"], "por_ubicacion": er["por_ubicacion"], "registros_utiles": er["registros_utiles"],
    "estaciones_comparadas": res["estaciones"], "comparaciones": res["comparaciones"], "por_estado": res["por_estado"],
    "estaciones_cauce_comparadas": res["cauce_principal"]["estaciones"],
    "estaciones_con_superacion": int(cmp_.groupby("est").estado.apply(lambda s: (s == "supera").any()).sum()),
    "pct_supera_por_parametro": cmp_.groupby("param").estado.apply(lambda s: round(100 * (s == "supera").mean(), 1)).sort_values(ascending=False).to_dict(),
    "arsenico_cauce": {"n": int(len(asx)), "pct_supera": round(100 * (asx.estado == "supera").mean(), 1)},
    "arsenico_por_seccion": por_secc, "tendencia_arsenico": tend_info, "huecos": huecos, "estacionalidad": estacionalidad, "meses_lluvias": list(LLUVIAS), "confluencias": CONF, "pueblos_km": {n: round(k, 1) for n, (k, _) in pueblos.items()},
    "km_estaciones_cauce": er["km_estaciones_cauce"], "tabla": tabla, "tabla_pocos_datos": tabla_pocos, "pocos_datos": pocos, "series": series_info,
    "seis_metales": seis_metales,
    "periodo": [str(cmp_.fecha.min().date()), str(cmp_.fecha.max().date())],
}
(OUT / "cifras.json").write_text(json.dumps(cifras, ensure_ascii=False, indent=1, default=str))
print(json.dumps({k: cifras[k] for k in ("km_cat3", "arsenico_cauce", "arsenico_por_seccion", "pueblos_km")}, ensure_ascii=False, indent=1))
