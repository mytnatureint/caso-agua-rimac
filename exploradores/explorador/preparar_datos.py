"""Prepara los datos livianos de la app del Rímac a partir de las salidas de p1..p5.

Uso: python -I exploradores/explorador/preparar_datos.py datos/procesados datos/crudos/dem exploradores/explorador/datos
Genera:
- resultados.csv: los seis metales comparados con el ECA (sin los resultados «en revisión»).
- estaciones.csv: estaciones con resultados, con lon/lat, tramo y km.
- capas.json: ámbito, ríos (Rímac y afluentes en categoría 1A2), Rímac en Lima, confluencias, La Atarjea y pueblos.
- relieve.jpg y su caja en capas.json: sombreado del Copernicus GLO-30, atenuado fuera del ámbito.
"""
import json
import sys
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
from PIL import Image
from rasterio.enums import Resampling
from rasterio.features import geometry_mask
from rasterio.merge import merge
from shapely.ops import substring

P, DEM, OUT = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
OUT.mkdir(parents=True, exist_ok=True)
UTM = 32718
METALES = ["Arsénico", "Manganeso", "Cadmio", "Hierro", "Antimonio", "Plomo"]
LLUVIAS = (12, 1, 2, 3, 4)

er = json.loads((P / "estaciones_resumen.json").read_text())
CONF = {k: v for k, v in er["confluencias"].items() if k != "1375542"}  # sin la Qda. Jicamarca
amb = gpd.read_file(P / "ambito_137554.gpkg").to_crs(4326)
tr = gpd.read_file(P / "tramos_rimac.gpkg").to_crs(UTM)
cauce = gpd.read_file(P / "cauce_rimac.gpkg").to_crs(UTM)


def km_de(pt):
    t = min(cauce.itertuples(), key=lambda t: t.geometry.distance(pt))
    return t.km_ini + t.geometry.project(pt) / 1000


def pt_km(km):
    t = cauce[cauce.km_ini <= km].iloc[-1]
    return gpd.GeoSeries([t.geometry.interpolate((km - t.km_ini) * 1000)], crs=UTM).to_crs(4326).iloc[0]


# fin de la categoría 1A2 (inicio de la 3) en el tramo 1375541
seg3 = tr[(tr.CODIGO_CA == "1375541") & tr.CATEGORIA.str.endswith("3")].geometry
KM_CAT3 = min(km_de(gpd.points_from_xy([c[0]], [c[1]])[0]) for g in seg3 for c in (g.coords[0], g.coords[-1]))
KB, KP, KS = (CONF[c]["km_confluencia"] for c in ("1375549", "1375546", "1375544"))
TRAMOS = ["1 · Cabecera a río Blanco", "2 · Río Blanco a Qda. Parac", "3 · Parac a río Santa Eulalia",
          "4 · Santa Eulalia a La Atarjea"]
AFL = {k: v["nombre"].replace("Quebrada", "Qda.") for k, v in CONF.items()}

# ---------- resultados ----------
a = pd.read_csv(P / "comparacion_eca.csv", parse_dates=["fecha"], low_memory=False)
a = a[(a.estado != "en revisión") & a.param.isin(METALES)].copy()
a["tramo"] = a.tramo.map(lambda v: str(int(v)) if pd.notna(v) else None)
cauce_ = a.ubicacion.eq("cauce del Rímac")
a["tramo_rel"] = np.where(cauce_, pd.cut(a.km_cauce, [-1, KB, KP, KS, 999], labels=TRAMOS, right=False).astype(str),
                          "Afluente: " + a.tramo.map(AFL).fillna("otro"))
a["epoca"] = np.where(a.fecha.dt.month.isin(LLUVIAS), "lluvias", "estiaje")
a["veces"] = (a.valor / a.eca_valor).round(4)
a["evento_2024"] = a.est.astype(str).eq("79") & a.fecha.eq(pd.Timestamp("2024-02-14"))
cols = ["est", "fecha", "param", "valor", "eca_valor", "veces", "estado", "censurado", "ubicacion", "tramo_rel",
        "km_cauce", "epoca", "evento_2024", "EXPEDIENTE", "PUNTO_MUESTREO"]
a[cols].rename(columns={"EXPEDIENTE": "expediente", "PUNTO_MUESTREO": "punto"}).to_csv(OUT / "resultados.csv", index=False)

# ---------- tendencias (p5_tendencias.py, con todos los datos; no dependen de los filtros de la app) ----------
t = pd.read_csv(P / "tendencias.csv")
t["tramo"] = t.tramo.map(dict(zip(["Rímac, cabecera a río Blanco", "Rímac, río Blanco a Qda. Parac",
                                   "Rímac, Parac a Santa Eulalia", "Rímac, Santa Eulalia a La Atarjea"], TRAMOS)))
ic = t.ic90_pct_anio.fillna("[None, None]").map(lambda s: json.loads(s.replace("None", "null")))
t["ic_bajo"], t["ic_alto"] = ic.str[0], ic.str[1]
t.drop(columns="ic90_pct_anio").to_csv(OUT / "tendencias.csv", index=False)

