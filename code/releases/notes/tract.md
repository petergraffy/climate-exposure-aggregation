# LGHAP v3 daily PM2.5, 2022-2025

1,331 Cook County, Illinois census tracts, 1,944,591 daily observations. This release uses only LGHAP **v3**. It is a separate series from the [earlier release](https://github.com/petergraffy/climate-exposure-aggregation/releases/tag/lghap-pm25-tract-daily-cook-county-il-v1), which used v2 through 2024 and v3 for 2025. The 2025 daily file is identical in both releases.

Use `lghap_pm25_tract_daily_YYYY.csv.gz`. Join on `tract_geoid` (an 11-character string) and `date`. `pm25_ug_m3` is ambient PM2.5 in micrograms per cubic meter. Each value is the arithmetic mean over valid grid cells assigned to the rasterized 2020 Census polygon. Small polygons can have no assigned cell even on a complete source grid.

The daily files contain every date, including February 29, 2024, with no duplicate keys or missing final values. 550,797 daily estimates used a nearest valid grid cell where a polygon lacked usable coverage. See `value_source`, `fill_distance_m`, `fill_cell`, the monthly QC and the SHA-256 manifest.

## Sources

Bai, K., Li, K., Zheng, Z., & Liu, C. (2026). *LGHAP v3: Global daily 1-km gap-free PM2.5 grids*. Zenodo: [2022](https://doi.org/10.5281/zenodo.25182359), [2023](https://doi.org/10.5281/zenodo.25374397), [2024](https://doi.org/10.5281/zenodo.25403418), [2025](https://doi.org/10.5281/zenodo.25387168). [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Spatially aggregated here using [2020 US Census cartographic boundaries](https://www2.census.gov/geo/tiger/GENZ2020/shp/cb_2020_us_tract_500k.zip). Please cite the source datasets and this derived release.
