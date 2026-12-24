One Parquet per year with 11 daily variables and shared cell counts and fill distances. Temperatures are **kelvin**, unlike the ZCTA release. Subtract 273.15 for Celsius.

| Field | Daily measure | Unit |
| --- | --- | --- |
| `tmmx`, `tmmn` | Maximum and minimum air temperature | K |
| `rmax`, `rmin` | Maximum and minimum relative humidity | % |
| `pr` | Precipitation | mm |
| `sph` | Specific humidity | kg/kg |
| `srad` | Shortwave radiation | W/m2 |
| `vs` | Wind speed | m/s |
| `etr`, `pet` | Alfalfa and grass reference evapotranspiration | mm |
| `erc` | Energy release component (fuel model G) | unitless |

The roughly 4 km grid requires nearest-cell estimates for 53.2% of tract-days. `temperature_inversions.csv` flags 2,620 tract-days with minimum above maximum, confirmed in the original grid cells. The data are unchanged.

### Source
Abatzoglou, J. T. (2013). Development of gridded surface meteorological data for ecological applications and modelling. *International Journal of Climatology*, 33, 121-131. [Paper](https://doi.org/10.1002/joc.3413) | [gridMET](https://www.climatologylab.org/gridmet.html) | [Source NetCDFs](https://www.northwestknowledge.net/metdata/data/).
