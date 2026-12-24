"""Offline tests for tract grouping, row alignment, and publication safeguards."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import duckdb
import package
import publish


class Releases(unittest.TestCase):
    def test_partition_coverage(self):
        keys = []
        for group in package.GROUPS:
            for _, names, periods in package.plans(group):
                keys.extend((n, p) for n in names for p in periods)
        expected = {
            (name, p)
            for name, (start, end, *_) in package.PRODUCTS.items()
            for year in range(start, end + 1)
            for p, _ in publish.expected(name, year)
        }
        self.assertEqual(set(keys), expected)
        self.assertEqual(len(keys), 3390)

    def test_links_and_notes(self):
        readme = (package.HERE.parents[1] / "README.md").read_text(encoding="utf8")
        for group, tag in package.TAGS.items():
            self.assertIn(f"releases/tag/{tag})", readme)
            self.assertIn("doi.org/", publish.notes(group))
            self.assertIn("TIGER/Line", publish.notes(group))

    def test_weather_join(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(package, "SRC", Path(tmp)),
        ):
            for name in ("tmmx", "tmmn"):
                (Path(tmp) / name).mkdir()

            def write(name, tract, cells):
                file = Path(tmp) / name / f"{name}_202001.parquet"
                package.DB.execute(
                    f"""COPY (SELECT '{tract}' AS tract_geoid, 2020 AS tract_vintage,
                    DATE '2020-01-01' AS date, 279.0 AS {name}, {cells} AS valid_cells,
                    NULL::INT AS fill_distance_m) TO ? (FORMAT parquet)""",
                    [str(file)],
                )

            write("tmmx", "01001020100", 1)
            write("tmmn", "01001020100", 1)
            sql, params = package.query(["tmmx", "tmmn"], ["202001"])
            self.assertEqual(
                package.DB.execute(sql, params).fetchone()[0], "01001020100"
            )
            for tract, cells in [("01001020200", 1), ("01001020100", 2)]:
                write("tmmn", tract, cells)
                with self.assertRaises(duckdb.Error):
                    package.DB.execute(sql, params).fetchall()

    def test_delayed_draft_listing(self):
        with (
            patch.object(publish, "gh", side_effect=["[]", '[{"tag_name":"new"}]']),
            patch.object(publish.time, "sleep") as pause,
        ):
            self.assertEqual(publish.find("new", attempts=5), {"tag_name": "new"})
            pause.assert_called_once_with(2)

    def test_verify_and_protect_existing_release(self):
        group = "gridmet"
        release = {
            "name": package.TITLES[group],
            "tag_name": package.TAGS[group],
            "body": publish.notes(group),
            "draft": False,
            "assets": [{"name": "a", "state": "uploaded", "digest": "sha256:123"}],
        }
        files = {"a": "sha256:123"}
        publish.verify(group, release, files)
        for wrong in ({"a": "sha256:456"}, {**files, "b": "sha256:456"}):
            with self.assertRaises(ValueError):
                publish.verify(group, release, wrong)
        with (
            patch.object(publish, "find", return_value=release),
            self.assertRaises(ValueError),
        ):
            publish.stage(group, Path("."), files, "commit")


if __name__ == "__main__":
    unittest.main()
