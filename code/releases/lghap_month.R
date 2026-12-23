#!/usr/bin/env Rscript
# One verified archive, one extraction per day, three independent geographies.
source("code/pollution_aggregation/69_aggregate_lghap_daily_pm25_to_county.R")
spatial_helpers <- function(path) {
  env <- new.env(parent = globalenv())
  env$helpers_only <- TRUE
  sys.source(path, envir = env)
  env
}

# Reindex the raster directly for three counties instead of using source_indices.
check_raster <- function(r, cache, check) {
  w <- cache$weights
  vapply(check, function(i) {
    cols <- which(w[i, ] > 0)
    vals <- terra::extract(r, cache$cells[cols])[[1]]
    weighted.mean(vals, as.numeric(w[i, cols]), na.rm = TRUE)
  }, 0.0)
}

write_month <- function(geo, parts, id, n, dates) {
  dat <- rbindlist(parts)
  setorderv(dat, c(id, "date"))
  stopifnot(uniqueN(dat[[id]]) == n, setequal(dat$date, dates),
            nrow(dat) == n * length(dates), !anyDuplicated(dat, by = c(id, "date")),
            all(is.finite(dat$pm25_ug_m3)), all(dat$pm25_ug_m3 >= 0))
  file <- sprintf("lghap_pm25_%s_daily_%s.csv.gz", geo, format(dates[1], "%Y_%m"))
  fwrite(dat, file.path(county_out, file))
  message(file, ": ", nrow(dat), " rows, ", sum(dat$value_source == "nearest_raster_cell"), " fills")
}

args <- commandArgs(TRUE)
if (length(args) != 2L || !grepl("^202[2-5](0[1-9]|1[012])$", args[1])) {
  stop("Usage: Rscript code/releases/lghap_month.R YYYYMM ARCHIVE.zip")
}
ym <- args[1]
path <- normalizePath(args[2], mustWork = TRUE)
first <- as.Date(paste0(ym, "01"), "%Y%m%d")
dates <- seq(first, seq(first, by = "month", length.out = 2L)[2] - 1, by = "day")
year_id <- as.integer(format(first, "%Y"))
month_id <- as.integer(format(first, "%m"))
expected <- paste0("LGHAP.Global_PM25.D001.A", format(dates, "%Y%m%d"), ".nc")
members <- grep("[.]nc$", unzip(path, list = TRUE)$Name, value = TRUE)
if (!identical(sort(basename(members)), expected)) stop("Missing, extra or duplicate days: ", ym)
members <- members[match(expected, basename(members))]
county_out <- file.path("data", "processed", "lghap_v3")
dir.create(county_out, recursive = TRUE, showWarnings = FALSE)
if (!file.exists(county_shp)) {
  archive <- file.path("data", "cache", "cb_2020_us_county_500k.zip")
  dir.create(dirname(county_shp), recursive = TRUE, showWarnings = FALSE)
  if (!file.exists(archive)) {
    download.file("https://www2.census.gov/geo/tiger/GENZ2020/shp/cb_2020_us_county_500k.zip",
                  archive, mode = "wb")
  }
  unzip(archive, exdir = dirname(county_shp))
}

Sys.setenv(TRACT_PM25_TERRA_PROGRESS = "0", TRACT_PM25_REGION_SLUG = "cook_county_il",
           TRACT_PM25_STATEFP = "17", TRACT_PM25_COUNTYFP = "031",
           TRACT_PM25_BBOX_BUFFER_DEG = "0.25", TRACT_PM25_FILL_SEARCH_RADIUS_M = "2000000")
z <- spatial_helpers("code/pollution_aggregation/40_aggregate_lghap_daily_pm25_to_zcta.R")
tr <- spatial_helpers("code/61_aggregate_lghap_daily_pm25_to_tract.R")
tracts <- tr$read_tracts()
tr$output_extent <- tr$set_region_extent(tracts)$output
county <- zcta <- tract <- vector("list", length(dates))
for (i in seq_along(dates)) {
  message(ym, " day ", i, "/", length(dates))
  p <- unzip(path, files = members[i], exdir = tempdir(), junkpaths = TRUE)
  stopifnot(length(p) == 1L, file.exists(p))
  if (i == 1L) {
    grid <- county_read_grid(p)
    if (!file.exists(county_cache)) {
      sf_use_s2(TRUE)
      cache <- county_build_weights(grid)
      sf_use_s2(FALSE)
    } else cache <- readRDS(county_cache)
    stopifnot(identical(cache$boundary_sha256, unname(tools::sha256sum(county_shp))),
              identical(grid$lat, cache$grid$lat), identical(grid$lon, cache$grid$lon))
    template <- county_template(grid)
    zones <- z$make_zone_raster(template, z$read_zctas())
    local_zones <- tr$make_zone_raster(tr$read_pm25_region(p), tracts,
                                       "lghap_pm25_001deg_ncdf_cook_county_il")
  }
  vals <- county_read_values(p, cache)
  county[[i]] <- county_day(vals, cache, dates[i], year_id, month_id,
                            check_day = i == 1L, check_raster = check_raster)
  # The NetCDF array runs from south to north, unlike terra's raster rows.
  r <- rast(template)
  values(r) <- as.vector(t(vals[rev(seq_len(nrow(vals))), , drop = FALSE]))
  names(r) <- "pm25_ug_m3"
  zcta[[i]] <- z$aggregate_zcta_raster(r, dates[i], zones)
  local <- tr$read_pm25_region(p)
  stopifnot(compareGeom(local, local_zones$zones))
  dt <- tr$zonal_mean(local, local_zones)
  dt[, `:=`(date = dates[i], pollutant = "pm25", year = year_id, month = month_id,
            temporal_resolution = "daily")]
  setcolorder(dt, c("tract_geoid", "date", "pollutant", "year", "month", "temporal_resolution"))
  tract[[i]] <- dt
  unlink(p)
}
write_month("county", county, "county_fips", 3108L, dates)
write_month("zcta", zcta, "zip", 33300L, dates)
write_month("tract", tract, "tract_geoid", 1331L, dates)
