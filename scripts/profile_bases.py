from __future__ import annotations

import argparse
import warnings
from pathlib import Path
from typing import Iterable

import pandas as pd


DEFAULT_QUALITY_PATH = Path("data/raw/Calidad_agua_quimicos.csv")
DEFAULT_REPDA_PATH = Path("data/raw/coordenadas_repda_completo.csv")

DATE_HINTS = ("fecha", "date", "anio", "año", "mes", "year")
GEO_HINTS = (
    "lat",
    "latitude",
    "latitud",
    "lon",
    "lng",
    "long",
    "longitud",
    "coord",
    "geog",
    "geo",
    "municipio",
    "estado",
    "cuenca",
    "cuerpo",
    "punto",
)
KEY_HINTS = (
    "id",
    "key",
    "registro",
    "abreviatura",
    "punto",
    "titular",
    "fecha",
    "parametro",
    "numero_descarga",
)
PRIORITY_UNIQUES = [
    "registro",
    "numero_descarga",
    "titular",
    "punto",
    "abreviatura",
    "parametro",
    "fecha",
    "año",
    "año",
    "mes",
    "unidad",
    "uso",
    "estado_descarga",
    "municipio_descarga",
]


def read_csv(path: Path) -> pd.DataFrame:
    # Solo lectura: este script no modifica ningun archivo.
    return pd.read_csv(path)


def print_section(title: str) -> None:
    print(f"\n{'=' * 80}")
    print(title)
    print(f"{'=' * 80}")


def normalize_name(name: str) -> str:
    return name.strip().lower()


def find_columns_by_hints(columns: Iterable[str], hints: Iterable[str]) -> list[str]:
    matches = []
    for column in columns:
        normalized = normalize_name(column)
        if any(hint in normalized for hint in hints):
            matches.append(column)
    return matches


def infer_date_columns(df: pd.DataFrame) -> list[tuple[str, int]]:
    candidates = []
    for column in df.columns:
        normalized = normalize_name(column)
        if not any(hint in normalized for hint in DATE_HINTS):
            continue

        # Suprimimos advertencias de inferencia porque aqui solo queremos diagnostico.
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)
            parsed = pd.to_datetime(df[column], errors="coerce", utc=True)
        parsed_count = int(parsed.notna().sum())
        if parsed_count > 0:
            candidates.append((column, parsed_count))
    return candidates


def likely_join_keys(df_left: pd.DataFrame, df_right: pd.DataFrame) -> list[str]:
    left_cols = {normalize_name(col): col for col in df_left.columns}
    right_cols = {normalize_name(col): col for col in df_right.columns}

    shared = []
    for normalized in sorted(set(left_cols) & set(right_cols)):
        if any(hint in normalized for hint in KEY_HINTS):
            shared.append(left_cols[normalized])
    return shared


def summarize_nulls(df: pd.DataFrame) -> pd.DataFrame:
    summary = pd.DataFrame(
        {
            "column": df.columns,
            "null_count": df.isna().sum().values,
            "null_pct": (df.isna().mean().values * 100).round(2),
        }
    )
    return summary.sort_values(["null_count", "column"], ascending=[False, True])


def summarize_dtypes(df: pd.DataFrame) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "column": df.columns,
            "dtype": [str(dtype) for dtype in df.dtypes],
        }
    )


def selected_unique_columns(df: pd.DataFrame) -> list[str]:
    selected = []
    normalized_map = {normalize_name(col): col for col in df.columns}

    for preferred in PRIORITY_UNIQUES:
        column = normalized_map.get(normalize_name(preferred))
        if column and column not in selected:
            selected.append(column)

    for column in df.columns:
        normalized = normalize_name(column)
        if column in selected:
            continue
        if any(hint in normalized for hint in KEY_HINTS) and column not in selected:
            selected.append(column)

    return selected[:10]


def print_unique_values(df: pd.DataFrame, columns: list[str], max_values: int = 12) -> None:
    if not columns:
        print("No se detectaron columnas clave para resumen de valores unicos.")
        return

    for column in columns:
        series = df[column]
        unique_count = int(series.nunique(dropna=True))
        samples = series.dropna().astype(str).drop_duplicates().head(max_values).tolist()
        print(f"- {column}: {unique_count} unicos")
        print(f"  ejemplos: {samples}")


