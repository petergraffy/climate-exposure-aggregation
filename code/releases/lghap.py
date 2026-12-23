"""Download and aggregate verified LGHAP v3 monthly archives from the repository root."""

import argparse
import csv
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = Path("data/processed/lghap_v3")
GEOS = ("zcta", "county", "tract")


def sources():
    with (HERE / "lghap_v3_sources.csv").open(encoding="ascii") as f:
        return {r["month"]: r for r in csv.DictReader(f)}


def digest(path, algorithm="sha256"):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, algorithm).hexdigest()


def outputs(ym):
    return [OUT / f"lghap_pm25_{g}_daily_{ym[:4]}_{ym[4:]}.csv.gz" for g in GEOS]


def complete(row):
    ym = row["month"]
    marker = OUT / f"{ym}.json"
    if not marker.exists():
        return False
    saved = json.loads(marker.read_text())
    return saved["source"] == row and all(
        p.is_file() and saved["sha256"].get(p.name) == digest(p) for p in outputs(ym)
    )


def verify(path, row):
    if path.stat().st_size != int(row["bytes"]) or digest(path, "md5") != row["md5"]:
        raise ValueError(
            f"{path} does not match Zenodo v3. Do not reuse v2 archives with the same names."
        )


def run_month(row, folder, download, discard):
    ym = row["month"]
    if complete(row):
        print(ym, "verified checkpoint", flush=True)
        return
    archive = folder / f"LGHAP.Global_PM25.D001.M{ym}.zip"
    print(ym, "checking", archive, flush=True)
    if not archive.exists() and not download:
        raise FileNotFoundError(f"{archive} missing. Supply --download to fetch it.")
    # A private temporary directory ensures cleanup never touches user-provided ZIPs.
    with tempfile.TemporaryDirectory(dir=folder) as staging:
        if archive.exists():
            verify(archive, row)
        else:
            url = f"https://zenodo.org/records/{row['record']}/files/{archive.name}?download=1"
            target = Path(staging) / archive.name
            subprocess.run(
                [
                    "curl",
                    "--fail",
                    "--location",
                    "--retry",
                    "3",
                    "--connect-timeout",
                    "30",
                    "--max-time",
                    "2400",
                    "--silent",
                    "--show-error",
                    "--output",
                    str(target),
                    url,
                ],
                check=True,
            )
            verify(target, row)
            if discard:
                archive = target
            else:
                target.rename(archive)
        log = Path("logs") / f"lghap_v3_{ym}.log"
        with log.open("w") as stream:
            run = subprocess.run(
                ["Rscript", str(HERE / "lghap_month.R"), ym, str(archive)],
                check=False,
                stdout=stream,
                stderr=subprocess.STDOUT,
            )
        if run.returncode:
            raise RuntimeError(f"Aggregation failed for {ym}; see {log}")
        marker = OUT / f"{ym}.json"
        tmp = marker.with_suffix(".tmp")
        tmp.write_text(
            json.dumps({"source": row, "sha256": {p.name: digest(p) for p in outputs(ym)}})
        )
        os.replace(tmp, marker)
        if not complete(row):
            raise RuntimeError(f"Checkpoint verification failed: {ym}")
        print(ym, "complete", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archives", type=Path, default=Path("data/raw/lghap_v3"))
    parser.add_argument("--start", default="202201")
    parser.add_argument("--end", default="202512")
    parser.add_argument("--download", action="store_true", help="Fetch missing archives only")
    parser.add_argument(
        "--discard-downloads",
        action="store_true",
        help="Use temporary storage for newly fetched ZIPs",
    )
    parser.add_argument("--workers", type=int, default=1)
    args = parser.parse_args()
    records = sources()
    if args.start not in records or args.end not in records or args.start > args.end:
        parser.error("Expected an inclusive YYYYMM range within 202201-202512")
    if not 1 <= args.workers <= 6 or (args.discard_downloads and not args.download):
        parser.error("Use 1-6 workers. --discard-downloads requires --download.")
    if not Path("code/r_runtime.R").exists() or not shutil.which("Rscript"):
        parser.error("Run from the repository root with Rscript on PATH")
    for path in (OUT, args.archives, Path("logs")):
        path.mkdir(parents=True, exist_ok=True)
    jobs = [row for ym, row in records.items() if args.start <= ym <= args.end]

    def process(row):
        run_month(row, args.archives, args.download, args.discard_downloads)

    # Build shared Census weights and zone rasters once before concurrent readers.
    while jobs:
        row = jobs.pop(0)
        if not complete(row):
            process(row)
            break
        print(row["month"], "verified checkpoint", flush=True)
    with ThreadPoolExecutor(args.workers) as pool:
        list(pool.map(process, jobs))


if __name__ == "__main__":
    main()
