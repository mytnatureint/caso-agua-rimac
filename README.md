# Calidad del agua del río Rímac frente al ECA, de la cordillera a La Atarjea, 2014–2026

Pregunta del caso: ¿dónde supera el Rímac el estándar de calidad de su tramo antes de llegar a La Atarjea, y desde qué kilómetro?

Página del caso: https://mytnature.com/lab-agua-rimac.html

Este repositorio reúne los scripts de descarga y de procesamiento, el código de las figuras, el explorador interactivo, los datos procesados y las figuras finales del caso 1 de M&T Nature Intelligence.

## Resultados

- Se compararon con el ECA para agua, categoría 1A2, 4 552 resultados de supervisión de OEFA en 70 estaciones sobre ríos clasificados. De esas estaciones, 57 superaron el ECA alguna vez.
- El arsénico supera el ECA en el 49 % de los resultados y el manganeso en el 44 %. En el cauce, entre el río Blanco y Santa Eulalia, el arsénico lo supera en el 79 % de las muestras.
- El plomo supera el ECA en el 9 % de los resultados. Su máximo, 229 veces el estándar, salió de una supervisión del 14 de febrero de 2024 en el km 27.
- En todo el cauce, el 23 % de 197 muestras cumple el ECA en los seis metales a la vez.

- Ninguna de las 21 pruebas de tendencia (siete metales en los tramos con datos suficientes) marca una subida o una bajada.

Las cifras corresponden a la versión 1.0.0 y salen de `figuras/cifras.json`.

Regla de tendencias (`scripts/pipeline/p5_tendencias.py`): la columna `lectura` de `tendencias.csv` dice «sube» o «baja» solo si se cumplen cuatro condiciones: Kendall regional estacional con p < 0,05, Kendall estacional sobre la mediana por campaña con p < 0,10, el mismo signo en las dos pruebas y un intervalo al 90 % de la pendiente de Theil-Sen (método de Gilbert) que excluye el cero. Si falta una, dice «sin tendencia detectable». La condición del intervalo rige desde el 5 de diciembre de 2026; con ella, el cadmio entre el río Blanco y Parac (−10 % al año, intervalo de −65 a +72 %) pasó de «baja» a «sin tendencia detectable».

## Datos