# ---------- estaciones ----------
e = gpd.read_file(P / "estaciones.gpkg")
e = e[e.est.isin(a.est.unique())]
e[["est", "codigo", "ubicacion", "km_cauce", "lon", "lat"]].round(6).to_csv(OUT / "estaciones.csv", index=False)

# ---------- capas vectoriales ----------
def lineas(geoms, tol=0.0004):
    out = []
    for g in gpd.GeoSeries(list(geoms), crs=UTM).to_crs(4326).simplify(tol):
        for p in getattr(g, "geoms", [g]):
            out.append([[round(x, 5), round(y, 5)] for x, y in p.coords])
    return out


dentro = tr[(tr.CODIGO_CA != "1375542") & tr.CATEGORIA.str.contains("1A2")]
ult = cauce.geometry.iloc[-1]
lima = substring(ult, (KM_CAT3 - cauce.km_ini.iloc[-1]) * 1000, ult.length)
anillo = amb.geometry.iloc[0]
anillo = max(getattr(anillo, "geoms", [anillo]), key=lambda g: g.area).simplify(0.0008).exterior
atar = pt_km(KM_CAT3)
# pueblos: km sobre el cauce calculados por scripts/figuras/figuras.py (figuras/cifras.json)
cif = json.loads((Path(__file__).resolve().parents[2] / "figuras/cifras.json").read_text())
pueblos = [{"nombre": n, "km": k, "lon": round(pt_km(k).x, 5), "lat": round(pt_km(k).y, 5)} for n, k in cif["pueblos_km"].items()]
capas = {
    "km_cat3": round(KM_CAT3, 1), "tramos": TRAMOS,
    "confluencias": [{"nombre": AFL[c], "km": round(CONF[c]["km_confluencia"], 1), "lon": round(pt_km(CONF[c]["km_confluencia"]).x, 5),
                      "lat": round(pt_km(CONF[c]["km_confluencia"]).y, 5)} for c in ("1375549", "1375546", "1375544")],
    "ambito": [[round(x, 5), round(y, 5)] for x, y in anillo.coords],
    "rimac": lineas(dentro[~dentro.CODIGO_CA.isin(CONF)].geometry),
    "afluentes": [{"nombre": AFL[c], "lineas": lineas(dentro[dentro.CODIGO_CA == c].geometry)} for c in CONF],
    "lima": lineas([lima]),
    "atarjea": {"lon": round(atar.x, 5), "lat": round(atar.y, 5)},
    "pueblos": pueblos,
    "numeros": [{"n": i + 1, "lon": round(pt_km(k).x, 5), "lat": round(pt_km(k).y, 5)} for i, k in enumerate((11, 25.5, 55, 96))],
}

# ---------- relieve ----------
gb = amb.total_bounds
VENT = (gb[0] - 0.03, gb[1] - 0.03, gb[2] + 0.03, gb[3] + 0.03)
srcs = [rasterio.open(f) for f in sorted(DEM.glob("*.tif"))]
z, t_ = merge(srcs, bounds=VENT, res=(srcs[0].res[0] * 3, srcs[0].res[1] * 3), resampling=Resampling.average,
              nodata=-9999, dtype="float32")
for s in srcs:
    s.close()
zz = np.where(z[0] <= -9000, np.nan, z[0])
dx, dy = abs(t_.a) * 111320 * np.cos(np.radians(11.8)), abs(t_.e) * 110540
gy, gx = np.gradient(zz, dy, dx)
slope = np.pi / 2 - np.arctan(np.hypot(gx, gy))
asp = np.arctan2(-gx, gy)
az, alt = np.radians(315), np.radians(40)
hs = np.sin(alt) * np.sin(slope) + np.cos(alt) * np.cos(slope) * np.cos(az - asp)
fuera = geometry_mask(amb.geometry, out_shape=hs.shape, transform=t_)
dentro_v = np.clip((hs - 0.15) / (1.05 - 0.15), 0, 1)
fuera_v = np.clip((hs + 0.6) / (1.05 + 0.6), 0, 1)
lo, hi = np.array([190, 190, 184]), np.array([245, 244, 240])  # rampa del relieve de las figuras
v = np.where(fuera, fuera_v, dentro_v)
rgb = lo + (hi - lo) * np.nan_to_num(v, nan=1.0)[..., None]
blanco = np.array([255, 255, 255])
rgb = np.where(fuera[..., None], rgb * 0.35 + blanco * 0.65, rgb)
img = Image.fromarray(rgb.astype(np.uint8))
img = img.resize((1600, int(1600 * img.height / img.width)), Image.LANCZOS)
img.save(OUT / "relieve.jpg", quality=84)
capas["relieve"] = {"x0": t_.c, "x1": t_.c + t_.a * hs.shape[1], "y0": t_.f + t_.e * hs.shape[0], "y1": t_.f}
(OUT / "capas.json").write_text(json.dumps(capas, ensure_ascii=False))
print(len(a), "resultados ·", len(e), "estaciones ·", f"relieve {img.size}", "· km_cat3", round(KM_CAT3, 1))
