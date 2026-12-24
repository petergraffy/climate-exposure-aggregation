"""Build one validated Parquet partition per product and year or month."""

import argparse
import calendar
import csv
import hashlib
import shutil
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from datetime import date, datetime
from pathlib import Path
from zipfile import ZipFile

import duckdb
import netCDF4 as nc
import numpy as np
from spatial import Grid, vintage

MET = ["tmmx", "tmmn", "rmax", "rmin", "pr", "sph", "srad", "vs", "erc", "etr", "pet"]
PRODUCTS = {
    "no2_monthly": (2018, 2025, "whole", "Surface_NO2", "no2_ppbv"),
    "no2_v4": (2018, 2018, "whole", "surface_no2", "no2_ppbv"),
    "no2_annual": (2005, 2025, "whole", "surface_no2", "no2_ppbv"),
    "pm25_monthly": (2005, 2023, "half", "PM25", "pm25_ug_m3"),
    "o3_monthly": (2005, 2023, "whole", "O3", "o3_ppb"),
    "o3_daily": (2005, 2024, "whole", "mda8", "o3_ppb"),
    "pm25_daily_v2": (2005, 2024, "half", "PM25", "pm25_ug_m3"),
    "pm25_daily_v3": (2022, 2025, "half", "PM25", "pm25_ug_m3"),
    "pm25_lghap_annual": (2000, 2021, "half", "PM25", "pm25_ug_m3"),
    **{p: (2005, 2025, "gridmet", None, p) for p in MET},
}
CON = duckdb.connect(config={"threads": 2, "memory_limit": "1GB"})


def log(*s):
    print(datetime.now().isoformat(timespec="seconds"), *s, flush=True)


def check_space(path, reserve, need=0):
    if shutil.disk_usage(path).free < reserve * 2**30 + need:
        raise OSError(f"Insufficient free space on {path} (reserve {reserve} GiB)")


def local_file(path, args):
    stat = path.stat()
    if getattr(stat, "st_file_attributes", 0) & 0x1000:
        if not args.allow_cloud:
            raise FileNotFoundError(f"Cloud-only: {path}")
        check_space(path.parent, args.reserve, stat.st_size)
    return path


def read_member(z, name):
    return nc.Dataset("memory.nc", memory=z.read(name))


def dates(year, month):
    return [
        date(year, month, d) for d in range(1, calendar.monthrange(year, month)[1] + 1)
    ]


def time_index(f, name):
    t = f[name]
    return [date(v.year, v.month, v.day) for v in nc.num2date(t[:], t.units)]


@contextmanager
def daily_archive(path, args, year, month, product):
    if product == "o3_daily" or year < 2022:
        with ZipFile(local_file(path, args)) as z:
            yield z
        return
    with Path("code/releases/lghap_v3_sources.csv").open() as f:
        (pin,) = [i for i in csv.DictReader(f) if i["month"] == f"{year}{month:02}"]
    with tempfile.TemporaryDirectory(dir=args.out) as tmp:
        if not path.exists() and product.endswith("v3") and args.fetch_v3:
            check_space(args.out, args.reserve, int(pin["bytes"]) + 100_000_000)
            path = Path(tmp) / path.name
            url = f"https://zenodo.org/records/{pin['record']}/files/{path.name}?download=1"
            subprocess.run(
                [
                    "curl",
                    "--fail",
                    "--location",
                    "--retry",
                    "3",
                    "--output",
                    str(path),
                    url,
                ],
                check=True,
            )
        local_file(path, args)
        v3_size = path.stat().st_size == int(pin["bytes"])
        if v3_size != product.endswith("v3"):
            raise ValueError(f"Unexpected LGHAP version: {path}")
        if v3_size:
            with path.open("rb") as f:
                if hashlib.file_digest(f, "md5").hexdigest() != pin["md5"]:
                    raise ValueError(f"LGHAP v3 checksum mismatch: {path}")
        with ZipFile(path) as z:
            yield z


