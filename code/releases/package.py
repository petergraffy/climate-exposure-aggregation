"""Package validated monthly outputs. Never publishes or contacts GitHub."""

import argparse
import calendar
import csv
import shutil
from pathlib import Path

import duckdb
from lghap import GEOS, HERE, OUT, digest

DEST = Path("data/release")
NO2 = Path("data/processed/monthly_no2")
SPECS = {
    "zcta": ("zip", 33300),
    "tract": ("tract_geoid", 1331),
    "county": ("county_fips", 3108),
    "no2": ("zip", 33300),
}
DB = duckdb.connect(config={"threads": 6})
q = DB.execute


def require(ok, message):
    if not ok:
        raise ValueError(message)


def write(path, records):
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(records[0]))
        writer.writeheader()
        writer.writerows(records)


def info(p):
    return {"file": p.name, "size_bytes": p.stat().st_size, "sha256": digest(p)}


def read(p, geo):
    if p.suffix == ".parquet":
        return f"read_parquet('{p.as_posix()}')"
    key, _ = SPECS[geo]
    types = {key: "VARCHAR"}
    if geo == "county":
        types.update(
            state_fips="VARCHAR",
            county_name="VARCHAR",
            date="DATE",
            year="INTEGER",
            month="INTEGER",
            pollutant="VARCHAR",
            temporal_resolution="VARCHAR",
            pm25_ug_m3="DOUBLE",
            valid_area_fraction="DOUBLE",
        )
    else:
        if geo != "no2":
            types["date"] = "DATE"
        types.update(
            pollutant="VARCHAR", year="INTEGER", month="INTEGER", temporal_resolution="VARCHAR"
        )
        types["no2_ppbv" if geo == "no2" else "pm25_ug_m3"] = "DOUBLE"
    types.update(
        value_source="VARCHAR",
        fill_distance_m="DOUBLE",
        fill_cell="INTEGER" if geo == "county" else "DOUBLE",
    )
    return f"read_csv('{p.as_posix()}',header=true,columns={types},nullstr=['','NA'])"


def save(p, sql):
    fmt = (
        "FORMAT PARQUET, COMPRESSION ZSTD, COMPRESSION_LEVEL 9"
        if p.suffix == ".parquet"
        else "FORMAT CSV, HEADER TRUE, COMPRESSION GZIP"
    )
    q(f"copy ({sql}) to '{p.as_posix()}' ({fmt})")


def validate(geo, y, start_month):
    key, n = SPECS[geo]
    no2 = geo == "no2"
    value = "no2_ppbv" if no2 else "pm25_ug_m3"
    period = "month" if no2 else "date"
    days = 13 - start_month if no2 else 365 + calendar.isleap(y)
    src = "exact_area_weighted_mean" if geo == "county" else "zonal_mean"
    extra = "month(date)<>month or year(date)<>year" if not no2 else "false"
    if geo == "county":
        extra += " or valid_area_fraction is null or not (valid_area_fraction between 0 and 1) or state_fips is distinct from left(county_fips,2)"
    pattern = {"tract": "17031[0-9]{6}", "county": "[0-9]{5}"}.get(geo, "[0-9]{5}")
    pollutant = {"no2": "no2", "tract": "pm25"}.get(geo, "pm25_lghap_daily")
    stats = q(f"""select count(*),count(distinct ({key},{period})),count(distinct {key}),count(distinct {period}),
        count(*) filter(where {key} is null or not regexp_full_match({key},'{pattern}')
          or year is distinct from {y} or month is null or month not between {start_month} and 12
          or {period} is null or {extra}
          or {value} is null or not isfinite({value}) or {value}<0
          or pollutant is distinct from '{pollutant}' or temporal_resolution is distinct from '{"monthly" if no2 else "daily"}'
          or value_source is null or value_source not in ('nearest_raster_cell','{src}')
          or (value_source='nearest_raster_cell' and (fill_cell is null or fill_distance_m is null))),
        avg({value}), count(*) filter(where value_source='nearest_raster_cell') from packaged""").fetchone()
    require(
        stats[:5] == (n * days, n * days, n, days, 0),
        f"Bad {geo} keys, values or dates for {y}: {stats}",
    )
    ids = {row[0] for row in q(f"select distinct {key} from packaged").fetchall()}
    return ids, stats[5], stats[6]


