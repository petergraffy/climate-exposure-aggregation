"""Audit all finished partitions and report missing source periods, including gaps."""

import argparse
import csv
from concurrent.futures import ProcessPoolExecutor
from contextlib import nullcontext
from datetime import date
from pathlib import Path

from aggregate import CON, MET, PRODUCTS, dates
from spatial import CACHE, vintage


def expected(name, year):
    if name in MET or "_daily" in name:
        for m in range(1, 13):
            yield f"{year}{m:02}", dates(year, m)
    elif name.endswith("annual"):
        yield str(year), [date(year, 1, 1)]
    else:
        first = 5 if year == 2018 and name.startswith("no2") else 1
        yield str(year), [date(year, m, 1) for m in range(first, 13)]


def audit(path, col, ds):
    v = vintage(ds[0].year)
    # Key checks by date in aggregate.py; independently check geography sets,
    # period bounds and provenance on disk, including on resumed runs.
    geo = CACHE / str(v) / "tracts.csv"
    data = CON.execute(
        f"""
        WITH per_tract AS (
            SELECT tract_geoid, min(date) AS first_day, max(date) AS last_day,
              count(*) AS n, count(DISTINCT date) AS nd, sum((valid_cells=0)::INT) AS filled,
              max(fill_distance_m) AS max_m, min({col}) AS lo, max({col}) AS hi,
              count(*) FILTER (WHERE NOT isfinite({col}) OR {col} IS NULL
                OR tract_vintage IS DISTINCT FROM {v} OR valid_cells IS NULL
                OR valid_cells < 0 OR (valid_cells=0) <> (fill_distance_m IS NOT NULL)
                OR fill_distance_m < 0 OR fill_distance_m > 200000
                OR date IS NULL OR date NOT IN (SELECT unnest(?))) AS invalid
            FROM read_parquet(?) GROUP BY tract_geoid
        )
        SELECT count(*), min(first_day), max(last_day), sum(n), sum(filled), max(max_m),
          min(lo), max(hi),
          count(*) FILTER (WHERE a.tract_geoid IS NULL OR b.tract_geoid IS NULL
          OR n <> ? OR nd <> ? OR invalid > 0)
        FROM per_tract a FULL JOIN read_csv(?, all_varchar=true) b USING(tract_geoid)
        """,
        [ds, str(path), len(ds), len(ds), str(geo)],
    ).fetchone()
    if data[-1] or data[1:3] != (ds[0], ds[-1]):
        raise ValueError(f"Partition failed audit: {path}, {data}")
    return data


def check_period(job):
    path, col, ds, fields = job
    if not path.is_file():
        return [*fields, "missing", *([""] * 9)]
    result = audit(path, col, ds)
    return [*fields, "verified", *result[:6], path.stat().st_size, *result[6:8]]


def long_fills(root):
    """Summarize unusually distant substitutions separately, not as exclusions."""
    temp = root / "long_fills.csv.partial"
    with temp.open("w", newline="") as f:
        report = csv.writer(f)
        report.writerow(
            [
                "product",
                "tract_vintage",
                "tract_geoid",
                "land_m2",
                "lat",
                "lon",
                "periods_over_25km",
                "first",
                "last",
                "min_distance_m",
                "max_distance_m",
            ]
        )
        for v in (2000, 2010, 2020):
            geo = CACHE / str(v) / "tracts.csv"
            for name, (start, end, *_rest) in PRODUCTS.items():
                files = [
                    str(root / name / f"{name}_{period}.parquet")
                    for year in range(start, end + 1)
                    if vintage(year) == v
                    for period, _ in expected(name, year)
                ]
                if not files:
                    continue
                rows = CON.execute(
                    """
                    WITH flagged AS (
                        SELECT tract_geoid, count(*) AS n, min(date) AS first_day,
                               max(date) AS last_day, min(fill_distance_m) AS lo,
                               max(fill_distance_m) AS hi
                        FROM read_parquet(?) WHERE fill_distance_m > 25000
                        GROUP BY tract_geoid
                    )
                    SELECT tract_geoid, land_m2, lat, lon, n, first_day, last_day, lo, hi
                    FROM flagged JOIN read_csv(?, all_varchar=true) USING (tract_geoid)
                    ORDER BY hi DESC, tract_geoid
                """,
                    [files, str(geo)],
                ).fetchall()
                report.writerows([name, v, *row] for row in rows)
    temp.replace(root / "long_fills.csv")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("data/processed/tract_conus"))
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--require-complete", action="store_true")
    args = parser.parse_args()
    if args.workers < 1:
        parser.error("--workers must be positive")
    root = args.out
    pending = 0
    staging = root / "coverage.csv.partial"
    executor = ProcessPoolExecutor(args.workers) if args.workers > 1 else nullcontext()
    with executor as pool, staging.open("w", newline="") as f:
        report = csv.writer(f)
        report.writerow(
            [
                "product",
                "period",
                "tract_vintage",
                "status",
                "tracts",
                "first",
                "last",
                "rows",
                "filled",
                "max_fill_m",
                "bytes",
                "minimum",
                "maximum",
            ]
        )
        for name, (start, end, _, _, col) in PRODUCTS.items():
            jobs = []
            for year in range(start, end + 1):
                for period, ds in expected(name, year):
                    path = root / name / f"{name}_{period}.parquet"
                    fields = [name, period, vintage(year)]
                    jobs.append((path, col, ds, fields))
            total = len(jobs)
            results = list((pool.map if pool else map)(check_period, jobs))
            report.writerows(results)
            verified = [r for r in results if r[3] == "verified"]
            done = len(verified)
            pending += total - done
            rows = sum(r[7] for r in verified)
            filled = sum(r[8] for r in verified)
            print(
                f"{name}: {done}/{total} files, {rows:,} rows, {filled:,} filled",
                flush=True,
            )
    staging.replace(root / "coverage.csv")
    if pending and args.require_complete:
        raise SystemExit(f"Missing {pending} partitions. See coverage.csv.")
    if not pending:
        long_fills(root)


if __name__ == "__main__":
    main()
