"""Compare the original and v3 LGHAP ZCTA series over all matching dates."""

import argparse
import calendar
from pathlib import Path

from package import DB, DEST, require, write


def compare(original, updated):
    summaries = []
    for year in range(2022, 2025):
        name = f"lghap_pm25_zcta_daily_{year}.parquet"
        for path, view in ((original / name, "v2"), (updated / name, "v3")):
            DB.read_parquet(str(path)).create_view(view, replace=True)
        res = DB.execute("""with pairs as (select a.zip, a.date,a.pm25_ug_m3 v2,b.pm25_ug_m3 v3
                    from v2 a join v3 b using(zip,date))
                select count(*) n, count(distinct zip) zctas, count(distinct (zip,date)) unique_pairs,
                    count(v3-v2) valid_pairs, avg(v2) mean_v2,avg(v3) mean_v3,avg(v3-v2) signed_change,
                    avg(abs(v3-v2)) mean_absolute_change,avg((abs(v3-v2)>1e-8)::int)*100 pct_changed,
                    avg((abs(v3-v2)>=1-1e-8)::int)*100 pct_changed_by_at_least_one,corr(v2,v3) correlation
                from pairs""")
        row = dict(year=year, **dict(zip([d[0] for d in res.description], res.fetchall()[0])))
        require(
            row["n"]
            == row["unique_pairs"]
            == row["valid_pairs"]
            == 33300 * (365 + calendar.isleap(year))
            and row["zctas"] == 33300,
            f"Incomplete comparison for {year}",
        )
        print(row)
        summaries.append(row)
    return summaries


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "original", type=Path, help="Folder containing the original 2022-2024 ZCTA Parquets"
    )
    parser.add_argument("--updated", type=Path, default=DEST / "lghap_v3/zcta")
    args = parser.parse_args()
    if args.original.resolve() == args.updated.resolve():
        parser.error("Use distinct directories for v2 and v3")
    output = Path("output/v2_v3_zcta_comparison.csv")
    output.parent.mkdir(exist_ok=True)
    write(output, compare(args.original, args.updated))
