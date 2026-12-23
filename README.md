# Climate Exposure Aggregation

Download gridded weather and air pollution estimates aggregated to 2020 Census ZIP Code Tabulation Areas (ZCTAs), counties, and census tracts. CONUS covers the contiguous 48 states and Washington, DC. Keep geographic identifiers as strings to preserve leading zeros.

## LGHAP PM2.5

| Geography | Resolution | LGHAP v3 only | Original series | Join key |
| --- | --- | --- | --- | --- |
| 33,300 CONUS ZCTAs | Daily | [2022-2025](https://github.com/petergraffy/climate-exposure-aggregation/releases/tag/lghap-v3-pm25-zcta-daily) | [2005-2025](https://github.com/petergraffy/climate-exposure-aggregation/releases/tag/lghap-pm25-zcta-daily-v1) | `zip` |
| 3,108 CONUS counties and equivalents | Daily and annual | [2022-2025](https://github.com/petergraffy/climate-exposure-aggregation/releases/tag/lghap-v3-pm25-county-conus) | [2005-2025](https://github.com/petergraffy/climate-exposure-aggregation/releases/tag/lghap-pm25-county-conus-v1) | `county_fips` |
| 1,331 Cook County, IL census tracts | Daily | [2022-2025](https://github.com/petergraffy/climate-exposure-aggregation/releases/tag/lghap-v3-pm25-tract-daily-cook-county-il) | [2005-2025](https://github.com/petergraffy/climate-exposure-aggregation/releases/tag/lghap-pm25-tract-daily-cook-county-il-v1) | `tract_geoid` |

- **For a consistent v3 series**, use the 2022-2025 releases. To follow the [provider's version assignment](https://zenodo.org/records/25403418) over the full period, use the original files through 2021 and v3 from 2022 onward.
- **To reproduce earlier analyses**, the original releases retain v2 for 2005-2024 and v3 for 2025. The 2025 daily files are identical in both series. Select one version per year; overlapping files share names and should be stored in separate folders.

Daily files contain one row per geographic ID and `date`. Join the annual county table on `county_fips` and `year`. Concentration is `pm25_ug_m3` in micrograms per cubic meter. ZCTAs and tracts use rasterized zonal means; counties use area-weighted means. Daily files flag nearest-cell substitutions in `value_source`.

The versions differ even when their overall means are close. Across all matched ZCTA-days, the mean absolute difference was 0.84, 1.20, and 0.84 micrograms per cubic meter in 2022, 2023, and 2024, respectively.

## Weather, Ozone, and NO2

| Dataset | Geography | Coverage |
| --- | --- | --- |
| [Daily gridMET weather](https://github.com/petergraffy/climate-exposure-aggregation/releases/tag/gridmet-zcta-daily-v1) | CONUS ZCTAs | 2005-2025 |
| [Monthly PM2.5 and ozone, annual NO2](https://github.com/petergraffy/climate-exposure-aggregation/releases/tag/air-pollution-zcta-v1) | CONUS ZCTAs | PM2.5 and ozone 2005-2023, NO2 2005-2025 |
| [Daily surface ozone](https://github.com/petergraffy/climate-exposure-aggregation/releases/tag/o3-zcta-daily-v1) | CONUS ZCTAs | 2005-2024 |
| [Daily and annual surface ozone](https://github.com/petergraffy/climate-exposure-aggregation/releases/tag/o3-county-conus-v1) | CONUS counties | 2005-2024 |
| [Daily surface ozone](https://github.com/petergraffy/climate-exposure-aggregation/releases/tag/lghap-pm25-tract-daily-cook-county-il-v1) | Cook County, IL census tracts | 2005-2024 |
| [Monthly TROPOMI surface NO2](https://github.com/petergraffy/climate-exposure-aggregation/releases/tag/no2-zcta-monthly-v1) | CONUS ZCTAs | May 2018-December 2025 |
| [Annual and monthly surface NO2](https://github.com/petergraffy/climate-exposure-aggregation/releases/tag/no2-county-conus-v1) | CONUS counties | Annual 2005-2025, monthly May 2018-December 2025 |

### Monthly NO2 by ZCTA

Use `no2_zcta_monthly_YYYY.parquet` for the 92-month main series. The 2018 file covers May through December using the same [Nawaz source product](https://doi.org/10.5281/zenodo.18919769) as 2019-2025. Join on `zip`, `year`, and `month`; `no2_ppbv` is in parts per billion by volume.

The same release includes `tropomi_24h_v4_0_zcta_monthly_2018.parquet` for comparison only (May-December 2018). **Do not append v4.0 to the main series.** It uses a different model and grid, and the provider advises against using it for trend analysis.

See each release's README and manifests for citations, processing details, coverage checks, and file checksums.

## Build datasets

Run scripts from the repository root. For the releases above, see the [LGHAP v3 and monthly NO2 reproduction guide](code/releases/README.md). It covers source selection, aggregation, packaging with Python and DuckDB, validation against published values, and optional GitHub publication.

See the [other pollution workflows](code/pollution_aggregation/README.md) and [gridMET documentation](docs/gridmet_zcta_daily.md) for older datasets. The main R dependencies are `data.table`, `terra`, `sf`, and `ncdf4`. County aggregation also uses `Matrix` and `exactextractr`. Older packaging scripts use `arrow`, with `dplyr` and `readr` for some workflows.

Place source archives in the locations configured by each script. County workflows use the [2020 Census cartographic county boundaries](https://www2.census.gov/geo/tiger/GENZ2020/shp/cb_2020_us_county_500k.zip) extracted to `data/cache/cb_2020_us_county_500k/`. The ZCTA and tract workflows document or download their own boundaries.
