"""Descarga los datos crudos del caso en datos/crudos/.

Uso:
    python scripts/descarga/descargar.py              # todo (unos 390 MB)
    python scripts/descarga/descargar.py figuras      # solo lo que piden las figuras y el explorador (unos 95 MB)
    python scripts/descarga/descargar.py pipeline     # solo lo que pide el pipeline (unos 290 MB)

Cada archivo se compara con la suma SHA-256 de la descarga original (octubre y noviembre de 2026).
Si la fuente publicó una versión nueva, el script avisa y sigue: los resultados pueden cambiar.
Escribe datos/crudos/MANIFIESTO.json con la fecha, el tamaño y la suma de cada archivo.
"""
import hashlib
import json
import shutil
import ssl
import sys
import urllib.parse
import urllib.request
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import certifi

RAIZ = Path(__file__).resolve().parents[2]
CRUDOS = RAIZ / "datos" / "crudos"
AGENTE = "MyT-casos-publicos/1.0 (+https://mytnature.com)"
SSL = ssl.create_default_context(cafile=certifi.where())  # algunos servidores públicos no envían la cadena completa

DEM = "https://copernicus-dem-30m.s3.amazonaws.com/{t}/{t}.tif"
TESELAS = {
    "Copernicus_DSM_COG_10_S12_00_W077_00_DEM": "d9f8d410da66bfb85c73b957401aea73043f8618cccdb7d1fc76082d30a31130",
    "Copernicus_DSM_COG_10_S12_00_W078_00_DEM": "e9fab0ef193713570816e81f0116da1fa5a7dc12bcfd77ce21d34c20b73607bf",
    "Copernicus_DSM_COG_10_S13_00_W077_00_DEM": "ebd98f2dd44e09e90d36f8fd77bc462a60c151eb42d11ea85c0d74e66cfa4c96",
    "Copernicus_DSM_COG_10_S13_00_W078_00_DEM": "43ce7c68c2188ee5b536c34d42cd40a523e3400db88e66cf74eaee168e3a8dbe",
}

# (grupo, ruta en datos/crudos, url, sha256 original, carpeta donde se extrae el zip)
ARCHIVOS = [
    ("pipeline", "oefa_supervision/Monitoreos_AGUA_SUPERFICIAL.csv",
     "https://www.datosabiertos.gob.pe/sites/default/files/Monitoreos_AGUA_SUPERFICIAL.csv",
     "9f61644f23790447ca6b5984d5024529c8fd576ac3b6606b7fbd85a750263639", None),
    ("pipeline", "ana_hidrografia/UnidadesHidrograficas_ANA.zip",
     "https://geosnirh.ana.gob.pe/Repositorio/Shape/UnidadesHidrograficas.zip",
     "2d5dd3dc4b82f2f0a7e54d99390ab5d39d28787172647cfa911e7e9df623493d", "ana_hidrografia/uh_ana"),
    ("pipeline", "ana_hidrografia/Rios_ANA.zip",
     "https://geosnirh.ana.gob.pe/Repositorio/Shape/Rios.zip",
     "f5812f79f5b6b5f1063ded8cb7523e071cbe85ca6969754906a94f0ef249b0b3", "ana_hidrografia/rios_ana"),
    ("figuras", "ana_hidrografia/PuntosdeMuestreo_ANA.zip",
     "https://geosnirh.ana.gob.pe/Repositorio/Shape/PuntosdeMuestreo.zip",
     "db9690ef49f49ca73657dfbdd61a022c1816c57eb8bb994e8ea7caa39820837f", "ana_hidrografia/puntosdemuestreo_ana"),
] + [("figuras", f"dem/{t}.tif", DEM.format(t=t), s, None) for t, s in TESELAS.items()]

# Centros poblados (IDEP): solo los cinco que se rotulan en el mapa.
PUEBLOS = ("CASAPALCA", "SAN MATEO", "MATUCANA", "CHOSICA", "CHACLACAYO")
IDEP = "https://www.idep.gob.pe/geoportal/rest/services/DATOS_GEOESPACIALES/CENTROS_POBLADOS/MapServer/3/query"


