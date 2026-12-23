# Monthly TROPOMI surface NO2 by 2020 CONUS ZCTA

**Main series: May 2018 through December 2025.** Use `no2_zcta_monthly_YYYY.parquet` (8 files, 92 months, 33,300 ZCTAs). The partial 2018 file uses the same archived LUR product as 2019-2025. No January-April 2018 values were inferred. The main Parquet manifest and monthly QC cover only this series.

**Separate comparison product: May-December 2018 only.** `tropomi_24h_v4_0_zcta_monthly_2018.parquet` contains the newer v4.0 monthly means of 24-hour average surface NO2, with its own manifest and QC. **Do not append this file to the main series.** Methods and values differ. The provider advises against using v4.0 for trend analysis.

For either product, join on five-character `zip`, `year` and `month`. The unit of `no2_ppbv` is parts per billion by volume. These are monthly means, not daily values. We computed rasterized zonal means on each product's native 0.01-degree grid using 2020 Census ZCTAs. Where no valid cell was assigned, a nearest valid cell was used. See `value_source`, `fill_distance_m` and `fill_cell`. All final ZCTA-month keys are complete within each product's coverage.

## Sources

- Main series: Nawaz, M. Omar (2026). *Monthly and Annual US TROPOMI Surface NO2 Estimates (~1km x 1km)*, version v2, Zenodo. [Dataset](https://doi.org/10.5281/zenodo.18919769); [related publication](https://doi.org/10.1021/acsestair.4c00153). Source NetCDF version 1.02.
- Comparison product: M. Omar Nawaz, Cardiff University (2026). *Monthly 24-hour average surface NO2 over the contiguous United States from TROPOMI*, TROPOMI_24h v4.0, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Derived here by spatial aggregation; no separate DOI listed in the source NetCDF metadata.
- [US Census Bureau, 2020 ZCTA cartographic boundaries](https://www2.census.gov/geo/tiger/GENZ2020/shp/cb_2020_us_zcta520_500k.zip). Please also cite this release for the aggregation.
