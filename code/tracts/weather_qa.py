"""Check gridMET min/max pairs and trace temperature inversions to the native cells."""

import argparse
import csv
from datetime import date
from pathlib import Path

import duckdb
import netCDF4 as nc
import numpy as np
from spatial import Grid

DB = duckdb.connect(config={"threads": 6})


def exceptions(root, lo, hi):
    found = []
    for year in range(2005, 2026):
        for month in range(1, 13):
            files = [
                str(root / name / f"{name}_{year}{month:02}.parquet")
                for name in [lo, hi]
            ]
            conditions = f"{lo}>{hi}"
            if lo == "rmin":
                conditions += " OR rmin<0 OR rmax>100"
            # Use the common physical order only if all keys also match.
            query = f"""SELECT a.tract_geoid,a.tract_vintage,a.date,{lo},{hi},
                   a.valid_cells, a.fill_distance_m, b.valid_cells,b.fill_distance_m
                   FROM read_parquet(?) a POSITIONAL JOIN read_parquet(?) b
                   WHERE a.tract_geoid IS DISTINCT FROM b.tract_geoid
                      OR a.tract_vintage IS DISTINCT FROM b.tract_vintage
                      OR a.date IS DISTINCT FROM b.date OR {conditions}"""
            rows = DB.execute(query, files).fetchall()
            if rows:
                rows = DB.execute(
                    f"""
                    SELECT a.tract_geoid,a.tract_vintage,a.date,{lo},{hi},
                        a.valid_cells,a.fill_distance_m,b.valid_cells,b.fill_distance_m
                    FROM read_parquet(?) a FULL JOIN read_parquet(?) b
                    USING(tract_geoid,tract_vintage,date)
                    WHERE {lo} IS NULL OR {hi} IS NULL OR {conditions}
                    ORDER BY a.date,a.tract_geoid""",
                    files,
                ).fetchall()
                if any(row[3] is None or row[4] is None for row in rows):
                    raise ValueError(f"Mismatched keys: {files}")
                found.extend(rows)
    return found


def trace(year, rows, raw):
    # Compare both values with source cells and count native inversions.
    idx = np.array([(row[2] - date(year, 1, 1)).days for row in rows])
    ids = np.array([int(row[0]) for row in rows])
    data = {}
    grid = None
    for field in ["tmmn", "tmmx"]:
        with nc.Dataset(raw / "gridmet" / f"{field}_{year}.nc") as f:
            if grid is None:
                grid = Grid(year, "gridmet", f["lat"][:], f["lon"][:])
            for start in range(0, 366, 61):
                selected = np.where((idx >= start) & (idx < start + 61))[0]
                if not len(selected):
                    continue
                layers = grid.read(f, "air_temperature", slice(start, start + 61))
                for day in np.unique(idx[selected]):
                    layer = layers[day - start]
                    valid = np.isfinite(layer)
                    if not np.array_equal(grid.previous, valid):
                        grid.prepare(valid)
                    for i in np.where(idx == day)[0]:
                        g = np.searchsorted(grid.ids, ids[i])
                        if grid.n[g]:
                            cells = grid.keep[grid.labels == g]
                        else:
                            j = np.searchsorted(grid.empty, g)
                            cells = np.array(
                                [
                                    grid.nearest[0][j] * layer.shape[1]
                                    + grid.nearest[1][j]
                                ]
                            )
                        vals = layer.ravel()[cells]
                        saved = rows[i][3 if field == "tmmn" else 4]
                        if not np.isclose(
                            vals.mean(dtype=float), saved, rtol=0, atol=0.00005
                        ):
                            raise ValueError(f"Unverified {field} at {rows[i]}")
                        data[i, field] = (cells, vals)
    for i, row in enumerate(rows):
        ac, a = data[i, "tmmn"]
        bc, b = data[i, "tmmx"]
        if not np.array_equal(ac, bc):
            raise ValueError(f"Source cells differ: {row}")
        yield [*row, len(a), int((a > b).sum()), float((a - b).max())]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--raw", type=Path, default=Path("data/raw"))
    p.add_argument("--out", type=Path, default=Path("data/processed/tract_conus"))
    args = p.parse_args()
    humidity = exceptions(args.out, "rmin", "rmax")
    if humidity:
        raise ValueError(f"Unexpected humidity values: {humidity[:5]}")
    invalid = exceptions(args.out, "tmmn", "tmmx")
    print("Temperature inversions:", len(invalid), flush=True)
    tmp = args.out / "temperature_inversions.csv.partial"
    with tmp.open("w", newline="") as f:
        report = csv.writer(f)
        report.writerow(
            [
                "tract_geoid",
                "tract_vintage",
                "date",
                "tmmn",
                "tmmx",
                "tmmn_cells",
                "tmmn_fill_m",
                "tmmx_cells",
                "tmmx_fill_m",
                "source_cells",
                "inverted_source_cells",
                "max_source_inversion_k",
            ]
        )
        for year in sorted({row[2].year for row in invalid}):
            rows = [row for row in invalid if row[2].year == year]
            report.writerows(trace(year, rows, args.raw))
            print(year, "checked", len(rows), flush=True)
    tmp.replace(args.out / "temperature_inversions.csv")


if __name__ == "__main__":
    main()
