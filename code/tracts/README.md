# CONUS tracts by exposure decade

This workflow starts with the original grids, not ZCTA averages. It does not
replace the fixed-2020 Cook County releases. The target is the 48 contiguous
states plus DC, including Census water-only tracts. The boundary year is
the latest decennial year **at or before** the observation, not the publication year.

| Observations | Census boundary | Tracts |
| --- | --- | ---: |
| 2000-2009 | [2000 delineations, TIGER/Line 2010](https://www2.census.gov/geo/tiger/TIGER2010/TRACT/2000/) | 64,999 |
| 2010-2019 | [2010 TIGER/Line](https://www2.census.gov/geo/tiger/TIGER2010/TRACT/2010/) | 72,539 |
| 2020-2025 | [2020 TIGER/Line](https://www2.census.gov/geo/tiger/TIGER2020/TRACT/) | 83,776 |

Join within a product using **tract_vintage, tract_geoid, date**. Keep
tract_geoid as an 11-character string. Date is the start of the day, month
or year; annual values are not daily measurements. Do not join across
decades on GEOID alone. Use matched boundary years or a documented crosswalk
for longitudinal analysis. County totals need not match these unweighted means.

## Inputs and targets

These are intended ranges. See the generated coverage.csv for what actually
finished. The study window starts in 2005; the separate annual LGHAP archive
also covers 2000-2004. See the [release index](../../README.md) for source
references and [LGHAP/NO2 guide](../releases/README.md) for product versions.

| Product | Target | Input |
| --- | --- | --- |
| no2_annual | 2005-2025 | Box/NO2/Anenberg et al 2022 Global NO2/*_final_1km.nc through 2020, then annual files in Downloads/18919769.zip |
| no2_monthly | May 2018-Dec 2025 | Downloads/18919769.zip |
| no2_v4 | May-Dec 2018 comparison only | Downloads/monthly.zip |
| pm25_monthly | 2005-2023 | Box/PM2.5/Monthly/Monthly/YYYY, V6GL02.04 |
| o3_monthly | 2005-2023 | Box/O3/CONUS_O3_MDA8_p01_monthly_mean_YYYY.nc |
| o3_daily | 2005-2024 | Downloads/YYYY.zip |
| pm25_lghap_annual | 2000-2021 | RAW/lghap_pm25, native annual files |
| pm25_daily_v2 | 2005-2024 | RAW/lghap_pm25_daily through 2021, then --v2 (defaults to Downloads) |
| pm25_daily_v3 | 2022-2025 | --v3 or temporary verified Zenodo downloads with --fetch-v3 |
| 11 gridMET products | 2005-2025 | RAW/gridmet/VARIABLE_YYYY.nc |

Never append both LGHAP versions for the same dates. For the provider's
series use v2 through 2021 and v3 starting in 2022. Keep the comparison NO2
files separate. Pollutant fields are pm25_ug_m3, o3_ppb and no2_ppbv.
Weather fields retain the source units: tmmx/tmmn K, rmax/rmin %, pr/etr/pet
mm, sph kg/kg, srad W/m2, vs m/s and erc unitless.

## Rebuild or resume

From the climate repository root use R with sf, foreign and the repository
runtime, Python 3.11+ in a virtual environment and curl for optional downloads.
The Census step downloads one state at a time. The permanent cache contains
the grid lookups and the tract list with land area, internal point, source
URL and ZIP checksum. Use a new output folder after changing boundaries or methods.

```sh
python -m pip install -r code/tracts/requirements.txt
Rscript code/tracts/boundaries.R
python code/tracts/aggregate.py no2_monthly no2_v4
python code/tracts/aggregate.py pm25_lghap_annual --start 2000
python code/tracts/aggregate.py all --raw data/raw --fetch-v3
python code/tracts/inventory.py --workers 8 --require-complete
python code/tracts/weather_qa.py --raw data/raw
python code/tracts/spot_check.py
python code/tracts/spot_check.py --raw data/raw
```

Set --raw, --downloads, --box, --v2 and --v3 to source directories as needed.
LGHAP v2 and v3 ZIPs have identical filenames: never point --v3 at a
mixed directory for overlapping years. Use --start and --end to select years
and --months 1 2 for January and February of daily products. --fetch-v3
uses the pinned inventory and temporarily stages a single missing archive
under the output root; it does not delete local source files. Use an offline
copy of Box inputs or explicitly enable --allow-cloud after checking free
space. Box Drive may cache entire remote files on the system drive.
--reserve defaults to 5 GiB. Allow additional space for simultaneous workers,
Box caching and temporary files. Run sequentially on low-storage systems.

The default output is data/processed/tract_conus/PRODUCT/*.parquet. Supply
--out to aggregation and checks for another location. Daily files are monthly
partitions; other files are yearly. Missing or cloud-only files are logged and
produce a nonzero exit. Each partition is written to a temporary file, checked
and renamed. Rerunning skips finished files. inventory.py reopens them and
checks all tract sets, vintage, dates, duplicate keys, finite values and
fill flags. Review coverage.csv before use. spot_check.py independently
tests Illinois cell centers against TIGER polygons for sample dates in daily
ozone (2005, 2011, 2020), annual NO2 (2025) and v3 daily PM2.5 (2025).
It needs the original ZIPs in Downloads and access to Census.
With --raw it instead checks historical LGHAP and gridMET on January 1
of 2006, 2011 and 2020. Centers exactly on a polygon edge can be assigned
to one side: the check requires all interior cells and a subset of edge
cells reproducing the reported count and mean. For gridMET it also checks
the closest valid cell by brute-force great-circle distance for a national
sample, including the ten most distant substitutions in each test year.

The inventory defaults to one worker. Use --workers 8 only with sufficient
RAM; each worker runs a separate DuckDB connection. --require-complete
returns a nonzero status if any expected file is missing. coverage.csv
lists one row per expected partition, including row count, number of fills,
maximum fill distance, file size in bytes, minimum and maximum. When all
partitions pass, long_fills.csv lists each product, vintage and tract with
any substitution over 25 km. It reports land area, internal point, number
of affected periods, earliest and latest affected dates and distance range.
Not every date between those bounds is necessarily affected. Join on
tract_vintage and tract_geoid within product, keeping leading zeros; use
fill_distance_m in the underlying Parquets for exact dates. This is a QA
flag, not an exclusion or a change to the primary data.

Run weather_qa.py after building all weather partitions. It checks paired
keys, humidity bounds and minimum versus maximum for all tract-days.
temperature_inversions.csv lists the original gridMET tmmn and tmmx
values (K) for tract-days where tmmn > tmmx. The script rereads the
corresponding raw source grids and checks both means, the number of source
cells with inverted temperatures and the largest inversion in K. The
2005-2025 build has 2,620 such pairs out of 567,237,594, each confirmed in
the input cells. Use tract_geoid, tract_vintage and date to flag them
when calculating daily ranges. No values are swapped or overwritten.

## Measurement and limitations

GDAL rasterizes full TIGER/Line polygons using cell centers on the native
coordinate lattices. The NAD83 and geographic NetCDF coordinates are treated
as coincident at kilometer resolution. Source orientation and crop are checked
against latitude and longitude arrays. Each value is the unweighted arithmetic
mean of valid cell centers in the tract, in float32. This is not population
weighting, fractional coverage or an estimate at an individual address.

valid_cells is the number contributing to the mean. Zero means substitution
from the nearest valid cell to the Census internal point, measured on a
sphere. fill_distance_m is rounded to meters and null for observed means.
The job rejects substitutions of 200 km or more. Filter with valid_cells > 0
for a sensitivity analysis. Many small urban tracts share a gridMET cell:
51.84% of 2005 tract-days used the fallback. Do not interpret tract identifiers
as evidence of finer meteorological resolution. Use land_m2 from the cache
to identify water-only tracts.

## Package and publish

From the repository root, run the inventory with --require-complete and
weather_qa.py first. Store each product's release assets separately under
data/release/tract_conus/. The package step groups daily files by year,
leaves monthly series in yearly files and combines each annual series in
one file. It checks exact equality of keys, cell counts and fill distances
across the 11 gridMET variables before sharing these columns, and compares
every packaged field to the source after writing. A disagreement stops the
build. Use --reuse to revalidate completed files after an interruption.

```sh
python code/tracts/test_releases.py
python code/tracts/package.py all
python code/tracts/publish.py check all
```

The offline check generates README.md from [the notes](notes) and validates
the filenames, coverage, counts, sizes and SHA-256 digests. For just one
group replace all with gridmet, lghap-v2, lghap-v3, o3-daily, o3-monthly,
pm25-monthly or no2. Each README and its release description include
source citations and boundary provenance. long_fills.csv and coverage.csv
use the source variable IDs, including each gridMET variable separately.
The manifest describes the packaged files; the coverage table's byte
counts describe the original partitions.

Maintainers only: authenticate the GitHub CLI, review and push the code
to main, then run the following against petergraffy/climate-exposure-aggregation.

```sh
python code/tracts/publish.py stage all
python code/tracts/publish.py publish all
python code/tracts/publish.py verify all
```

Staging creates unpublished drafts pinned to the pushed commit. Repeating
stage resumes matching drafts without replacing existing files. Publish
checks the entire selection against GitHub before making any drafts public.
Use verify on already published groups after an interruption. For future
versions use new tags; the scripts do not replace published releases.