class Product:
    def __init__(self, name, args):
        self.name, self.args = name, args
        self.first, self.last, self.lattice, self.var, self.column = PRODUCTS[name]
        self.grid = None
        self.output = args.out / name
        self.output.mkdir(parents=True, exist_ok=True)

    def read(self, f, year, t=None):
        lattice, var = self.lattice, self.var
        if self.name == "no2_annual" and year <= 2020:
            lattice, var = "anenberg", "Band1"
        if (
            self.grid is None
            or self.grid.vintage != vintage(year)
            or lattice != self.current
        ):
            self.grid = None
            lat, lon = (
                ("Latitude", "Longitude")
                if "Latitude" in f.variables
                else ("lat", "lon")
            )
            self.grid = Grid(year, lattice, f[lat][:], f[lon][:])
            self.current = lattice
        if self.name in MET:
            (var,) = [
                k
                for k, v in f.variables.items()
                if v.dimensions == ("day", "lat", "lon")
            ]
        a = self.grid.read(f, var, t)
        if self.name not in MET:
            a[a <= -900] = np.nan
        if a.ndim == 2:
            return self.grid.reduce(a)
        return [self.grid.reduce(layer) for layer in a]

    def build(self, year, month, ds):
        a, name = self.args, self.name
        if name in MET:
            p = local_file(a.raw / "gridmet" / f"{name}_{year}.nc", a)
            with nc.Dataset(p) as f:
                days = time_index(f, "day")
                i = days.index(ds[0])
                if days[i : i + len(ds)] != ds:
                    raise ValueError("Missing gridMET dates")
                return self.read(f, year, slice(i, i + len(ds)))
        if name == "no2_annual" and year <= 2020:
            p = (
                a.box
                / "NO2"
                / "Anenberg et al 2022 Global NO2"
                / f"{year}_final_1km.nc"
            )
            with nc.Dataset(local_file(p, a)) as f:
                return [self.read(f, year)]
        if name.startswith("no2"):
            v4 = name == "no2_v4"
            archive = "monthly.zip" if v4 else "18919769.zip"
            with ZipFile(local_file(a.downloads / archive, a)) as z:
                results = []
                for dt in ds:
                    if v4:
                        member = f"surface_no2_TROPOMI_24h_monthly_{dt:%Y%m}_v4.0.nc"
                    elif name == "no2_monthly":
                        member = f"monthly_mean_tropomi_lur_conus_surface_no2_{dt:%m%Y}.v1.02_03082026.nc4"
                    else:
                        member = (
                            f"annual_mean_tropomi_lur_conus_surface_no2_{year}.v1.02.nc"
                        )
                    with read_member(z, member) as f:
                        if v4 and time_index(f, "time")[0].replace(day=1) != dt:
                            raise ValueError("Wrong v4 date")
                        results.append(self.read(f, year, 0 if v4 else None))
                return results
        if name == "pm25_lghap_annual":
            p = a.raw / "lghap_pm25" / f"LGHAP.Global_PM25.Y001.A{year}.nc"
            with nc.Dataset(local_file(p, a)) as f:
                return [self.read(f, year)]
        if name == "pm25_monthly":
            p = a.box / "PM2.5" / "Monthly" / "Monthly" / str(year)
            results = []
            for dt in ds:
                file = p / f"V6GL02.04.CNNPM25.NA.{dt:%Y%m}-{dt:%Y%m}.nc"
                with nc.Dataset(local_file(file, a)) as f:
                    results.append(self.read(f, year))
            return results
        if name == "o3_monthly":
            p = a.box / "O3" / f"CONUS_O3_MDA8_p01_monthly_mean_{year}.nc"
            with nc.Dataset(local_file(p, a)) as f:
                if [t.replace(day=1) for t in time_index(f, "time")] != ds:
                    raise ValueError("Wrong monthly ozone dates")
                return self.read(f, year, slice(None))
        if name == "o3_daily":
            p = a.downloads / f"{year}.zip"
        else:
            base = (
                a.v3
                if name.endswith("v3")
                else (a.raw / "lghap_pm25_daily" if year < 2022 else a.v2)
            )
            p = base / f"LGHAP.Global_PM25.D001.M{year}{month:02}.zip"
        with daily_archive(p, a, year, month, name) as z:
            files = [
                m
                for m in z.namelist()
                if m.endswith(".nc") and not Path(m).name.startswith("._")
            ]
            results = []
            for dt in ds:
                filename = (
                    f"{dt:%Y%m%d}.nc"
                    if name == "o3_daily"
                    else f"LGHAP.Global_PM25.D001.A{dt:%Y%m%d}.nc"
                )
                (member,) = [m for m in files if Path(m).name == filename]
                with read_member(z, member) as f:
                    results.append(self.read(f, year))
            return results

    def save(self, path, ds, results):
        grid = self.grid
        if len(results) != len(ds) or len(set(ds)) != len(ds):
            raise ValueError("Period mismatch")
        values, counts, distances = [np.stack(c).T.flatten() for c in zip(*results)]
        if self.name not in MET and (values.min() < 0 or values.max() > 2000):
            raise ValueError(
                f"Out-of-range concentrations {values.min()} to {values.max()}"
            )
        # Sorted by tract then date to compress repeated geography and provenance.
        records = {
            "id": np.repeat(grid.ids, len(ds)),
            "day": np.tile(
                np.array([d.toordinal() for d in ds], np.int32), len(grid.ids)
            ),
            "val": values,
            "n": counts,
            "dist": distances,
        }
        tmp = path.with_suffix(".partial")
        CON.register("batch", records)
        try:
            CON.execute(
                f"""COPY (
                SELECT printf('%011d', id) AS tract_geoid, {grid.vintage}::SMALLINT AS tract_vintage,
                DATE '0001-01-01' + (day-1) AS date, val AS {self.column}, n AS valid_cells,
                IF(n=0,dist,NULL) AS fill_distance_m FROM batch
                ) TO ? (FORMAT parquet, COMPRESSION zstd, COMPRESSION_LEVEL 6)""",
                [str(tmp)],
            )
        finally:
            CON.unregister("batch")
        rows = CON.execute(
            f"""SELECT date, count(*), count(DISTINCT tract_geoid),
            count(*) FILTER (WHERE NOT isfinite({self.column}) OR {self.column} IS NULL
            OR (valid_cells=0) <> (fill_distance_m IS NOT NULL) OR tract_vintage <> {grid.vintage})
            FROM read_parquet(?) GROUP BY date ORDER BY date""",
            [str(tmp)],
        ).fetchall()
        if rows != [(d, len(grid.ids), len(grid.ids), 0) for d in ds]:
            raise ValueError(f"Output verification failed: {rows[:2]}")
        tmp.replace(path)
        log(
            path.name,
            len(values),
            "rows;",
            round(100 * np.mean(counts == 0), 2),
            "% filled;",
            round(values.min().item(), 3),
            "to",
            round(values.max().item(), 3),
            f"({path.stat().st_size / 1e6:.1f} MB)",
        )

    def run(self):
        failures = 0
        for year in range(
            max(self.first, self.args.start), min(self.last, self.args.end) + 1
        ):
            daily = self.name in MET or "_daily" in self.name
            for month in self.args.months if daily else [None]:
                suffix = f"{year}{month:02}" if daily else str(year)
                path = self.output / f"{self.name}_{suffix}.parquet"
                if path.exists():
                    continue
                if daily:
                    ds = dates(year, month)
                elif self.name.endswith("annual"):
                    ds = [date(year, 1, 1)]
                else:
                    first = 5 if year == 2018 and self.name.startswith("no2") else 1
                    ds = [date(year, m, 1) for m in range(first, 13)]
                check_space(self.output, self.args.reserve, 100_000_000)
                try:
                    results = self.build(year, month, ds)
                    self.save(path, ds, results)
                except FileNotFoundError as exc:
                    log("SKIPPED", path.name, exc)
                    failures += 1
        return failures


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("products", nargs="+", choices=[*PRODUCTS, "all"])
    p.add_argument("--raw", type=Path, default=Path("data/raw"))
    p.add_argument("--downloads", type=Path, default=Path.home() / "Downloads")
    p.add_argument("--box", type=Path, default=Path.home() / "Box")
    p.add_argument("--v2", type=Path)
    p.add_argument("--v3", type=Path, default=Path("data/raw/lghap_v3"))
    p.add_argument("--out", type=Path, default=Path("data/processed/tract_conus"))
    p.add_argument("--start", type=int, default=2005)
    p.add_argument("--end", type=int, default=2025)
    p.add_argument(
        "--months", nargs="+", type=int, choices=range(1, 13), default=range(1, 13)
    )
    p.add_argument("--reserve", type=float, default=5)
    p.add_argument("--allow-cloud", action="store_true")
    p.add_argument(
        "--fetch-v3",
        action="store_true",
        help="Temporarily fetch missing v3 ZIPs from Zenodo",
    )
    args = p.parse_args()
    args.v2 = args.v2 or args.downloads
    failures = 0
    for name in PRODUCTS if args.products == ["all"] else args.products:
        log("Starting", name)
        failures += Product(name, args).run()
    log("Finished; unavailable partitions:", failures)
    return int(failures > 0)


if __name__ == "__main__":
    sys.exit(main())
