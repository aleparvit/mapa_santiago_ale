# Proyecto Rio Santiago

Proyecto de periodismo de datos y mapa web sobre contaminacion del rio Santiago.

## Estructura

- `data/raw/`: datos originales sin modificar
- `data/interim/`: archivos intermedios de limpieza o estandarizacion
- `data/processed/`: datasets finales listos para analisis o visualizacion web
- `scripts/`: scraping, limpieza, transformacion y exportacion
- `app/`: mapa o aplicacion web final
- `docs/`: metodologia, diccionario de datos y decisiones analiticas
- `references/screenshots/`: capturas, referencias visuales y mapas previos

## Regla general

Los archivos en `data/raw/` no deben editarse manualmente. Las transformaciones deben quedar documentadas en `scripts/` y `docs/`.
