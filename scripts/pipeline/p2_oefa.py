"""Paso 2 · Depura la supervisión de agua superficial de OEFA y la filtra a la cuenca del Rímac.

- Valor: está en una de siete columnas según el grupo analítico (OTROS, metales totales,
  disueltos, etc.); se lleva a formato largo con la columna `grupo`.
- Coordenadas: UTM WGS84 sur en la zona declarada (TXZONA). El CSV no declara datum.
- Signo: «<» se conserva como censura (valor = límite reportado).
- Ámbito: puntos dentro de ambito_137554.gpkg (UH ANA Cuenca Rímac).

Uso: python -I scripts/pipeline/p2_oefa.py datos/crudos datos/procesados
"""
import json
import sys
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd

C, OUT = Path(sys.argv[1]), Path(sys.argv[2])
GRUPOS = ["OTROS", "BTEX", "Hidrocarburos.Aromáticos.Policíclicos.PAH", "Metales.Disueltos",
          "Metales.Disueltos.por.ICP.MS.incluido.Hg", "Metales.Totales", "Metales.Totales.por.ICP.MS.incluido.Hg"]

d = pd.read_csv(C / "oefa_supervision/Monitoreos_AGUA_SUPERFICIAL.csv", dtype=str, encoding="utf-8-sig")
n0 = len(d)
d["grupo"] = d[GRUPOS].notna().idxmax(axis=1).where(d[GRUPOS].notna().any(axis=1))
d["valor_txt"] = d[GRUPOS].bfill(axis=1).iloc[:, 0]
d["valor"] = pd.to_numeric(d.valor_txt.str.replace(",", ".", regex=False).str.strip(), errors="coerce")
d["zona"] = pd.to_numeric(d.TXZONA, errors="coerce")
d["x"] = pd.to_numeric(d.COORD_ESTE, errors="coerce")
d["y"] = pd.to_numeric(d.COORD_NORTE, errors="coerce")
ok = d.zona.isin([17, 18, 19]) & d.x.between(1.5e5, 8.5e5) & d.y.between(8.0e6, 1.0e7)
desc = {"filas": n0, "sin_coordenada_valida": int((~ok).sum()), "sin_valor_numerico": int(d.valor.isna().sum())}

amb = gpd.read_file(OUT / "ambito_137554.gpkg")
partes = []
for z in (17, 18, 19):
    s = d[ok & (d.zona == z)]
    g = gpd.GeoDataFrame(s, geometry=gpd.points_from_xy(s.x, s.y), crs=32700 + z).to_crs(4326)
    partes.append(g[g.within(amb.geometry.iloc[0])])
a = pd.concat(partes)
a = a[a.valor.notna()].copy()
a["fecha"] = pd.to_datetime(a.FECHA_PTO, errors="coerce")
a["censurado"] = a.SIGNO_PARAMETRO.eq("<")
# Duplicados exactos (mismo punto, fecha, parámetro, grupo, signo y valor)
clave = ["PUNTO_MUESTREO", "FECHA_PTO", "PARAMETRO", "grupo", "SIGNO_PARAMETRO", "valor", "x", "y"]
dup = int(a.duplicated(clave).sum())
a = a.drop_duplicates(clave)
a["lon"], a["lat"] = a.geometry.x.round(6), a.geometry.y.round(6)

est = a.groupby(["lon", "lat"]).agg(puntos=("PUNTO_MUESTREO", lambda s: "|".join(sorted(set(s))[:5])),
                                    n=("valor", "size"), desde=("fecha", "min"), hasta=("fecha", "max")).reset_index()
res = {
    **desc, "duplicados_exactos_retirados": dup,
    "registros_en_rimac": len(a), "ubicaciones_unicas": len(est),
    "codigos_de_punto": int(a.PUNTO_MUESTREO.nunique()),
    "periodo": [str(a.fecha.min().date()), str(a.fecha.max().date())],
    "por_anho": a.fecha.dt.year.value_counts().sort_index().to_dict(),
    "coordinacion": a.COORDINACION.value_counts().to_dict(),
    "matriz": a.MATRIZ.value_counts().to_dict(),
    "grupo": a.grupo.value_counts().to_dict(),
    "signo": a.SIGNO_PARAMETRO.value_counts(dropna=False).to_dict(),
    "unidades_top": a.UNIDAD_MEDIDA_PARAMETRO.value_counts().head(12).to_dict(),
    "parametros_top": a.PARAMETRO.value_counts().head(40).to_dict(),
    "ubicaciones_con_10+_fechas": int((a.groupby(["lon", "lat"]).fecha.nunique() >= 10).sum()),
}
res = json.loads(json.dumps(res, default=str))
cols = ["PUNTO_MUESTREO", "TIPO_PUNTO", "COORDINACION", "EXPEDIENTE", "CUC", "fecha", "MATRIZ", "PARAMETRO", "grupo",
        "SIGNO_PARAMETRO", "censurado", "valor", "UNIDAD_MEDIDA_PARAMETRO", "lon", "lat", "zona", "x", "y", "TXUBIGEO"]
a[cols].to_csv(OUT / "oefa_rimac.csv", index=False)
est.to_csv(OUT / "oefa_ubicaciones.csv", index=False)
(OUT / "oefa_resumen.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))
print(json.dumps(res, ensure_ascii=False, indent=1))
