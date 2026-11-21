# Climate Exposure Aggregation

R workflows for aggregating gridded weather and air pollution to 2020 Census ZIP Code Tabulation Areas (ZCTAs), counties, and census tracts. The processed datasets are available as GitHub release assets.

| Dataset | Geography | Coverage |
| --- | --- | --- |
| [Daily gridMET weather](../../releases/tag/gridmet-zcta-daily-v1) | CONUS ZCTAs | 2005-2025 |
| [Monthly PM2.5 and ozone, annual NO2](../../releases/tag/air-pollution-zcta-v1) | CONUS ZCTAs | PM2.5 and ozone 2005-2023, NO2 2005-2025 |
| [Daily LGHAP PM2.5](../../releases/tag/lghap-pm25-zcta-daily-v1) | CONUS ZCTAs | 2005-2024 |
| [Daily surface ozone](../../releases/tag/o3-zcta-daily-v1) | CONUS ZCTAs | 2005-2024 |
| [Monthly TROPOMI NO2](../../releases/tag/no2-zcta-monthly-v1) | CONUS ZCTAs | 2019-2025 |
| [Daily PM2.5 and ozone](../../releases/tag/lghap-pm25-tract-daily-cook-county-il-v1) | Cook County, IL census tracts | PM2.5 2005-2021, ozone 2005-2024 |
| [Daily and annual LGHAP PM2.5](../../releases/tag/lghap-pm25-county-conus-v1) | CONUS counties | 2005-2024 |
| [Daily and annual surface ozone](../../releases/tag/o3-county-conus-v1) | CONUS counties | 2005-2024 |
| [Annual and monthly surface NO2](../../releases/tag/no2-county-conus-v1) | CONUS counties | Annual 2005-2025, monthly May 2018-December 2025 |

Release notes and accompanying READMEs provide dataset citations, units, and processing details. Keep ZCTA and FIPS codes as strings to preserve leading zeros.

## Build datasets

Run scripts from the repository root. See the [pollution workflows](code/pollution_aggregation/README.md) and [gridMET documentation](docs/gridmet_zcta_daily.md) for inputs and outputs. The main R dependencies are `data.table`, `terra`, `sf`, and `ncdf4`. County aggregation also uses `Matrix` and `exactextractr`. Parquet packaging uses `arrow`, with `dplyr` and `readr` for some workflows.

Place source archives in the locations configured by each script. County workflows use the [2020 Census cartographic county boundaries](https://www2.census.gov/geo/tiger/GENZ2020/shp/cb_2020_us_county_500k.zip) extracted to `data/cache/cb_2020_us_county_500k/`. The ZCTA and tract workflows document or download their own boundaries.