def sha256(ruta):
    h = hashlib.sha256()
    with open(ruta, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def bajar(url, destino):
    destino.parent.mkdir(parents=True, exist_ok=True)
    tmp = destino.with_suffix(destino.suffix + ".parcial")
    req = urllib.request.Request(url, headers={"User-Agent": AGENTE})
    with urllib.request.urlopen(req, timeout=120, context=SSL) as r, open(tmp, "wb") as f:
        shutil.copyfileobj(r, f, 1 << 20)
    tmp.replace(destino)


def extraer(zip_, carpeta):
    """Extrae los archivos del zip en `carpeta`, sin las subcarpetas internas."""
    carpeta.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_) as z:
        for m in z.infolist():
            if m.is_dir():
                continue
            nombre = Path(m.filename).name
            if not nombre or nombre.startswith("."):
                continue
            with z.open(m) as o, open(carpeta / nombre, "wb") as d:
                shutil.copyfileobj(o, d)


def main(grupos):
    CRUDOS.mkdir(parents=True, exist_ok=True)
    manifiesto, avisos = [], []
    for grupo, ruta, url, esperado, carpeta in ARCHIVOS:
        if grupo not in grupos:
            continue
        destino = CRUDOS / ruta
        if destino.exists() and sha256(destino) == esperado:
            print("ya está:", ruta)
        else:
            print("bajando:", ruta)
            bajar(url, destino)
        s = sha256(destino)
        if s != esperado:
            avisos.append(ruta)
        if carpeta:
            extraer(destino, CRUDOS / carpeta)
        manifiesto.append({"ruta": ruta, "url": url, "sha256": s, "igual_al_original": s == esperado,
                           "bytes": destino.stat().st_size})

    if "figuras" in grupos:
        consulta = {
            "where": "NOM_POBLAD IN ({})".format(",".join(f"'{p}'" for p in PUEBLOS)),
            "geometry": "-77.2,-12.2,-76.0,-11.4", "geometryType": "esriGeometryEnvelope", "inSR": "4326",
            "spatialRel": "esriSpatialRelIntersects", "outFields": "NOM_POBLAD,FUENTE", "outSR": "4326",
            "f": "geojson",
        }
        url = IDEP + "?" + urllib.parse.urlencode(consulta)
        destino = CRUDOS / "limites/centros_poblados_contexto.geojson"
        print("bajando: limites/centros_poblados_contexto.geojson")
        bajar(url, destino)
        n = len(json.loads(destino.read_text(encoding="utf-8"))["features"])
        manifiesto.append({"ruta": "limites/centros_poblados_contexto.geojson", "url": url,
                           "sha256": sha256(destino), "puntos": n, "bytes": destino.stat().st_size})

    if "pipeline" in grupos:
        # Valores del ECA transcritos del D.S. 004-2017-MINAM (incluidos en el repositorio).
        destino = CRUDOS / "normas/ECA_agua_valores.csv"
        destino.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(RAIZ / "datos/referencia/ECA_agua_valores.csv", destino)

    previo = CRUDOS / "MANIFIESTO.json"
    registro = json.loads(previo.read_text()) if previo.exists() else {}
    registro.update({m["ruta"]: {**m, "fecha_descarga": datetime.now(timezone.utc).isoformat(timespec="seconds")}
                     for m in manifiesto})
    previo.write_text(json.dumps(registro, ensure_ascii=False, indent=1))
    if avisos:
        print("\nAVISO: estos archivos cambiaron desde la descarga original; los resultados pueden variar:")
        for a in avisos:
            print("  -", a)
    print("listo:", CRUDOS)


if __name__ == "__main__":
    pedidos = set(sys.argv[1:]) or {"pipeline", "figuras"}
    desconocidos = pedidos - {"pipeline", "figuras"}
    if desconocidos:
        sys.exit(f"grupo desconocido: {', '.join(sorted(desconocidos))} (usa «pipeline» o «figuras»)")
    main(pedidos)
