Surface NO2 (`no2_ppbv`, parts per billion by volume). Choose one series:

- **Annual:** one file for 2005-2025. The source switches from Mohegh and Anenberg to Nawaz in 2021.
- **Monthly:** one file per year, May 2018-December 2025, Nawaz v2 (NetCDF 1.02). January-April 2018 are not imputed.
- **Comparison only:** `no2_v4_tract_conus_2018.parquet` is the separate TROPOMI_24h v4.0 product for May-December 2018. Do not append it to the main series or use it for trends.

### Sources
- Mohegh, A., & Anenberg, S. (2021). Global surface NO2 concentrations 1990-2020. [Figshare](https://doi.org/10.6084/m9.figshare.12968114). [Anenberg et al. (2022)](https://doi.org/10.1016/S2542-5196(21)00255-2).
- Nawaz, M. O. (2026). Monthly and Annual US TROPOMI Surface NO2 Estimates, v2. [Zenodo](https://doi.org/10.5281/zenodo.18919769). [Nawaz et al. (2025)](https://doi.org/10.1021/acsestair.4c00153).
- Nawaz, M. O., Cardiff University (2026). Monthly 24-hour average surface NO2 over the contiguous United States from TROPOMI, TROPOMI_24h v4.0. No separate DOI specified in the source NetCDF. [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
