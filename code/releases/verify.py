"""Compare regenerated files against local copies of published release assets."""

import argparse
from pathlib import Path

from package import DB, DEST, SPECS, read, require


def verify(geo, reference, rebuilt):
    key, _ = SPECS[geo]
    paths = [p for p in sorted(rebuilt.iterdir()) if p.suffix in (".parquet", ".gz")]
    require(len(paths) == {"county": 5, "no2": 9}.get(geo, 4), "Wrong number of data files")
    for path in paths:
        old = reference / path.name
        require(
            old.is_file() and old.resolve() != path.resolve(),
            f"Need separate reference file: {old}",
        )
        time = (
            ["year", "month"] if geo == "no2" else ["year"] if "annual" in path.name else ["date"]
        )
        keys = [key, *time]
        for view, p in (("ref", old), ("new", path)):
            if p.suffix == ".parquet":
                DB.read_parquet(str(p)).create_view(view, replace=True)
            else:
                escaped = Path(p.as_posix().replace("'", "''"))
                DB.execute(
                    f"create or replace temp view {view} as select * from {read(escaped, geo)}"
                )
        cols = DB.table("ref").columns
        require(
            cols == DB.table("new").columns and DB.table("ref").types == DB.table("new").types,
            path.name + " schema changed",
        )
        # Allow only rounding at the precision of the historical CSV intermediates.
        diffs = []
        for col, ty in zip(cols, DB.table("ref").types):
            if col in keys:
                continue
            test = f"a.{col} is distinct from b.{col}"
            if str(ty) == "DOUBLE":
                test = f"({test} and coalesce(abs(a.{col}-b.{col}) > 1e-9,true))"
            diffs.append(test)
        row = DB.execute(f"""select count(*),count(*) filter(where a.{key} is null or b.{key} is null or {" or ".join(diffs)})
          from ref a full join new b using({",".join(keys)})""").fetchall()[0]
        print(path.name, row[0], "rows;", row[1], "discrepancies", flush=True)
        unique = DB.execute(f"select count(distinct ({','.join(keys)})) from new").fetchall()[0][0]
        require(
            row[0] == unique > 0 and row[1] == 0, path.name + " does not reproduce the reference"
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("product", choices=SPECS)
    parser.add_argument(
        "reference", type=Path, help="Directory with all reference data files for this product"
    )
    args = parser.parse_args()
    folder = DEST / (
        "no2_zcta_monthly_v2_and_v4" if args.product == "no2" else f"lghap_v3/{args.product}"
    )
    verify(args.product, args.reference, folder)
