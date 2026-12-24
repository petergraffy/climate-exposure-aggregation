### Geography and use
Derived from the original grids for the 48 contiguous states and DC. The tract vintage changes in 2010 and 2020. Cite the source above, the [US Census Bureau TIGER/Line](https://www.census.gov/geographies/mapping-files/time-series/geo/tiger-line-file.html) boundaries used below, and this release for the spatial aggregation.

| Exposure years, where available | Tract vintage | Tracts |
| --- | --- | ---: |
| 2000-2009 | [2000](https://www2.census.gov/geo/tiger/TIGER2010/TRACT/2000/) | 64,999 |
| 2010-2019 | [2010](https://www2.census.gov/geo/tiger/TIGER2010/TRACT/2010/) | 72,539 |
| 2020-2025 | [2020](https://www2.census.gov/geo/tiger/TIGER2020/TRACT/) | 83,776 |

Join within one series on `tract_vintage`, `tract_geoid` (11-character string) and `date` (period start). A GEOID alone does not guarantee the same boundary across decades.

Values are unweighted means of valid grid centers in the tract. `valid_cells=0` means the nearest valid grid cell to the Census internal point was used; `fill_distance_m` is its distance in meters. Water-only tracts are included.

`manifest.csv` contains SHA-256 checksums and counts per Parquet. `coverage.csv` describes the source partitions before packaging. `long_fills.csv` summarizes fills over 25 km, not exclusions. [Methods and reproduction](https://github.com/petergraffy/climate-exposure-aggregation/blob/main/code/tracts/README.md).
