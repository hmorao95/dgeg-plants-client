# dgeg-plants-client

A typed Python wrapper for the registries of power plants and other energy
installations that Portugal's Direção-Geral de Energia e Geologia (DGEG)
publishes on its
[ArcGIS map server](https://servergeo.dgeg.gov.pt/arcgis/rest/services/Visualizadores)
(CC BY 4.0).

It covers eight layers (wind, solar, hydro, thermal and cogeneration
plants, collective self-consumption schemes, biogas consumers and
natural-gas filling stations): field descriptions, counts and grouped
counts computed on the server, and records as typed
[pandas](https://pandas.pydata.org/) or polars DataFrames, with CSV, Excel,
Parquet and JSON export, an opt-in on-disk cache and a
[python-fire](https://github.com/google/python-fire) command line. No API key
is required.

```python
from dgeg_plants import DgegPlantsClient

with DgegPlantsClient() as client:
    client.counts("solar", "distrito")
    client.records("wind", {"distrito": "Viseu"}, start="2020")
```

The import name is `dgeg_plants`; the distribution is `dgeg-plants-client`.

```{toctree}
:maxdepth: 2
:caption: Guide

installation
usage
layout
```

```{toctree}
:maxdepth: 2
:caption: Reference

api
changelog
```
