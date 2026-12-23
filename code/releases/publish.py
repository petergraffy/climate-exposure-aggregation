"""Validate release folders or stage a new release without overwriting existing assets."""

import argparse
import csv
import json
import re
import subprocess
import time

from lghap import GEOS, HERE, digest
from package import DEST, require

REPO = "petergraffy/climate-exposure-aggregation"
TITLES = {
    "zcta": "Daily LGHAP v3 PM2.5 by CONUS ZCTA, 2022-2025",
    "county": "Daily and annual LGHAP v3 PM2.5 by CONUS county, 2022-2025",
    "tract": "Daily LGHAP v3 PM2.5 by Cook County, IL census tract, 2022-2025",
    "no2": "Monthly TROPOMI surface NO2 by CONUS ZCTA, May 2018-December 2025",
}


def gh(*args):
    return subprocess.check_output(["gh", *args], encoding="utf8")


LOCAL_PATH = re.compile(r"(?i)\b[a-z]:[/\\]|/(home|users)/")


def inventory(product):
    is_no2 = product == "no2"
    folder = DEST / ("no2_zcta_monthly_v2_and_v4" if is_no2 else f"lghap_v3/{product}")
    if is_no2:
        extra = "tropomi_24h_v4_0_zcta_monthly_2018"
        data = {f"no2_zcta_monthly_{year}.parquet" for year in range(2018, 2026)} | {
            extra + ".parquet"
        }
        manifests = ["no2_zcta_monthly_parquet_manifest.csv", extra + "_manifest.csv"]
        metadata = {"no2_zcta_monthly_qc_all_months.csv", extra + "_qc.csv"}
    else:
        prefix = "lghap_pm25_" + product
        suffix = ".csv.gz" if product == "tract" else ".parquet"
        data = {f"{prefix}_daily_{year}{suffix}" for year in range(2022, 2026)}
        manifests = [prefix + "_manifest.csv"]
        metadata = {prefix + "_daily_qc_all_months.csv"}
        if product == "county":
            data.add(prefix + "_annual.parquet")
            metadata.update({"county_lookup_2020_conus.csv", prefix + "_fill_audit.csv"})
    expected = data | metadata | set(manifests) | {"README.md"}
    require(
        {p.name for p in folder.iterdir()} == expected,
        "Unexpected or missing files in " + str(folder),
    )
    for p in folder.iterdir():
        require(p.is_file() and not p.is_symlink(), f"Invalid release file: {p}")
        if p.name not in data:
            require(
                not LOCAL_PATH.search(p.read_text(encoding="utf8")),
                f"Local path in {p}",
            )
    require(
        (folder / "README.md").read_bytes() == (HERE / "notes" / (product + ".md")).read_bytes(),
        "Repackage the release notes",
    )
    hashes = {name: digest(folder / name) for name in expected}
    checked = set()
    for name in manifests:
        with (folder / name).open(encoding="utf8") as f:
            for row in csv.DictReader(f):
                file = row["file"]
                require(
                    file not in checked
                    and hashes[file] == row["sha256"]
                    and int(row["missing_values"]) == 0,
                    f"Invalid manifest entry: {file}",
                )
                checked.add(file)
    require(checked == data, "Data files do not match the manifests")
    return folder, hashes


def find(tag):
    releases = json.loads(gh("api", f"repos/{REPO}/releases?per_page=100"))
    return next((r for r in releases if r["tag_name"] == tag), None)


def matches(release, files):
    return (
        release
        and all(a["state"] == "uploaded" for a in release["assets"])
        and {a["name"]: a["digest"] for a in release["assets"]}
        == {n: "sha256:" + h for n, h in files.items()}
    )


def run(product, tag, action):
    folder, files = inventory(product)
    print(product, len(files), "assets checked", flush=True)
    if action == "check":
        return
    require(
        tag and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9.-]+", tag), "Provide an explicit release --tag"
    )
    title = TITLES[product]
    if action == "stage":
        require(find(tag) is None, "Choose a new tag. Existing releases will not be changed.")
        gh(
            "release",
            "create",
            tag,
            "--repo",
            REPO,
            "--draft",
            "--target",
            "main",
            "--title",
            title,
            "--notes-file",
            str(folder / "README.md"),
            *[str(folder / n) for n in sorted(files)],
        )
    for _ in range(10):
        release = find(tag)
        if matches(release, files):
            break
        time.sleep(3)
    require(
        matches(release, files) and release["name"] == title,
        "Remote release differs from the local package",
    )
    require(
        release["body"].replace("\r\n", "\n").strip()
        == (folder / "README.md").read_text(encoding="utf8").strip(),
        "Release notes differ",
    )
    if action == "publish":
        require(release["draft"], "Only a matching draft can be published")
        gh("release", "edit", tag, "--repo", REPO, "--draft=false", "--latest=false")
        release = json.loads(gh("api", f"repos/{REPO}/releases/tags/{tag}"))
        require(
            not release["draft"] and matches(release, files), "Verify published assets manually"
        )
    print(release["html_url"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("product", choices=(*GEOS, "no2"))
    parser.add_argument(
        "--action", choices=("check", "stage", "publish", "verify"), default="check"
    )
    parser.add_argument("--tag")
    args = parser.parse_args()
    run(args.product, args.tag, args.action)
