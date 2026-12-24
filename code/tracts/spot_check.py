"""Independently compare tract means to native cells inside Illinois polygons."""

import argparse
import io
from itertools import combinations
from pathlib import Path
from urllib.request import urlopen
from zipfile import ZipFile

import duckdb
import netCDF4 as nc
import numpy as np
import shapefile
import shapely
from spatial import CACHE, vintage


def polygons(year):
    v = vintage(year)
    stem = "TIGER2020/TRACT" if v == 2020 else f"TIGER2010/TRACT/{v}"
    suffix = {2000: "00", 2010: "10", 2020: ""}[v]
    base = f"tl_{max(2010, v)}_17_tract{suffix}"
    key = "CTIDFP00" if v == 2000 else f"GEOID{suffix}"
    with (
        urlopen(
            f"https://www2.census.gov/geo/tiger/{stem}/{base}.zip", timeout=120
        ) as resp,
        ZipFile(io.BytesIO(resp.read())) as z,
    ):
        parts = {k: io.BytesIO(z.read(f"{base}.{k}")) for k in ["shp", "shx", "dbf"]}
    with shapefile.Reader(**parts) as source:
        return {
            row.record[key]: shapely.geometry.shape(row.shape.__geo_interface__)
            for row in source.iterShapeRecords()
        }


