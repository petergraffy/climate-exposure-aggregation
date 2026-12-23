# Rebuild LGHAP v3 PM2.5 and monthly NO2

Run these commands from the root of **climate-exposure-aggregation**. The
workflows require no other checkout. Source data, intermediate tables, caches,
logs and packaged assets are local and ignored by Git. A build never uploads data.

## Setup

Use R 4.5 or newer, Python 3.11 or newer, and curl on PATH. The examples use
`python`; substitute `py` on Windows or `python3` on macOS if necessary.
Install Python dependencies in a virtual environment. From an R prompt:

```r
install.packages(c("data.table", "ncdf4", "terra", "sf", "Matrix", "exactextractr"))
```

From a terminal:

```sh
python -m pip install -r code/releases/requirements.txt
python code/releases/test_workflows.py
```

DuckDB writes Parquet and validates both Parquet and compressed CSV files.
R's Arrow package is not required for these workflows. The first run downloads
2020 Census cartographic boundaries for the requested geographies. For offline
use, unpack the Census [ZCTA](https://www2.census.gov/geo/tiger/GENZ2020/shp/cb_2020_us_zcta520_500k.zip),
[county](https://www2.census.gov/geo/tiger/GENZ2020/shp/cb_2020_us_county_500k.zip)
and [tract](https://www2.census.gov/geo/tiger/GENZ2020/shp/cb_2020_us_tract_500k.zip)
archives into `data/cache/<archive name without .zip>/`. Leave all shapefile
components together. The first PM2.5 month builds county weights with
`exactextractr`; later months reuse them and check the boundary hash and grid.

## LGHAP v3

For a one-month test, run:

```sh
python code/releases/lghap.py --start 202501 --end 202501 --download
```

For the full January 2022 through December 2025 series:

```sh
python code/releases/lghap.py --download --discard-downloads --workers 2
python code/releases/package.py zcta county tract
```

- [Source inventory](lghap_v3_sources.csv): 48 monthly ZIPs, with the Zenodo
  record, size and MD5 for each. The data are LGHAP **PM2.5**, not AOD.
  [2022](https://doi.org/10.5281/zenodo.25182359), [2023](https://doi.org/10.5281/zenodo.25374397),
  [2024](https://doi.org/10.5281/zenodo.25403418), [2025](https://doi.org/10.5281/zenodo.25387168).
- To use local archives, put `LGHAP.Global_PM25.D001.MYYYYMM.zip` files in
  `data/raw/lghap_v3/` or supply `--archives "path/to/folder"`. Do not mix
  versions. The filenames match v2 but the content does not. A mismatch
  stops the job; a local ZIP is never replaced or removed.
- With `--download`, missing archives are fetched from Zenodo. Keeping all
  archives requires about 68 GB plus working space. `--discard-downloads`
  uses temporary storage for newly fetched files, including on failure.
  Plan for about 2 GB of temporary disk per worker plus caches and outputs.
  The default is one worker; increase to at most six as memory allows.
- The first uncached month runs alone to initialize shared spatial caches.
  Each worker calls [lghap_month.R](lghap_month.R), extracts one daily file
  at a time and computes all three geographies. Nested ZIP folders are
  accepted; missing or duplicate dates fail. See `logs/lghap_v3_YYYYMM.log`.
- Restart with the same command. The runner checks the source record and
  SHA-256 digests of the three monthly CSV.gz files against a JSON checkpoint
  in `data/processed/lghap_v3/`. To deliberately rebuild a month after a
  method change, remove its checkpoint. Do not run two drivers on the same
  output directory. Packaging requires all 48 months.

| Folder under `data/release/lghap_v3/` | Products | ID |
| --- | --- | --- |
| [zcta](notes/zcta.md) | Daily Parquet, 33,300 CONUS ZCTAs | `zip` |
| [county](notes/county.md) | Daily and annual Parquet, 3,108 CONUS county equivalents | `county_fips` |
| [tract](notes/tract.md) | Daily CSV.gz, 1,331 Cook County, Illinois tracts | `tract_geoid` |

ZCTA and tract means use cells assigned by the original rasterization
(`touches = TRUE`). The county mean weights valid values by overlap fraction
times cell area. A separate raster indexing check on the first day of each
month covers Los Angeles, Cook and New York counties. A polygon without valid
cells uses the existing nearest-cell rule, recorded in `value_source`,
`fill_cell` and `fill_distance_m`. County-year means give equal weight to
each day, including leap day. See the linked product notes for join keys and units.

## Monthly NO2

Supply both archives yourself. Paths in these examples are relative to the
repository root. Keep the two sources separate.

```sh
Rscript code/releases/monthly_no2.R main data/raw/18919769.zip
Rscript code/releases/monthly_no2.R v4 data/raw/monthly.zip
python code/releases/package.py no2
```

| Argument | Source | File in ZIP | Period |
| --- | --- | --- | --- |
| `main` | [Nawaz, Zenodo v2](https://doi.org/10.5281/zenodo.18919769) | `monthly_mean_tropomi_lur_conus_surface_no2_MMYYYY.v1.02_03082026.nc4` | May 2018-December 2025 |
| `v4` | Nawaz, Cardiff University, TROPOMI_24h v4.0, monthly export | `surface_no2_TROPOMI_24h_monthly_YYYYMM_v4.0.nc` | May-December 2018 comparison only |

The main archive uses NetCDF variable `Surface_NO2` (ppbv). v4.0 uses
`surface_no2` (1e-9, also ppbv). The script checks dates, units, coordinate
order and three raw pixels against the raster, then uses a separate zone cache
for each native grid. Both use 2020 CONUS ZCTAs. **Never concatenate the
comparison file with the main series.** The provider warns against treating
v4.0 as a continuation or using it for trends. No January-April 2018 data are
imputed.

Append one or more YYYYMM arguments after the ZIP path to test or regenerate
specific months, e.g. `201805 201901` for the main archive. The script rewrites
the requested months in `data/processed/monthly_no2/main/` or `v4/`. Packaging
requires both complete products. It creates `data/release/no2_zcta_monthly_v2_and_v4/`
with 8 main Parquets, one comparison Parquet, separate QC and manifests and
[release notes](notes/no2.md). Do not use the older 2019-2025 uploader.

## Verification

[package.py](package.py) reopens the generated assets and checks dates,
unique keys, geography sets, finite nonnegative concentrations, fill metadata
and annual county means. SHA-256 manifests describe the files produced by
this build. Compression, row order and floating-point reductions can affect
file hashes across software versions. To check values, download the data
assets from the [published releases](../../README.md) to separate folders:

```sh
python code/releases/verify.py zcta data/reference/v3/zcta
python code/releases/verify.py county data/reference/v3/county
python code/releases/verify.py tract data/reference/v3/tract
python code/releases/verify.py no2 data/reference/no2
```

[verify.py](verify.py) compares schemas, keys and all fields, allowing an
absolute tolerance of 1e-9 for double-precision fields. Use a separate folder
for the original ZCTA release to reproduce the 2022-2024 version comparison:

```sh
python code/releases/compare.py data/reference/original_zcta
```

This writes `output/v2_v3_zcta_comparison.csv`. Each matched ZCTA-day has
equal weight, not population weight. Signed differences are v3 minus v2.

## Optional GitHub publication

Only maintainers need an authenticated GitHub CLI. The default command checks
the local inventory and hashes without a network request. Inspect the files,
citations and version-specific notes before staging. The following example
uses a placeholder **new** tag. Substitute `county`, `tract` or `no2` for the
other products and choose a different tag for each.

```sh
python code/releases/publish.py zcta
python code/releases/publish.py zcta --action stage --tag NEW-TAG
python code/releases/publish.py zcta --action publish --tag NEW-TAG
python code/releases/publish.py zcta --action verify --tag NEW-TAG
```

The target is `petergraffy/climate-exposure-aggregation`. Staging creates
a draft from `main`; publish requires a matching draft. Remote verification
compares the exact local files with GitHub digests. The tool does not overwrite
published assets or make the new release the default latest release. If
staging is interrupted, inspect the draft in GitHub before retrying.
