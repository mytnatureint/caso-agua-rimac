"""Paso 5 · Tendencias de largo plazo por tramo del Rímac, con datos censurados.

Método (Helsel, Hirsch, Ryberg, Archfield y Gilroy, 2020, USGS TM 4-A3, cap. 12):
- Prueba de Kendall regional y estacional: la S de Mann-Kendall se calcula dentro de cada
  estrato (estación x época) y se suma en el tramo. Así no se compara una estación con otra
  ni lluvias con estiaje.
- Datos bajo el límite de detección: cada resultado es un intervalo ([0, LD] si es «<», [v, v]
  si es detectado). Un par cuenta como subida o bajada solo si los intervalos no se solapan; si
  se solapan, empata (0). No se sustituye el LD por ningún valor.
- Varianza sin corrección por empates (conservadora). Los estratos de un mismo tramo comparten
  campañas, así que la p regional puede ser optimista; por eso se exige que coincida con una
  segunda prueba: Kendall estacional sobre la mediana del tramo en cada campaña.
- Pendiente: Theil-Sen regional, mediana de las pendientes entre pares detectados dentro de cada
  estrato, en mg/L por año y en % por año sobre la mediana del tramo.
- Intervalo de la pendiente al 90 %: método de Gilbert (1987) sobre las pendientes ordenadas, con la
  varianza regional de S (C = 1,645·√Var; rangos (N − C)/2 y (N + C)/2).
- Lectura: «sube» o «baja» solo si Kendall regional da p < 0,05, Kendall por campaña p < 0,10, las dos
  tienen el mismo signo y el intervalo al 90 % de la pendiente excluye el cero (del mismo lado). Si no,
  «sin tendencia detectable». La condición del intervalo se agregó el 05-12-2026 (decisión de Fernando).
- Estrato válido: 4 fechas o más. Tramo válido: 2 estratos o más y 8 años de extensión.
- Época: lluvias de diciembre a abril; estiaje de mayo a noviembre.

Uso: python -I scripts/pipeline/p5_tendencias.py datos/procesados
"""
import json
import sys
from math import erf, sqrt
from pathlib import Path

import numpy as np
import pandas as pd

P = Path(sys.argv[1])
PARAMS = ["Arsénico", "Manganeso", "Cadmio", "Plomo", "Zinc", "Hierro", "Antimonio"]
LLUVIAS = (12, 1, 2, 3, 4)
MIN_FECHAS, MIN_ESTRATOS, MIN_ANIOS = 4, 2, 8

a = pd.read_csv(P / "comparacion_eca.csv", parse_dates=["fecha"], low_memory=False)
a = a[(a.estado != "en revisión") & a.param.isin(PARAMS) & a.ubicacion.eq("cauce del Rímac") & (a.valor > 0)].copy()
conf = json.loads((P / "estaciones_resumen.json").read_text())["confluencias"]
kb, kp, ks = (conf[c]["km_confluencia"] for c in ("1375549", "1375546", "1375544"))
TRAMOS = ["Rímac, cabecera a río Blanco", "Rímac, río Blanco a Qda. Parac", "Rímac, Parac a Santa Eulalia",
          "Rímac, Santa Eulalia a La Atarjea"]
a["tramo_rel"] = pd.cut(a.km_cauce, [-1, kb, kp, ks, 999], labels=TRAMOS, right=False).astype(str)
a["epoca"] = np.where(a.fecha.dt.month.isin(LLUVIAS), "lluvias", "estiaje")
a["cens"] = a.SIGNO_PARAMETRO.eq("<")
a["t"] = a.fecha.dt.year + (a.fecha.dt.dayofyear - 1) / 365.25


def por_fecha(d):
    """Un valor por fecha: mediana de los detectados; si todos son «<», el LD mayor, censurado."""
    det = d[~d.cens]
    if len(det):
        return pd.Series({"v": det.valor.median(), "cens": False, "t": d.t.iloc[0]})
    return pd.Series({"v": d.valor.max(), "cens": True, "t": d.t.iloc[0]})


def s_kendall(v, c):
    lo = np.where(c, 0.0, v)
    hi = v
    s = 0
    for i in range(len(v) - 1):
        j = slice(i + 1, None)
        s += int(np.sum(lo[j] > hi[i])) - int(np.sum(hi[j] < lo[i]))
    return s


def var_s(n):
    return n * (n - 1) * (2 * n + 5) / 18


def p_dos_colas(s, var):
    if var <= 0:
        return 1.0, 0.0
    z = (s - np.sign(s)) / sqrt(var)
    return 1 - erf(abs(z) / sqrt(2)), z