| Fuente | Qué se usa | Licencia | Enlace | En este repositorio |
|---|---|---|---|---|
| OEFA, monitoreo de agua superficial en supervisiones | Resultados por estación y parámetro, 2014–2026 | Open Data Commons Attribution (ODC-BY 1.0), según la ficha de la Plataforma Nacional de Datos Abiertos | [datosabiertos.gob.pe](https://www.datosabiertos.gob.pe/sites/default/files/Monitoreos_AGUA_SUPERFICIAL.csv) | Derivados en `datos/procesados/` |
| ANA, unidades hidrográficas y ríos | Ámbito de la unidad 137554, cauce del Rímac y clasificación de ríos (R.J. 056-2018-ANA) | Sin restricciones de uso según los metadatos de ANA en GEOIDEP; sin licencia estándar | [UnidadesHidrograficas.zip](https://geosnirh.ana.gob.pe/Repositorio/Shape/UnidadesHidrograficas.zip), [Rios.zip](https://geosnirh.ana.gob.pe/Repositorio/Shape/Rios.zip) | Derivados en `datos/procesados/` |
| ANA, puntos de la red de monitoreo de calidad | Puntos de la red en el cauce (figura de huecos) | Sin restricciones de uso según los metadatos de ANA en GEOIDEP; sin licencia estándar | [PuntosdeMuestreo.zip](https://geosnirh.ana.gob.pe/Repositorio/Shape/PuntosdeMuestreo.zip) | Se descarga |
| MINAM, ECA para agua (D.S. 004-2017-MINAM) | Valores del estándar por parámetro y categoría | Texto normativo oficial | [DS-004-2017-MINAM.pdf](https://cdn.www.gob.pe/uploads/document/file/12870/DS-004-2017-MINAM.pdf) | Tabla transcrita en `datos/referencia/` |
| IGN, centros poblados (servicio de IDEP) | Ubicación de cinco pueblos que se rotulan en el mapa | Acceso público; licencia de reutilización no publicada | [geoportal IDEP](https://www.idep.gob.pe/geoportal/rest/services/DATOS_GEOESPACIALES/CENTROS_POBLADOS/MapServer/3) | Se descarga |
| Copernicus DEM GLO-30 | Relieve sombreado del mapa y del explorador | Licencia Copernicus DEM, uso libre con atribución | [copernicus-dem-30m](https://copernicus-dem-30m.s3.amazonaws.com/) | Derivado en `exploradores/explorador/datos/relieve.jpg` |
| Natural Earth, Admin 0 – Countries 1:50m | Contorno del Perú del mapa de ubicación del explorador | Dominio público | [naturalearthdata.com](https://www.naturalearthdata.com/) | Path simplificado dentro de `exploradores/explorador/app.py` |

Los datos crudos no se incluyen. `scripts/descarga/descargar.py` los baja de la fuente original y compara cada archivo con la suma SHA-256 de la descarga de octubre y noviembre de 2026. La ANA vuelve a exportar la capa de puntos de muestreo con frecuencia, así que ese archivo suele cambiar de suma; el script lo avisa y sigue.

Atribución del relieve: produced using Copernicus WorldDEM-30 © DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018 provided under COPERNICUS by the European Union and ESA; all rights reserved.

## Reproducir

Requisitos: [uv](https://docs.astral.sh/uv/) y unos 400 MB libres para los datos crudos. uv instala Python 3.10 si hace falta.

1. Clonar el repositorio.

   ```bash
   git clone https://github.com/mytnatureint/caso-agua-rimac.git
   cd caso-agua-rimac
   ```

2. Crear el entorno con las versiones fijadas en `uv.lock`.

   ```bash
   uv sync --frozen
   ```

3. Descargar los datos crudos en `datos/crudos/` (unos 390 MB; el CSV de OEFA pesa 269 MB). Con el argumento `figuras` baja solo lo que piden las figuras y el explorador (unos 95 MB), que alcanza para los pasos 5 y 6 con los datos procesados incluidos.

   ```bash
   uv run python -I scripts/descarga/descargar.py
   ```

4. Correr el pipeline. Reescribe `datos/procesados/`.

   ```bash
   uv run python -I scripts/pipeline/p1_ambito.py datos/crudos datos/procesados
   uv run python -I scripts/pipeline/p2_oefa.py datos/crudos datos/procesados
   uv run python -I scripts/pipeline/p3_estaciones.py datos/procesados
   uv run python -I scripts/pipeline/p4_eca.py datos/crudos datos/procesados
   uv run python -I scripts/pipeline/p5_tendencias.py datos/procesados
   ```

5. Generar las figuras y `cifras.json` en `figuras/`.

   ```bash
   uv run python -I scripts/figuras/figuras.py datos/procesados datos/crudos figuras
   ```

6. Preparar los datos del explorador y abrirlo.

   ```bash
   uv run python -I exploradores/explorador/preparar_datos.py datos/procesados datos/crudos/dem exploradores/explorador/datos
   uv run shiny run exploradores/explorador/app.py
   ```

Con los crudos de noviembre de 2026, los pasos 4 a 6 reproducen sin diferencias los valores de `datos/procesados/`, los archivos de `exploradores/explorador/datos/`, `figuras/cifras.json` y, píxel a píxel, las figuras.

## Estructura

```
caso-agua-rimac/
├── datos/
│   ├── crudos/          # lo crea scripts/descarga (no se versiona)
│   ├── procesados/      # salidas del pipeline: ámbito, cauce, tramos, estaciones, resultados, tendencias
│   └── referencia/      # valores del ECA transcritos del D.S. 004-2017-MINAM
├── exploradores/
│   └── explorador/      # app de Shiny para Python, preparar_datos.py y sus datos livianos
├── figuras/             # figuras finales (PNG) y cifras.json
├── fuentes/             # IBM Plex Sans y JetBrains Mono (SIL OFL 1.1) para las figuras
├── scripts/
│   ├── descarga/        # descargar.py
│   ├── pipeline/        # p1_ambito … p5_tendencias
│   └── figuras/         # figuras.py
├── pyproject.toml
├── uv.lock
├── CITATION.cff
└── LICENSE
```

## Exploradores

`exploradores/explorador/app.py` es el Explorador del Rímac, hecho con Shiny para Python. Muestra el mapa de estaciones de OEFA según la parte de sus resultados que supera el ECA y la serie de la estación elegida. Sus pestañas son «Cinta del río», «Veces el ECA», «Mezcla», «Tendencias» y «Tabla y descarga», que exporta en CSV los resultados filtrados.

Se muestra en español. Con `?lang=en` en la dirección (de la app o del `index.html` de Shinylive que la envuelve) pasa al inglés: textos, números con punto decimal, tabla y CSV.

En la web corre en el navegador con Shinylive. Para generar esa versión estática:

```bash
uv sync --frozen --group web
uv run shinylive export exploradores/explorador exploradores/explorador_web
python3 -m http.server --directory exploradores/explorador_web 8008
```

Shinylive escribe `<title>Shiny App</title>` y `lang="en"` en `index.html`; en la web se cambian por el título del explorador y `lang="es"`. La exportación pesa unos 110 MB y no se versiona. Carga plotly.js desde cdn.jsdelivr.net y las fuentes desde Google Fonts, así que necesita internet.

## Cómo citar

Moya, D. y Tapia, F. (2026). *Calidad del agua del río Rímac frente al ECA, de la cordillera a La Atarjea, 2014–2026* (versión 1.0.0) [código y datos]. M&T Nature Intelligence. https://github.com/mytnatureint/caso-agua-rimac

Los datos de cita están también en `CITATION.cff`. Al usar los datos procesados, cita además a OEFA como fuente de los resultados de monitoreo.

## Licencia

El código está bajo licencia MIT, © 2026 M&T Nature Intelligence SAC (ver `LICENSE`).

Figuras y textos: CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/). Las figuras deben citar también sus fuentes: OEFA, ANA, MINAM, IGN y Copernicus DEM.

Los datos procesados derivan de fuentes con licencias propias, indicadas en la tabla de datos. Las tipografías de `fuentes/` se distribuyen bajo la SIL Open Font License 1.1, con su texto en la misma carpeta.

La comparación con el ECA no es una evaluación de cumplimiento legal. El ECA se aplica al agua cruda del río, y los resultados vienen de supervisiones de OEFA cerca de operaciones, que no forman una red de vigilancia de la cuenca.
