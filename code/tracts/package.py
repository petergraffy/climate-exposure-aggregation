"""Build yearly public Parquets and product-specific QA from an audited tract run."""

import argparse
import csv
import hashlib
import shutil
from pathlib import Path

import duckdb
from aggregate import MET, PRODUCTS
from inventory import expected

HERE = Path(__file__).resolve().parent
SRC = Path("data/processed/tract_conus")
DEST = Path("data/release/tract_conus")
GROUPS = {
    "gridmet": MET,
    "lghap-v2": ["pm25_daily_v2", "pm25_lghap_annual"],
    "lghap-v3": ["pm25_daily_v3"],
    "o3-daily": ["o3_daily"],
    "o3-monthly": ["o3_monthly"],
    "pm25-monthly": ["pm25_monthly"],
    "no2": ["no2_annual", "no2_monthly", "no2_v4"],
}
TITLES = {
    "gridmet": "Daily gridMET weather by CONUS census tract, 2005-2025",
    "lghap-v2": "LGHAP v2 PM2.5 by CONUS census tract, daily 2005-2024 and annual 2000-2021",
    "lghap-v3": "Daily LGHAP v3 PM2.5 by CONUS census tract, 2022-2025",
    "o3-daily": "Daily surface ozone by CONUS census tract, 2005-2024",
    "o3-monthly": "Monthly surface ozone by CONUS census tract, 2005-2023",
    "pm25-monthly": "Monthly WashU PM2.5 by CONUS census tract, 2005-2023",
    "no2": "Surface NO2 by CONUS census tract, annual 2005-2025 and monthly May 2018-Dec 2025",
}
TAGS = {k: f"{k}-tract-conus-v1" for k in GROUPS}
TAGS.update(
    {
        "lghap-v2": "lghap-v2-pm25-tract-conus-v1",
        "lghap-v3": "lghap-v3-pm25-tract-conus-v1",
    }
)
KEYS = ["tract_geoid", "tract_vintage", "date"]
META = ["valid_cells", "fill_distance_m"]
DB = duckdb.connect(
    config={"threads": 4, "memory_limit": "8GB", "preserve_insertion_order": True}
)


def require(ok, why):
    if not ok:
        raise ValueError(why)


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def sources():
    result = {}
    with (SRC / "coverage.csv").open() as f:
        for row in csv.DictReader(f):
            name, period = row["product"], row["period"]
            key = (name, period)
            require(
                row["status"] == "verified" and key not in result, f"Unverified: {key}"
            )
            path = SRC / name / f"{name}_{period}.parquet"
            require(path.stat().st_size == int(row["bytes"]), f"Changed: {path}")
            result[key] = row
    return result


def plans(group):
    for name in GROUPS[group][:1] if group == "gridmet" else GROUPS[group]:
        first, last, *_ = PRODUCTS[name]
        years = range(first, last + 1)
        # Keep small native annual time series together.
        for collection in [years] if name.endswith("_annual") else [[y] for y in years]:
            periods = [period for y in collection for period, _ in expected(name, y)]
            series = "gridmet_daily" if group == "gridmet" else name
            span = f"{first}_{last}" if len(collection) > 1 else str(collection[0])
            yield (
                f"{series}_tract_conus_{span}.parquet",
                (MET if group == "gridmet" else [name]),
                periods,
            )


def query(names, periods):
    # Positional joins are valid only if each source agrees on all keys AND
    # fill metadata. Stop rather than silently recycling one variable's flags.
    tables, checks, measures, paths = [], [], [], []
    for i, name in enumerate(names):
        paths.append([str(SRC / name / f"{name}_{p}.parquet") for p in periods])
        tables.append(f"read_parquet(?) t{i}")
        measures.append(f"t{i}.{PRODUCTS[name][-1]}")
        if i:
            checks.extend(f"t0.{k} IS NOT DISTINCT FROM t{i}.{k}" for k in KEYS + META)
    condition = " AND ".join(checks) or "TRUE"
    return (
        f"""SELECT CASE WHEN {condition} THEN t0.tract_geoid
            ELSE error('gridMET key or source-cell mismatch') END AS tract_geoid,
            t0.tract_vintage, t0.date, {", ".join(measures)}, t0.valid_cells, t0.fill_distance_m
            FROM {" POSITIONAL JOIN ".join(tables)}""",
        paths,
    )


def data_file(dest, names, periods, qc, reuse):
    sql, paths = query(names, periods)
    target = dest.with_suffix(".partial")
    source_rows = [qc[names[0], p] for p in periods]
    count = sum(int(r["rows"]) for r in source_rows)
    if not reuse or not dest.exists():
        if len(names) == len(periods) == 1:
            shutil.copyfile(paths[0][0], target)
        else:
            DB.execute(
                f"COPY ({sql}) TO ? (FORMAT parquet, COMPRESSION zstd, COMPRESSION_LEVEL 6, ROW_GROUP_SIZE 122880)",
                [*paths, str(target)],
            )
    else:
        target = dest
    fields = KEYS + [PRODUCTS[n][-1] for n in names] + META
    require(
        [
            d[0]
            for d in DB.execute(
                "SELECT * FROM read_parquet(?) LIMIT 0", [str(target)]
            ).description
        ]
        == fields,
        f"Schema: {dest}",
    )
    diff = " OR ".join(f"a.{k} IS DISTINCT FROM b.{k}" for k in fields)
    actual, errors, fills = DB.execute(
        f"""
        SELECT count(*), countif({diff}), countif(b.valid_cells=0)
        FROM ({sql}) a POSITIONAL JOIN read_parquet(?) b
    """,
        [*paths, str(target)],
    ).fetchone()
    require(
        actual == count
        and errors == 0
        and fills == sum(int(r["filled"]) for r in source_rows),
        f"Reopened file differs from source: {dest}, {actual}, {errors}, {fills}",
    )
    require(target.stat().st_size < 2**31, f"Too large: {target}")
    if target != dest:
        target.replace(dest)
    print(dest.name, count, "rows verified", dest.stat().st_size, "bytes", flush=True)
    return [
        dest.name,
        count,
        source_rows[0]["first"],
        source_rows[-1]["last"],
        fills,
        dest.stat().st_size,
        digest(dest),
    ]


def subset(folder, name, products):
    with (SRC / name).open() as src, (folder / name).open("w", newline="") as dst:
        reader = csv.DictReader(src)
        writer = csv.DictWriter(dst, fieldnames=reader.fieldnames)
        writer.writeheader()
        writer.writerows(r for r in reader if r["product"] in products)


def build(group, qc, reuse):
    folder = DEST / group
    folder.mkdir(parents=True, exist_ok=True)
    manifest = [
        data_file(folder / file, names, periods, qc, reuse)
        for file, names, periods in plans(group)
    ]
    for name in ["coverage.csv", "long_fills.csv"]:
        subset(folder, name, GROUPS[group])
    if group == "gridmet":
        shutil.copyfile(
            SRC / "temperature_inversions.csv", folder / "temperature_inversions.csv"
        )
    with (folder / "manifest.csv").open("w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["file", "rows", "first", "last", "filled", "bytes", "sha256"])
        writer.writerows(manifest)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("groups", nargs="+", choices=[*GROUPS, "all"])
    parser.add_argument(
        "--reuse",
        action="store_true",
        help="Revalidate rather than rewrite existing Parquets",
    )
    args = parser.parse_args()
    qc = sources()
    for key in GROUPS if args.groups == ["all"] else args.groups:
        build(key, qc, args.reuse)