def print_example_records(df: pd.DataFrame, max_rows: int = 5) -> None:
    preview = df.head(max_rows).fillna("").to_dict(orient="records")
    for idx, record in enumerate(preview, start=1):
        print(f"- registro {idx}: {record}")


def profile_dataset(name: str, path: Path) -> tuple[pd.DataFrame, dict]:
    df = read_csv(path)

    print_section(f"BASE: {name}")
    print(f"Ruta: {path}")
    print(f"Filas: {len(df):,}")
    print(f"Columnas: {len(df.columns):,}")

    print("\nColumnas:")
    for column in df.columns:
        print(f"- {column}")

    print("\nTipos de datos:")
    print(summarize_dtypes(df).to_string(index=False))

    print("\nValores nulos por columna:")
    print(summarize_nulls(df).to_string(index=False))

    unique_cols = selected_unique_columns(df)
    print("\nValores unicos en columnas clave:")
    print_unique_values(df, unique_cols)

    date_columns = infer_date_columns(df)
    print("\nPosibles columnas de fecha:")
    if date_columns:
        for column, parsed_count in date_columns:
            print(f"- {column}: {parsed_count} valores parseables como fecha")
    else:
        print("- No se detectaron columnas de fecha claramente parseables.")

    geo_columns = find_columns_by_hints(df.columns, GEO_HINTS)
    print("\nPosibles columnas geograficas:")
    if geo_columns:
        for column in geo_columns:
            print(f"- {column}")
    else:
        print("- No se detectaron columnas geograficas por nombre.")

    print("\nEjemplos de registros:")
    print_example_records(df)

    metadata = {
        "date_columns": [column for column, _ in date_columns],
        "geo_columns": geo_columns,
        "unique_columns": unique_cols,
    }
    return df, metadata


def print_join_assessment(
    quality_df: pd.DataFrame,
    quality_meta: dict,
    repda_df: pd.DataFrame,
    repda_meta: dict,
) -> None:
    print_section("RELACION ENTRE BASES")

    shared_columns = sorted(set(quality_df.columns) & set(repda_df.columns))
    print("Columnas con el mismo nombre en ambas bases:")
    if shared_columns:
        for column in shared_columns:
            print(f"- {column}")
    else:
        print("- No hay columnas con el mismo nombre.")

    hinted_keys = likely_join_keys(quality_df, repda_df)
    print("\nPosibles llaves para unir ambas bases:")
    if hinted_keys:
        for column in hinted_keys:
            print(f"- {column}")
    else:
        print("- No se detecta una llave directa fuerte por nombre de columna.")

    print("\nLectura metodologica preliminar:")
    print("- Calidad del agua parece estar a nivel medicion: fecha + punto + parametro.")
    print("- REPDA parece estar a nivel descarga o registro de descarga.")
    print("- La relacion mas plausible entre ambas bases parece espacial, no una union directa fila a fila.")
    print("- Columnas candidatas para vinculo contextual: latitud/longitud, municipio, cuerpo receptor, punto.")

    print("\nColumnas geograficas detectadas por base:")
    print(f"- Calidad del agua: {quality_meta['geo_columns']}")
    print(f"- REPDA: {repda_meta['geo_columns']}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Perfila dos bases de datos CSV sin modificarlas."
    )
    parser.add_argument(
        "--quality",
        type=Path,
        default=DEFAULT_QUALITY_PATH,
        help="Ruta a la base de calidad del agua.",
    )
    parser.add_argument(
        "--repda",
        type=Path,
        default=DEFAULT_REPDA_PATH,
        help="Ruta a la base de coordenadas REPDA.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()

    # Perfil de cada base por separado.
    quality_df, quality_meta = profile_dataset("Calidad del agua", args.quality)
    repda_df, repda_meta = profile_dataset("Coordenadas REPDA", args.repda)

    # Evaluacion preliminar de relacion entre ambas bases.
    print_join_assessment(quality_df, quality_meta, repda_df, repda_meta)


if __name__ == "__main__":
    main()