def year_file(folder, stem, y, geo, first, out):
    prefix = f"{stem}_{y}"
    paths = [folder / f"{prefix}_{m:02}.csv.gz" for m in range(first, 13)]
    for p in paths:
        if not p.is_file():
            raise FileNotFoundError(p)
    # Use an explicit list so leftover files from other versions cannot enter the release.
    union = " union all ".join(f"select * from {read(p, geo)}" for p in paths)
    q("create or replace temp view monthly_files as " + union)
    key, n = SPECS[geo]
    no2 = geo == "no2"
    name = f"tropomi_24h_v4_0_zcta_monthly_{y}" if folder == NO2 / "v4" else prefix
    dest = out / (name + (".csv.gz" if geo == "tract" else ".parquet"))
    order = "month,zip" if no2 else key + ",date"
    save(dest, f"select * from monthly_files order by {order}")
    q("create or replace temp view packaged as select * from " + read(dest, geo))
    ids, mean, fills = validate(geo, y, first)
    print(name, len(ids), "units;", fills, "nearest-cell fills", flush=True)
    if no2:
        record = dict(
            year=y,
            **info(dest),
            path=dest.name,
            rows=n * len(paths),
            expected_rows=n * len(paths),
            zips=n,
            months=len(paths),
            first_month=first,
            last_month=12,
            missing_values=0,
            mean_no2_ppbv=mean,
            size_mb=round(dest.stat().st_size / 1048576, 1),
        )
    else:
        days = 365 + calendar.isleap(y)
        record = dict(
            **info(dest),
            year=y,
            temporal_resolution="daily",
            rows=n * days,
            units=n,
            dates=days,
            first_date=f"{y}-01-01",
            last_date=f"{y}-12-31",
            missing_values=0,
            nearest_fill_days=fills,
            mean_pm25_ug_m3=mean,
        )
    value = "no2_ppbv" if no2 else "pm25_ug_m3"
    results = q(f"""select month,count(*),count(*) filter(where value_source='nearest_raster_cell'),
        avg({value}),quantile_cont({value},.01),quantile_cont({value},.5),quantile_cont({value},.99)
        from packaged group by month order by month""").fetchall()
    qc = []
    for path, (month, count, filled, avg, p01, p50, p99) in zip(paths, results, strict=True):
        if geo == "county":
            minarea, low, high = q(
                "select min(valid_area_fraction),min(pm25_ug_m3),max(pm25_ug_m3) from packaged where month=?",
                [month],
            ).fetchone()
            row = {
                "year": y,
                "month": month,
                "rows": count,
                "counties": n,
                "dates": count // n,
                "missing_values": 0,
                "nearest_fill_values": filled,
                "min_valid_area_fraction": minarea,
                "mean_pm25": avg,
                "min_pm25": low,
                "max_pm25": high,
                "file": path.name,
                "sha256": digest(path),
            }
        else:
            row = {"year": y, "month": month, "rows": count}
            row["tracts" if geo == "tract" else "zips"] = n
            if not no2:
                row["dates"] = count // n
            row.update(
                missing_values=0,
                zonal_mean_values=count - filled,
                nearest_fill_values=filled,
                mean=avg,
                p01=p01,
                p50=p50,
                p99=p99,
                output=f"{name}_{month:02}.csv.gz",
            )
        qc.append(row)
    return ids, record, qc


def county_annual(folder, manifest):
    daily = read(folder / "lghap_pm25_county_daily_????.parquet", "county")
    annual = folder / "lghap_pm25_county_annual.parquet"
    save(
        annual,
        f"""select county_fips,state_fips,county_name,year,avg(pm25_ug_m3) pm25_ug_m3,count(*)::int as "days",
        min(valid_area_fraction) min_valid_area_fraction,sum((value_source='nearest_raster_cell')::int)::int nearest_fill_days
        from {daily} group by all order by county_fips,year""",
    )
    ck = q(f"""select count(*),count(distinct (county_fips,year)),sum(days),sum(nearest_fill_days),avg(pm25_ug_m3),
        max(abs(pm25_ug_m3-ref)) from {read(annual, "county")} join (select county_fips,year,fsum(pm25_ug_m3)/count(*) ref
        from {daily} group by county_fips,year) using(county_fips,year)""").fetchone()
    require(
        ck[:3] == (12432, 12432, 3108 * 1461)
        and ck[3] == sum(m["nearest_fill_days"] for m in manifest)
        and ck[5] < 1e-10,
        "Annual reconciliation failed",
    )
    q(
        f"copy (select * from {daily} where value_source='nearest_raster_cell' order by date,county_fips) to '{(folder / 'lghap_pm25_county_fill_audit.csv').as_posix()}' (header true)"
    )
    q(
        f"copy (select distinct county_fips,state_fips,county_name from {daily} order by county_fips) to '{(folder / 'county_lookup_2020_conus.csv').as_posix()}' (header true)"
    )
    manifest.append(
        dict(
            **info(annual),
            year="",
            temporal_resolution="annual",
            rows=ck[0],
            units=3108,
            dates=1461,
            first_date="2022-01-01",
            last_date="2025-12-31",
            missing_values=0,
            nearest_fill_days=ck[3],
            mean_pm25_ug_m3=ck[4],
        )
    )


def package(geo):
    no2 = geo == "no2"
    folder = NO2 / "main" if no2 else OUT
    dest = DEST / ("no2_zcta_monthly_v2_and_v4" if no2 else f"lghap_v3/{geo}")
    dest.mkdir(parents=True, exist_ok=True)
    prefix = "no2_zcta_monthly" if no2 else f"lghap_pm25_{geo}_daily"
    ids = None
    manifest = []
    checks = []
    for y in range(2018 if no2 else 2022, 2026):
        keys, rec, qc = year_file(folder, prefix, y, geo, 5 if y == 2018 else 1, dest)
        require(ids is None or keys == ids, "Geography changed across years")
        ids = keys
        manifest.append(rec)
        checks.extend(qc)
    if no2:
        keys, extra, qc = year_file(NO2 / "v4", prefix, 2018, geo, 5, dest)
        require(ids == keys, "Different v4 geographic coverage")
        stem = Path(extra["file"]).stem
        write(dest / (stem + "_manifest.csv"), [extra])
        write(dest / (stem + "_qc.csv"), qc)
        name = prefix + "_parquet_manifest.csv"
    else:
        if geo == "county":
            county_annual(dest, manifest)
        name = f"lghap_pm25_{geo}_manifest.csv"
    write(dest / name, manifest)
    write(dest / (prefix + "_qc_all_months.csv"), checks)
    shutil.copyfile(HERE / "notes" / (geo + ".md"), dest / "README.md")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("products", nargs="+", choices=(*GEOS, "no2"))
    for geo in parser.parse_args().products:
        package(geo)
