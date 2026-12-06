"""Paso 3 · Estaciones del Rímac y su tramo.

- Se excluyen muestras de control (DUP, BK) y puntos de efluente o emisor (se comparan con LMP).
- Estación: ubicaciones a menos de 100 m entre sí.
- Tramo: el tramo clasificado por la ANA más cercano, si está a 300 m o menos («en cauce
  clasificado»). Las estaciones más lejos están en quebradas sin clasificar: se cuentan, pero no
  entran en la comparación (el caso sigue el río, no las quebradas).
- km_cauce: posición sobre el Rímac desde la cabecera; para los afluentes clasificados (Blanco,
  Parac, Santa Eulalia, Jicamarca), el kilómetro de su confluencia.

Uso: python -I scripts/pipeline/p3_estaciones.py datos/procesados
"""
import json
import sys
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
from scipy.sparse.csgraph import connected_components
from scipy.spatial import cKDTree
from shapely.geometry import Point
from shapely.ops import linemerge, unary_union

P = Path(sys.argv[1])
UTM = 32718

a = pd.read_csv(P / "oefa_rimac.csv", parse_dates=["fecha"], low_memory=False)
control = a.PUNTO_MUESTREO.astype(str).str.upper().str.contains(r"DUP|BK", regex=True)
efl = a.TIPO_PUNTO.isin(["Efluente", "Emisor"])
a = a[~control & ~efl].copy()
excl = {"muestras_de_control": int(control.sum()), "efluente_o_emisor": int((efl & ~control).sum())}

u = a.drop_duplicates(["lon", "lat"])[["lon", "lat"]].reset_index(drop=True)
gu = gpd.GeoSeries(gpd.points_from_xy(u.lon, u.lat), crs=4326).to_crs(UTM)
xy = np.c_[gu.x, gu.y]
t = cKDTree(xy)
_, u["est"] = connected_components(t.sparse_distance_matrix(t, 100), directed=False)
a = a.merge(u, on=["lon", "lat"])
u["x"], u["y"] = xy[:, 0], xy[:, 1]
cen = u.groupby("est")[["x", "y"]].median()
info = a.groupby("est").agg(n=("valor", "size"), fechas=("fecha", "nunique"), desde=("fecha", "min"), hasta=("fecha", "max"),
                            codigo=("PUNTO_MUESTREO", lambda s: s.value_counts().index[0]),
                            codigos=("PUNTO_MUESTREO", lambda s: "|".join(s.value_counts().index[:6])))
est = gpd.GeoDataFrame(info.join(cen), geometry=gpd.points_from_xy(cen.x, cen.y), crs=UTM)

tr = gpd.read_file(P / "tramos_rimac.gpkg").to_crs(UTM).reset_index(drop=True)
tr["eca"] = np.where(tr.CATEGORIA.str.contains("1A2"), "1-A2", "3-D1")
cauce = gpd.read_file(P / "cauce_rimac.gpkg").to_crs(UTM)
union_cauce = unary_union(list(cauce.geometry))

def km_cauce(pt):
    c = min(cauce.itertuples(), key=lambda r: r.geometry.distance(pt))
    return c.km_ini + c.geometry.project(pt) / 1000

conf = {}
for cod in sorted(set(tr.CODIGO_CA) - set(cauce.tramo)):
    g = unary_union(list(tr[tr.CODIGO_CA == cod].geometry))
    g = linemerge(g) if g.geom_type == "MultiLineString" else g
    ends = [Point(x.coords[i]) for x in (g.geoms if g.geom_type == "MultiLineString" else [g]) for i in (0, -1)]
    e = min(ends, key=lambda p: p.distance(union_cauce))
    conf[cod] = {"nombre": tr.loc[tr.CODIGO_CA == cod, "NOMBRE_CA"].iloc[0], "km_confluencia": round(km_cauce(e), 1),
                 "dist_m": round(e.distance(union_cauce))}

filas = []
for i, r in est.iterrows():
    d = tr.distance(r.geometry)
    k = d.idxmin()
    f = {"est": i, "dist_tramo_m": round(float(d[k]))}
    if d[k] <= 300:
        cod = tr.CODIGO_CA[k]
        en_cauce = cod in set(cauce.tramo)
        f.update(tramo=cod, nombre_tramo=tr.NOMBRE_CA[k], categoria=tr.CATEGORIA[k], eca=tr.eca[k],
                 ubicacion="cauce del Rímac" if en_cauce else "afluente clasificado",
                 km_cauce=round(km_cauce(r.geometry), 1) if en_cauce else conf[cod]["km_confluencia"])
    else:
        f.update(ubicacion="quebrada sin clasificar")
    filas.append(f)
est = est.join(pd.DataFrame(filas).set_index("est"))
out = est.to_crs(4326)
out["lon"], out["lat"] = out.geometry.x.round(6), out.geometry.y.round(6)
out.drop(columns=["x", "y"]).to_file(P / "estaciones.gpkg", driver="GPKG")
a.drop(columns=["lon", "lat"]).to_csv(P / "oefa_rimac_estaciones.csv", index=False)

res = {**excl, "registros_utiles": len(a), "estaciones": len(est),
       "por_ubicacion": est.ubicacion.value_counts().to_dict(),
       "registros_por_ubicacion": a.join(est.ubicacion, on="est").ubicacion.value_counts().to_dict(),
       "estaciones_por_tramo": est.tramo.value_counts().to_dict(),
       "estaciones_por_eca": est.eca.value_counts().to_dict(),
       "estaciones_con_fechas": {f">={k}": int((est.fechas >= k).sum()) for k in (1, 4, 10, 20)},
       "cauce_con_10+_fechas": int(((est.ubicacion == "cauce del Rímac") & (est.fechas >= 10)).sum()),
       "confluencias": conf,
       "km_estaciones_cauce": sorted(est.loc[est.ubicacion == "cauce del Rímac", "km_cauce"].round(1).tolist())}
(P / "estaciones_resumen.json").write_text(json.dumps(res, ensure_ascii=False, indent=1, default=str))
print(json.dumps(res, ensure_ascii=False, indent=1, default=str))
