"""Paso 1 · Ámbito y cauce del Rímac.

- Ámbito: unidad hidrográfica ANA 137554 (Cuenca Rímac), tal como la publica la ANA.
- Cauce del relato: el río que lleva el nombre Rímac desde su cabecera (tramo 1375548, Ticlio y
  Casapalca) hasta el mar (1375547 → 1375545 → 1375543 → 1375541). En la codificación Pfafstetter
  de la ANA el cauce principal es el río Blanco (1375549); aquí se sigue el nombre del río.
- Kilometraje: desde la cabecera del tramo 1375548.

Uso: python -I scripts/pipeline/p1_ambito.py datos/crudos datos/procesados
"""
import json
import sys
from pathlib import Path

import geopandas as gpd
from shapely.geometry import LineString, Point
from shapely.ops import linemerge, unary_union

C, OUT = Path(sys.argv[1]), Path(sys.argv[2])
OUT.mkdir(parents=True, exist_ok=True)
UTM = 32718
CAUCE = ["1375548", "1375547", "1375545", "1375543", "1375541"]

uh = gpd.read_file(C / "ana_hidrografia/uh_ana/UnidadesHidrograficas.shp")
amb = uh[uh.CODIGO.astype(str) == "137554"][["CODIGO", "NOMBRE", "AREA_KM2", "geometry"]]
amb.to_file(OUT / "ambito_137554.gpkg", driver="GPKG")

rios = gpd.read_file(C / "ana_hidrografia/rios_ana/Rios.shp")
tr = rios[rios.CODIGO_CA.astype(str).str.startswith("137554")].copy()
tr.to_file(OUT / "tramos_rimac.gpkg", driver="GPKG")

# Cauce orientado de la cabecera al mar
lineas, prev = [], None
for i, cod in enumerate(CAUCE):
    g = unary_union(list(tr[tr.CODIGO_CA == cod].to_crs(UTM).geometry))
    g = linemerge(g) if g.geom_type == "MultiLineString" else g
    if g.geom_type != "LineString":
        g = max(g.geoms, key=lambda x: x.length)
    a, b = Point(g.coords[0]), Point(g.coords[-1])
    if prev is None:
        nxt = unary_union(list(tr[tr.CODIGO_CA == CAUCE[1]].to_crs(UTM).geometry))
        if a.distance(nxt) < b.distance(nxt):
            g = LineString(g.coords[::-1])
    elif b.distance(prev) < a.distance(prev):
        g = LineString(g.coords[::-1])
    lineas.append((cod, g))
    prev = Point(g.coords[-1])
km, filas = 0.0, []
for cod, g in lineas:
    cats = "/".join(sorted(set(tr.loc[tr.CODIGO_CA == cod, "CATEGORIA"])))
    filas.append({"tramo": cod, "km_ini": round(km / 1000, 2), "categorias": cats, "geometry": g})
    km += g.length
cauce = gpd.GeoDataFrame(filas, crs=UTM)
cauce.to_file(OUT / "cauce_rimac.gpkg", driver="GPKG")

saltos = [round(Point(lineas[i][1].coords[-1]).distance(Point(lineas[i + 1][1].coords[0]))) for i in range(len(lineas) - 1)]
control = {"area_km2_ANA": float(amb.AREA_KM2.iloc[0]), "tramos": len(tr),
           "tramos_por_categoria_km": tr.groupby("CATEGORIA").LONG_KM.sum().round(1).to_dict(),
           "cauce_km": round(km / 1000, 1), "cauce_tramos": cauce[["tramo", "km_ini", "categorias"]].to_dict("records"),
           "saltos_entre_tramos_m": saltos,
           "inicio_lonlat": list(gpd.GeoSeries([Point(lineas[0][1].coords[0])], crs=UTM).to_crs(4326).iloc[0].coords[0]),
           "fin_lonlat": list(gpd.GeoSeries([Point(lineas[-1][1].coords[-1])], crs=UTM).to_crs(4326).iloc[0].coords[0])}
(OUT / "ambito_control.json").write_text(json.dumps(control, ensure_ascii=False, indent=1))
print(json.dumps(control, ensure_ascii=False, indent=1))
