"""Paso 4 · Compara cada resultado con el ECA de la categoría de su estación.

- Categoría 1A2 (aguas que pueden potabilizarse con tratamiento convencional) en casi todo el
  río; categoría 3 D1 (riego no restringido) en el tramo bajo, en Lima.
- Metales: fracción total (el ECA expresa concentraciones totales salvo indicación).
- Solo estaciones en el cauce del Rímac o en afluentes clasificados (paso 3).
- Regla de detección: «<» con LD <= ECA → cumple; «<» con LD > ECA → no evaluable.
  «>» con valor >= ECA → supera; si no, no evaluable. Sin signo se lee como «=».
- Solo resultados en mg/L.
- Control de calidad: un resultado más de 3 000 veces la mediana del parámetro en la cuenca
  queda «en revisión» (posible error de unidad o transcripción) y no se cuenta como cumple
  ni como supera. No se corrige ni se borra.

Uso: python -I scripts/pipeline/p4_eca.py datos/crudos datos/procesados
"""
import json
import sys
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd

C, P = Path(sys.argv[1]), Path(sys.argv[2])
TOT = ["Metales.Totales", "Metales.Totales.por.ICP.MS.incluido.Hg"]
DIS = ["Metales.Disueltos", "Metales.Disueltos.por.ICP.MS.incluido.Hg"]
# parámetro OEFA → (parámetro ECA, grupos admitidos)
MAPA = {
    **{m: (m, TOT) for m in ["Aluminio", "Antimonio", "Arsénico", "Bario", "Berilio", "Boro", "Cobalto", "Cobre",
                             "Hierro", "Litio", "Manganeso", "Mercurio", "Níquel", "Plomo", "Selenio", "Talio", "Zinc"]},
    "Arsenico": ("Arsénico", TOT), "Niquel": ("Níquel", TOT), "Cromo": ("Cromo Total", TOT),
    "Cadmio": ("Cadmio", TOT),
    "Sulfatos": ("Sulfatos", ["OTROS"]), "Cianuro WAD": ("Cianuro Wad", ["OTROS"]),
    "Sólidos Totales Suspendidos – SST": ("Sólidos Suspendidos Totales", ["OTROS"]),
    "Solidos Totales Suspendidos-SST": ("Sólidos Suspendidos Totales", ["OTROS"]),
    "Sulfuros": ("Sulfuros", ["OTROS"]), "Cromo Hexavalente": ("Cromo VI", ["OTROS"]),
    "Cromo Hexavalente Total": ("Cromo VI", ["OTROS"]),
}
SUB = {"1-A2": ("1-A2", None), "3-D1": ("3-D1", "Agua para riego no restringido")}

e = pd.read_csv(C / "normas/ECA_agua_valores.csv")
e["v"] = pd.to_numeric(e.valor.astype(str).str.replace("≤", "").str.replace(" ", "").str.replace(",", "."), errors="coerce")
eca = {}
for k, (sub, uso) in SUB.items():
    x = e[(e.subcategoria == sub) & ((e.uso_especifico == uso) if uso else e.uso_especifico.isna())]
    eca[k] = dict(zip(x.parametro, x.v))

a = pd.read_csv(P / "oefa_rimac_estaciones.csv", parse_dates=["fecha"], low_memory=False)
est = gpd.read_file(P / "estaciones.gpkg").set_index("est")
a = a[a.PARAMETRO.isin(MAPA) & a.UNIDAD_MEDIDA_PARAMETRO.eq("mg/L")].copy()
a["param"] = a.PARAMETRO.map(lambda p: MAPA[p][0])
a = a[[g in MAPA[p][1] for p, g in zip(a.PARAMETRO, a.grupo)]]
a = a.join(est[["eca", "ubicacion", "tramo", "km_cauce"]], on="est")
a = a[a.ubicacion != "quebrada sin clasificar"]
# Ámbito del caso: el Rímac y sus afluentes hasta el fin de la categoría 1A2 (km 114, a la altura de La Atarjea).
# Fuera: la quebrada Jicamarca (1375542) y el tramo en categoría 3, ya en Lima.
a = a[a.eca.eq("1-A2") & ~a.tramo.astype(str).str.startswith("1375542")]
a["eca_valor"] = [eca.get(k, {}).get(p, np.nan) for k, p in zip(a.eca, a.param)]
a = a[a.eca_valor.notna()].copy()
s = a.SIGNO_PARAMETRO.fillna("=")
a["estado"] = np.select(
    [s.eq("<") & (a.valor <= a.eca_valor), s.eq("<"),
     s.eq(">") & (a.valor >= a.eca_valor), s.eq(">"),
     a.valor > a.eca_valor],
    ["cumple", "no evaluable", "supera", "no evaluable", "supera"], default="cumple")
med = a[s.eq("=")].groupby("param").valor.median()
a["atipico"] = a.valor > 3000 * a.param.map(med)
a.loc[a.atipico, "estado"] = "en revisión"
a["razon"] = (a.valor / a.eca_valor).round(3)
a.to_csv(P / "comparacion_eca.csv", index=False)

tab = a.pivot_table(index="param", columns="estado", values="valor", aggfunc="size", fill_value=0)
tab["n"] = tab.sum(axis=1)
for c in ("supera", "no evaluable"):
    tab[f"% {c}"] = (100 * tab.get(c, 0) / tab.n).round(1)
tab = tab.sort_values("% supera", ascending=False)
ne = a[a.estado == "no evaluable"].groupby(["param", "eca"]).size().sort_values(ascending=False).head(8)
cauce = a[a.ubicacion.eq("cauce del Rímac")]
res = {
    "comparaciones": len(a), "estaciones": int(a.est.nunique()),
    "por_estado": a.estado.value_counts().to_dict(),
    "en_revision_por_parametro": a[a.atipico].param.value_counts().to_dict(),
    "por_estado_y_ubicacion": a.groupby(["ubicacion", "estado"]).size().unstack(fill_value=0).to_dict("index"),
    "cauce_principal": {"comparaciones": len(cauce), "estaciones": int(cauce.est.nunique()),
                        "por_estado": cauce.estado.value_counts().to_dict()},
    "no_evaluable_principal": {f"{p} ({k})": int(v) for (p, k), v in ne.items()},
    "eca_usado": {k: {p: eca[k].get(p) for p in sorted(set(a.param))} for k in eca},
}
(P / "comparacion_resumen.json").write_text(json.dumps(res, ensure_ascii=False, indent=1, default=str))
print(json.dumps({k: v for k, v in res.items() if k != "eca_usado"}, ensure_ascii=False, indent=1, default=str))
print(tab.to_string())
