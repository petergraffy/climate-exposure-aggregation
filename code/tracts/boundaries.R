#!/usr/bin/env Rscript
source("code/r_runtime.R")
ensure_user_library()
suppressPackageStartupMessages(library(sf))
options(timeout = 300)
states <- setdiff(1:56, c(2, 3, 7, 14, 15, 43, 52))
stopifnot(length(states) == 49)
root <- "data/cache/tract_conus"
dir.create(root, recursive = TRUE, showWarnings = FALSE)
# Rasterize all grids that share the same lattice together, cropping to
# each source's actual extent in the NetCDF reader. Coordinates are centers.
grids <- list(
  half = c(-125.995, 50.995, 6200, 2800, .01),
  whole = c(-126, 51, 6201, 2801, .01),
  anenberg = c(-179.54708263515 + 6426 * 0.0083333333,
               -60.04624958115 + 13326 * 0.0083333333, 7440, 3360, 0.0083333333),
  gridmet = c(-124.76666663333334, 49.4, 1386, 585, 1/24)
)
build <- function(year) {
  dest <- file.path(root, year)
  if (file.exists(file.path(dest, "tracts.csv"))) return(invisible(NULL))
  dir.create(dest, showWarnings = FALSE)
  temp <- tempfile()
  dir.create(temp)
  on.exit(unlink(temp, recursive = TRUE))
  suffix <- switch(as.character(year), "2000"="00", "2010"="10", "2020"="")
  key <- if (year == 2000) "CTIDFP00" else paste0("GEOID", suffix)
  stem <- if (year == 2020) "TIGER2020/TRACT" else paste0("TIGER2010/TRACT/", year)
  lookup <- list()
  for (st in states) {
    name <- sprintf("tl_%d_%02d_tract%s", max(year, 2010), st, suffix)
    url <- sprintf("https://www2.census.gov/geo/tiger/%s/%s.zip", stem, name)
    message(format(Sys.time()), " ", year, " ", name)
    archive <- file.path(temp, "state.zip")
    for (attempt in 1:4) {
      ok <- try(download.file(url, archive, mode="wb", quiet=TRUE), silent=TRUE)
      if (identical(ok, 0L)) break
      Sys.sleep(attempt * 2)
    }
    stopifnot(identical(ok, 0L))
    unzip(archive, files=paste0(name, c(".shp", ".shx", ".dbf", ".prj")), exdir=temp)
    shp <- file.path(temp, paste0(name, ".shp"))
    attrs <- foreign::read.dbf(file.path(temp, paste0(name, ".dbf")), as.is=TRUE)
    field <- function(k) as.numeric(attrs[[paste0(k, suffix)]])
    lookup[[name]] <- data.frame(tract_geoid=attrs[[key]], lat=field("INTPTLAT"),
                                 lon=field("INTPTLON"), land_m2=field("ALAND"),
                                 source=url, archive_md5=unname(tools::md5sum(archive)))
    for (g in names(grids)) {
      x <- grids[[g]]
      target <- file.path(temp, paste0(g, ".tif"))
      args <- c("-a", key)
      if (st == 1) {
        bounds <- c(x[1]-x[5]/2, x[2]-(x[4]-.5)*x[5], x[1]+(x[3]-.5)*x[5], x[2]+x[5]/2)
        args <- c(args, "-ot", "Float64", "-te", sprintf("%.12f",bounds), "-ts", x[3:4],
                  "-co", "TILED=YES", "-init", "0")
      }
      gdal_utils("rasterize", shp, target, options=args)
    }
    unlink(file.path(temp, paste0(name, c(".shp", ".shx", ".dbf", ".prj"))))
  }
  ids <- do.call(rbind, lookup)
  stopifnot(all(grepl("^[0-9]{11}$",ids$tract_geoid)), !anyDuplicated(ids$tract_geoid),
            all(is.finite(ids$lon)), all(is.finite(ids$lat)))
  for (g in names(grids)) {
    gdal_utils("translate", file.path(temp,paste0(g,".tif")), file.path(dest,paste0(g,".tif")),
               options=c("-co","COMPRESS=DEFLATE","-co","TILED=YES"))
  }
  write.csv(ids[order(ids$tract_geoid),],file.path(dest,"tracts.csv"),row.names=FALSE)
  message(year, " completed: ", nrow(ids), " tracts")
}
args <- commandArgs(trailingOnly=TRUE)
for (v in if (length(args)) as.integer(args) else c(2020,2010,2000)) build(v)
