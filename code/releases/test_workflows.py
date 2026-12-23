"""Small offline checks; the full data comparison is in verify.py."""

import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import lghap
import package
import publish


class Inputs(unittest.TestCase):
    def test_local_paths_not_citations(self):
        self.assertNotRegex("https://doi.org/10.5281/zenodo.25182359", publish.LOCAL_PATH)
        for path in (r"C:\Users\example", "D:/data", "/home/example", "/Users/example"):
            self.assertRegex(path, publish.LOCAL_PATH)

    def test_inventory(self):
        rows = lghap.sources()
        self.assertEqual(
            list(rows), [f"{y}{m:02}" for y in range(2022, 2026) for m in range(1, 13)]
        )
        for row in rows.values():
            self.assertRegex(row["md5"], "^[a-f0-9]{32}$")
            self.assertGreater(int(row["bytes"]), 0)

    def test_wrong_version_and_damaged_checkpoint(self):
        row = {"month": "202501", "bytes": "2", "md5": hashlib.md5(b"v3").hexdigest()}
        with tempfile.TemporaryDirectory() as tmp, patch.object(lghap, "OUT", Path(tmp)):
            archive = Path(tmp) / "input.zip"
            archive.write_bytes(b"v2")
            with self.assertRaises(ValueError):
                lghap.verify(archive, row)
            archive.write_bytes(b"v3")
            lghap.verify(archive, row)
            paths = lghap.outputs(row["month"])
            for p in paths:
                p.write_bytes(b"test")
            marker = {"source": row, "sha256": {p.name: lghap.digest(p) for p in paths}}
            (Path(tmp) / "202501.json").write_text(json.dumps(marker))
            self.assertTrue(lghap.complete(row))
            paths[1].write_bytes(b"changed")
            self.assertFalse(lghap.complete(row))

    def test_partial_no2_year(self):
        with patch.dict(package.SPECS, {"no2": ("zip", 1)}):
            package.q("""create or replace temp table packaged as
                select '01001' zip,'no2' pollutant,2018 as year,i as month,'monthly' temporal_resolution,
                  2.0 no2_ppbv,'zonal_mean' value_source,null fill_cell,null fill_distance_m from range(5,13) t(i)""")
            self.assertEqual(package.validate("no2", 2018, 5), ({"01001"}, 2, 0))
            package.q("update packaged set month=6 where month=5")
            with self.assertRaises(ValueError):
                package.validate("no2", 2018, 5)

    def test_leap_day_and_missing_fill(self):
        with patch.dict(package.SPECS, {"zcta": ("zip", 1)}):
            package.q("""create or replace temp table packaged as
                select '01001' zip,'pm25_lghap_daily' pollutant,2024 as year,month(d) as month,
                  d::date as date,'daily' temporal_resolution,12.0 pm25_ug_m3,'zonal_mean' value_source,
                  null fill_cell,null fill_distance_m
                from generate_series(date '2024-01-01', date '2024-12-31',interval 1 day) t(d)""")
            self.assertEqual(package.validate("zcta", 2024, 1), ({"01001"}, 12, 0))
            package.q(
                "update packaged set value_source='nearest_raster_cell' where date='2024-02-29'"
            )
            with self.assertRaises(ValueError):
                package.validate("zcta", 2024, 1)
            package.q("delete from packaged where date='2024-02-29'")
            with self.assertRaises(ValueError):
                package.validate("zcta", 2024, 1)


if __name__ == "__main__":
    unittest.main()
