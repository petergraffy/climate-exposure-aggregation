"""Check local tract assets, stage new GitHub drafts, or publish verified drafts."""

import argparse
import csv
import json
import re
import subprocess
import time

from aggregate import PRODUCTS
from inventory import expected
from package import DEST, GROUPS, HERE, TAGS, TITLES, digest, plans, require

REPO = "petergraffy/climate-exposure-aggregation"
API = f"repos/{REPO}/releases"


def gh(*args):
    return subprocess.check_output(["gh", *args], encoding="utf8")


def notes(group):
    root = HERE / "notes"
    body = "\n\n".join(
        (root / f"{name}.md").read_text(encoding="utf8").strip()
        for name in (group, "common")
    )
    return f"# {TITLES[group]}\n\n{body}\n"


def records(path):
    with path.open(encoding="utf8") as f:
        return list(csv.DictReader(f))


def inventory(group):
    root = DEST / group
    spec = {name: (names, periods) for name, names, periods in plans(group)}
    meta = {"README.md", "manifest.csv", "long_fills.csv", "coverage.csv"}
    if group == "gridmet":
        meta.add("temperature_inversions.csv")
    require(root.is_dir() and not root.is_symlink(), f"Missing {root}")
    readme = root / "README.md"
    require(not readme.is_symlink(), "Invalid README")
    body = notes(group)
    if not readme.exists() or readme.read_text(encoding="utf8") != body:
        readme.write_text(body, encoding="utf8", newline="\n")
    require(
        {p.name for p in root.iterdir()} == set(spec) | meta,
        "Unexpected files in " + str(root),
    )
    for p in root.iterdir():
        require(
            p.is_file() and not p.is_symlink() and 0 < p.stat().st_size < 2**31, str(p)
        )
        if p.name in meta:
            require(
                not re.search(
                    r"(?i)\b[a-z]:[/\\]|/(home|users)/", p.read_text(encoding="utf8")
                ),
                f"Local path in {p}",
            )
    hashes = {p.name: digest(p) for p in root.iterdir()}
    qc = records(root / "coverage.csv")
    index = {(row["product"], row["period"]): row for row in qc}
    required = {
        (n, p)
        for n in GROUPS[group]
        for y in range(PRODUCTS[n][0], PRODUCTS[n][1] + 1)
        for p, _ in expected(n, y)
    }
    require(
        len(index) == len(qc)
        and set(index) == required
        and all(r["status"] == "verified" for r in qc),
        "Coverage table incomplete",
    )
    manifest = records(root / "manifest.csv")
    require(
        len(manifest) == len(spec) and {r["file"] for r in manifest} == set(spec),
        "Manifest incomplete",
    )
    for row in manifest:
        file = row["file"]
        names, periods = spec[file]
        for n in names:
            source = [index[n, p] for p in periods]
            require(
                int(row["rows"]) == sum(int(r["rows"]) for r in source)
                and int(row["filled"]) == sum(int(r["filled"]) for r in source)
                and row["first"] == source[0]["first"]
                and row["last"] == source[-1]["last"]
                and int(row["bytes"]) == (root / file).stat().st_size
                and row["sha256"] == hashes[file],
                f"Manifest mismatch: {file}",
            )
    return root, hashes


def find(tag, attempts=1):
    # A newly created draft can briefly be absent from the release list.
    for i in range(attempts):
        if i:
            time.sleep(2)
        releases = json.loads(gh("api", API + "?per_page=100"))
        for release in releases:
            if release["tag_name"] == tag:
                return release
    return None


def assets(release):
    return {
        a["name"]: a["digest"] for a in release["assets"] if a["state"] == "uploaded"
    }


def verify(group, release, files, partial=False):
    require(
        release
        and release["name"] == TITLES[group]
        and release["tag_name"] == TAGS[group],
        "Missing release or wrong title",
    )
    require(
        release["body"].replace("\r\n", "\n").strip() == notes(group).strip(),
        "Notes differ",
    )
    uploaded = assets(release)
    require(
        len(uploaded) == len(release["assets"])
        and all(files.get(n) == d for n, d in uploaded.items())
        and (partial or files == uploaded),
        "Asset names, digests or states differ",
    )


def stage(group, folder, files, commit):
    tag = TAGS[group]
    rel = find(tag)
    if not rel:
        gh(
            "release",
            "create",
            tag,
            "--repo",
            REPO,
            "--draft",
            "--target",
            commit,
            "--title",
            TITLES[group],
            "--notes-file",
            str(folder / "README.md"),
        )
        rel = find(tag, attempts=5)
    verify(group, rel, files, partial=True)
    require(
        rel["draft"] and rel["target_commitish"] == commit,
        "Only a matching draft at the same commit can be resumed",
    )
    missing = sorted(set(files) - set(assets(rel)))
    for i in range(0, len(missing), 3):
        batch = missing[i : i + 3]
        print(group, "uploading", *batch, flush=True)
        subprocess.run(
            [
                "gh",
                "release",
                "upload",
                tag,
                "--repo",
                REPO,
                *[str(folder / n) for n in batch],
            ],
            check=True,
        )
    for _ in range(10):
        rel = json.loads(gh("api", f"{API}/{rel['id']}"))
        if assets(rel) == files:
            break
        time.sleep(3)
    verify(group, rel, files)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=["check", "stage", "publish", "verify"])
    p.add_argument("groups", nargs="+", choices=[*GROUPS, "all"])
    args = p.parse_args()
    groups = list(GROUPS) if args.groups == ["all"] else args.groups
    require(
        "all" not in groups and len(set(groups)) == len(groups),
        "Select all or distinct groups",
    )
    if args.action in ("stage", "publish"):
        commit = subprocess.check_output(
            ["git", "rev-parse", "HEAD"], text=True
        ).strip()
        remote = gh("api", f"repos/{REPO}/commits/main", "--jq", ".sha").strip()
        require(
            commit == remote
            and not subprocess.check_output(["git", "status", "--porcelain"]),
            "Commit and push the workflow before publishing",
        )
    ready = []
    for group in groups:
        folder, hashes = inventory(group)
        files = {name: "sha256:" + h for name, h in hashes.items()}
        print(group, len(files), "assets checked", flush=True)
        if args.action == "check":
            continue
        if args.action == "stage":
            stage(group, folder, files, commit)
            print(group, "verified draft", flush=True)
            continue
        rel = find(TAGS[group])
        verify(group, rel, files)
        if args.action == "verify":
            require(not rel["draft"], "Release is still a draft")
            print(rel["html_url"], flush=True)
        else:
            require(
                rel["draft"] and rel["target_commitish"] == commit,
                "Not a matching draft",
            )
            ready.append((group, files))
    # Preflight the entire selected set before making any release public.
    for group, files in ready:
        tag = TAGS[group]
        gh("release", "edit", tag, "--repo", REPO, "--draft=false", "--latest=false")
        rel = json.loads(gh("api", f"{API}/tags/{tag}"))
        verify(group, rel, files)
        require(
            not rel["draft"]
            and gh("api", f"repos/{REPO}/commits/{tag}", "--jq", ".sha").strip()
            == commit,
            "Check the published tag",
        )
        print(rel["html_url"], flush=True)


if __name__ == "__main__":
    main()