def check(output, product, year, month, shapes, f, variable, col):
    # Do not use the production alignment, group codes or nearest-cell lookup.
    path = output / product / f"{product}_{year}{month}.parquet"
    table = duckdb.execute(
        f"""
        SELECT tract_geoid, {col}, valid_cells
        FROM read_parquet(?) WHERE date=make_date(?,1,1)
        AND starts_with(tract_geoid, '17') AND valid_cells>0 ORDER BY tract_geoid
        """,
        [str(path), year],
    ).fetchall()
    x, y = np.array(f["lon"][:], float), np.array(f["lat"][:], float)
    if np.isclose(abs(np.mean(np.diff(x))), 0.01):
        x, y = x.round(4), y.round(4)
    values = f[variable]
    differences = []
    ties = 0
    for key, saved, n in table[:: max(1, len(table) // 40)]:
        geom = shapes[key]
        west, south, east, north = geom.bounds
        ix = np.flatnonzero((x >= west) & (x <= east))
        iy = np.flatnonzero((y >= south) & (y <= north))
        x0, x1 = ix[0], ix[-1] + 1
        y0, y1 = iy[0], iy[-1] + 1
        xx, yy = np.meshgrid(x[ix], y[iy])
        mask = shapely.contains_xy(geom, xx, yy)
        if values.dimensions == ("lon", "lat"):
            a = values[x0:x1, y0:y1].T
        elif values.dimensions == ("day", "lat", "lon"):
            a = values[0, y0:y1, x0:x1]
        else:
            a = values[y0:y1, x0:x1]
        # GDAL assigns a center exactly on a shared edge to only one side.
        # Require every interior center, plus a feasible set of exact edge ties.
        raw = np.ma.masked_invalid(a[mask]).compressed()
        edge = shapely.intersects_xy(geom, xx, yy) & ~mask
        boundary = np.ma.masked_invalid(a[edge]).compressed()
        if not len(raw) <= n <= len(raw) + len(boundary):
            raise ValueError(
                f"{product} {key}: expected {len(raw)} interior plus up to {len(boundary)} edge cells, found {n}"
            )
        ties += int(len(boundary) > 0)
        total = raw.sum(dtype=float)
        differences.append(
            min(
                abs((total + sum(extra)) / n - saved)
                for extra in combinations(boundary, n - len(raw))
            )
        )
    if len(differences) < 40 or max(differences) > 0.0001:
        raise ValueError(
            f"{product}: {len(differences)} comparisons, errors {differences}"
        )
    print(
        year,
        product,
        len(differences),
        "tracts; boundary ties:",
        ties,
        "maximum difference:",
        max(differences),
        flush=True,
    )


def check_fills(output, year, f):
    # Search every valid gridMET cell with the haversine formula, including for
    # the longest-distance substitutions around the CONUS coast and borders.
    path = output / "tmmx" / f"tmmx_{year}01.parquet"
    points = CACHE / str(vintage(year)) / "tracts.csv"
    sample = duckdb.execute(
        """
        WITH fills AS (
          SELECT tract_geoid, tmmx, fill_distance_m, lat::DOUBLE AS y, lon::DOUBLE AS x
          FROM read_parquet(?) JOIN read_csv(?, all_varchar=true) USING(tract_geoid)
          WHERE valid_cells=0 AND date=make_date(?,1,1)
        )
        (SELECT * FROM fills ORDER BY fill_distance_m DESC LIMIT 10)
        UNION ALL
        (SELECT * FROM fills ORDER BY hash(tract_geoid) LIMIT 30)
        """,
        [str(path), str(points), year],
    ).fetchall()
    field = np.ma.masked_invalid(f["air_temperature"][0])
    iy, ix = np.where(~np.ma.getmaskarray(field))
    lat = np.deg2rad(np.asarray(f["lat"][:], float)[iy])
    lon = np.deg2rad(np.asarray(f["lon"][:], float)[ix])
    if len(sample) != 40:
        raise ValueError("Missing gridMET fill records")
    for geoid, saved, dist, y, x in sample:
        phi, theta = np.deg2rad([y, x])
        h = (
            np.sin((phi - lat) / 2) ** 2
            + np.cos(phi) * np.cos(lat) * np.sin((theta - lon) / 2) ** 2
        )
        i = h.argmin()
        meters = 12742000 * np.arcsin(np.sqrt(h[i]))
        if (
            abs(meters - dist) > 0.51
            or abs(saved - float(field[iy[i], ix[i]])) > 0.0001
        ):
            raise ValueError(f"{year} {geoid} nearest cell mismatch")
    print(year, "verified nearest cells and distances:", len(sample), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, default=Path("data/processed/tract_conus"))
    p.add_argument("--downloads", type=Path, default=Path.home() / "Downloads")
    p.add_argument(
        "--raw",
        type=Path,
        help="Check gridMET and historical LGHAP instead of ozone and 2025 archives",
    )
    p.add_argument("--years", nargs="+", type=int, default=[2006, 2011, 2020])
    args = p.parse_args()
    if args.raw:
        for yr in args.years:
            geos = polygons(yr)
            with nc.Dataset(args.raw / "gridmet" / f"tmmx_{yr}.nc") as src:
                check(args.out, "tmmx", yr, "01", geos, src, "air_temperature", "tmmx")
                check_fills(args.out, yr, src)
            with ZipFile(
                args.raw / "lghap_pm25_daily" / f"LGHAP.Global_PM25.D001.M{yr}01.zip"
            ) as archive:
                (member,) = [
                    m for m in archive.namelist() if m.endswith(f".A{yr}0101.nc")
                ]
                with nc.Dataset("raw.nc", memory=archive.read(member)) as src:
                    check(
                        args.out,
                        "pm25_daily_v2",
                        yr,
                        "01",
                        geos,
                        src,
                        "PM25",
                        "pm25_ug_m3",
                    )
        raise SystemExit(0)
    for yr in (2005, 2011, 2020):
        geos = polygons(yr)
        with (
            ZipFile(args.downloads / f"{yr}.zip") as archive,
            nc.Dataset("raw.nc", memory=archive.read(f"{yr}/{yr}0101.nc")) as src,
        ):
            check(args.out, "o3_daily", yr, "01", geos, src, "mda8", "o3_ppb")
    geos = polygons(2025)
    with (
        ZipFile(args.downloads / "18919769.zip") as archive,
        nc.Dataset(
            "raw.nc",
            memory=archive.read(
                "annual_mean_tropomi_lur_conus_surface_no2_2025.v1.02.nc"
            ),
        ) as src,
    ):
        check(args.out, "no2_annual", 2025, "", geos, src, "surface_no2", "no2_ppbv")
    with ZipFile(args.downloads / "LGHAP.Global_PM25.D001.M202501.zip") as archive:
        (member,) = [m for m in archive.namelist() if m.endswith(".A20250101.nc")]
        with nc.Dataset("raw.nc", memory=archive.read(member)) as src:
            check(
                args.out, "pm25_daily_v3", 2025, "01", geos, src, "PM25", "pm25_ug_m3"
            )