def pendientes(t, v, c):
    m = ~c
    t, v = t[m], v[m]
    out = []
    for i in range(len(v) - 1):
        dt = t[i + 1:] - t[i]
        ok = dt > 0.05
        out.extend(((v[i + 1:] - v[i])[ok] / dt[ok]).tolist())
    return out


filas = []
for (tramo, prm), d in a.groupby(["tramo_rel", "param"]):
    S = V = 0
    slopes, estratos, n_obs = [], 0, 0
    for (_, ep), g in d.groupby(["est", "epoca"]):
        f = g.groupby("fecha").apply(por_fecha, include_groups=False).sort_values("t")
        if len(f) < MIN_FECHAS:
            continue
        v, c, t = f.v.values.astype(float), f.cens.values.astype(bool), f.t.values.astype(float)
        S += s_kendall(v, c)
        V += var_s(len(f))
        slopes += pendientes(t, v, c)
        estratos += 1
        n_obs += len(f)
    anios = d.fecha.dt.year.max() - d.fecha.dt.year.min()
    # segunda prueba: mediana del tramo por campaña, estratificada por época
    camp = d.groupby("fecha").apply(por_fecha, include_groups=False)
    camp["epoca"] = np.where(pd.to_datetime(camp.index).month.isin(LLUVIAS), "lluvias", "estiaje")
    S2 = V2 = 0
    for _, g in camp.sort_values("t").groupby("epoca"):
        if len(g) >= MIN_FECHAS:
            S2 += s_kendall(g.v.values.astype(float), g.cens.values.astype(bool))
            V2 += var_s(len(g))
    valido = estratos >= MIN_ESTRATOS and anios >= MIN_ANIOS
    p1, z1 = p_dos_colas(S, V)
    p2, z2 = p_dos_colas(S2, V2)
    med = d.loc[~d.cens, "valor"].median()
    sen = float(np.median(slopes)) if slopes else np.nan
    ic = [np.nan, np.nan]
    if slopes and V > 0:
        ss, N = np.sort(slopes), len(slopes)
        C = 1.645 * sqrt(V)
        m1, m2 = int(np.floor((N - C) / 2)), int(np.ceil((N + C) / 2))
        if m1 >= 1 and m2 <= N:
            ic = [float(ss[m1 - 1]), float(ss[m2 - 1])]
    if not valido:
        lectura = "datos insuficientes"
    elif (p1 < 0.05 and p2 < 0.10 and np.sign(S) == np.sign(S2) and not np.isnan(ic[0])
          and (ic[0] > 0 if S > 0 else ic[1] < 0)):  # el intervalo excluye el cero del lado de S
        lectura = "sube" if S > 0 else "baja"
    else:
        lectura = "sin tendencia detectable"
    filas.append({"tramo": tramo, "param": prm, "estratos": estratos, "fechas_estrato": n_obs, "campanas": len(camp),
                  "anio_ini": int(d.fecha.dt.year.min()), "anio_fin": int(d.fecha.dt.year.max()),
                  "pct_censurado": round(100 * d.cens.mean(), 1),
                  "S_regional": S, "p_regional": round(p1, 4), "S_campanas": S2, "p_campanas": round(p2, 4),
                  "sen_mg_L_anio": sen, "mediana_mg_L": med,
                  "sen_pct_anio": round(100 * sen / med, 1) if med and not np.isnan(sen) else None,
                  "ic90_pct_anio": [float(round(100 * x / med, 1)) for x in ic] if med and not np.isnan(ic[0]) else None,
                  "lectura": lectura})

r = pd.DataFrame(filas)
r["orden"] = r.tramo.map({t: i for i, t in enumerate(TRAMOS)})
r = r.sort_values(["orden", "param"]).drop(columns="orden")
r.to_csv(P / "tendencias.csv", index=False)
(P / "tendencias.json").write_text(json.dumps({
    "metodo": "Kendall regional estacional con datos censurados por intervalos; confirmación con Kendall estacional "
              "por campaña; pendiente Theil-Sen regional entre pares detectados",
    "criterios": {"min_fechas_estrato": MIN_FECHAS, "min_estratos": MIN_ESTRATOS, "min_anios": MIN_ANIOS,
                  "p_regional": 0.05, "p_campanas": 0.10, "intervalo_90_excluye_cero": True,
                  "meses_lluvias": list(LLUVIAS)},
    "resultados": r.replace({np.nan: None}).to_dict("records")}, ensure_ascii=False, indent=1))
pd.set_option("display.width", 220)
print(r[["tramo", "param", "estratos", "anio_ini", "anio_fin", "pct_censurado", "p_regional", "p_campanas",
         "sen_pct_anio", "ic90_pct_anio", "lectura"]].to_string(index=False))
