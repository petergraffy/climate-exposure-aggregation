#!/usr/bin/env Rscript
# Run from the repository root. Keep the two products on independent raster grids.
helpers_only <- TRUE
Sys.setenv(MONTHLY_NO2_TERRA_PROGRESS = "0")
source("code/pollution_aggregation/56_aggregate_monthly_no2_to_zcta.R")
library(ncdf4)
setDTthreads(2L)

aggregate_month <- function(path, modern, y, m) {
  nc <- nc_open(path)
  on.exit(nc_close(nc))
  nm <- if (modern) "surface_no2" else "Surface_NO2"
  variable <- nc$var[[nm]]
  x <- variable$dim[[1]]$vals
  yy <- variable$dim[[2]]$vals
  units <- if (modern) "1e-9" else "ppbv"
  date_field <- if (modern) "time_coverage_start" else "RangeBeginningDate"
  date_format <- if (modern) "%Y-%m-%d" else "%m/%d/%Y"
  date <- as.Date(ncatt_get(nc, 0, date_field)$value, date_format)
  stopifnot(format(date, "%Y%m") == sprintf("%04d%02d", y, m),
            identical(variable$units, units), all(diff(x) > 0), all(diff(yy) > 0))

  r <- rast(path, subds = nm)
  stopifnot(nlyr(r) == 1L, ncol(r) == length(x), nrow(r) == length(yy),
            max(abs(xFromCol(r, seq_along(x)) - x)) < 0.0001,
            max(abs(yFromRow(r, seq_along(yy)) - rev(yy))) < 0.0001)
  # Compare three raster pixels with direct lon/lat indexing before aggregation.
  xy <- cbind(c(-87.63, -118.24, -74.01), c(41.88, 34.05, 40.71))
  raw <- ncvar_get(nc, nm)
  vals <- raw[cbind(colFromX(r, xy[, 1]), length(yy) + 1L - rowFromY(r, xy[, 2]))]
  stopifnot(isTRUE(all.equal(vals, terra::extract(r, xy)[[1]], tolerance = 1e-6)))
  zones <- file.path(cache_dir, "zcta_zone_raster_monthly_no2_conus_001deg_v1.tif")
  if (file.exists(zones)) stopifnot(compareGeom(r, rast(zones)))
  dt <- zonal_mean(r, zcta)
  stopifnot(nrow(dt) == 33300L, uniqueN(dt$zip) == 33300L, all(is.finite(dt$no2_ppbv)),
            all(dt$no2_ppbv >= 0))
  write_result(dt, y, m)
}

args <- commandArgs(TRUE)
if (length(args) < 2L || !args[1] %in% c("main", "v4")) {
  stop("Usage: Rscript code/releases/monthly_no2.R main|v4 ARCHIVE.zip [YYYYMM ...]")
}
modern <- args[1] == "v4"
zip_path <- normalizePath(args[2], mustWork = TRUE)
out_dir <- file.path("data", "processed", "monthly_no2", args[1])
if (modern) cache_dir <- file.path(cache_dir, "tropomi_24h_v4")
dir.create(cache_dir, recursive = TRUE, showWarnings = FALSE)
dir.create(out_dir, recursive = TRUE, showWarnings = FALSE)
if (modern) {
  files <- unzip(zip_path, list = TRUE)$Name
  files <- files[grepl("^surface_no2_TROPOMI_24h_monthly_2018(0[5-9]|1[0-2])_v4[.]0[.]nc$", files)]
  members <- data.table(Name = files, year = 2018L,
                        month = as.integer(sub(".*2018([0-9]{2})_.*", "\\1", files)))
} else {
  years <- 2018:2025
  members <- archive_members(zip_path)[grepl("[.]v1[.]02_.*[.]nc4$", Name)]
}
members[, ym := sprintf("%04d%02d", year, month)]
end <- if (modern) "2018-12-01" else "2025-12-01"
expected <- format(seq(as.Date("2018-05-01"), as.Date(end), by = "month"), "%Y%m")
selected <- if (length(args) > 2L) unique(args[-(1:2)]) else expected
stopifnot(all(selected %in% expected), !anyDuplicated(members$ym), all(selected %in% members$ym))
zcta <- read_zctas()
for (ym in selected) {
  i <- match(ym, members$ym)
  message(args[1], " ", ym)
  path <- unzip(zip_path, files = members$Name[i], exdir = extract_dir, junkpaths = TRUE)
  stopifnot(length(path) == 1L, file.exists(path))
  aggregate_month(path, modern, members$year[i], members$month[i])
  unlink(path)
}
