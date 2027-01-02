#!/usr/bin/env python3
"""Unit tests for the heuristics that detect renames between two datamodels"""

import os
import tempfile
import unittest

import yaml

from podio_gen.podio_config_reader import PodioConfigReader
from podio_schema_evolution import DataModelComparator, SchemaEvolutionJudge


class TestRenameHeuristics(unittest.TestCase):
    """Unit tests for the detection of renamed datatypes and components"""

    def setUp(self):
        tmp_dir = tempfile.TemporaryDirectory()  # pylint: disable=consider-using-with
        self.addCleanup(tmp_dir.cleanup)
        self.tmp_dir = tmp_dir.name

    def _write(self, name, content):
        """Write the content into a yaml file and return its path"""
        path = os.path.join(self.tmp_dir, name)
        with open(path, "w", encoding="utf-8") as yaml_file:
            yaml.safe_dump(content, yaml_file)
        return path

    def _read_model(self, version, datatypes, components):
        """Read a datamodel where all definitions of a kind have the same members"""
        model = {"schema_version": version, "options": {}}
        if datatypes:
            model["datatypes"] = {
                name: {"Description": "d", "Author": "a", "Members": ["int n // a number"]}
                for name in datatypes
            }
        if components:
            model["components"] = {
                name: {"Members": ["float x", "float y"]} for name in components
            }
        return PodioConfigReader.read(self._write(f"v{version}.yaml", model), package_name="test")

    def _judge(self, old, new, kind="datatypes", renames=None):
        """Compare two datamodels that only differ in the names of their definitions"""
        models = [
            self._read_model(
                version,
                names if kind == "datatypes" else [],
                names if kind == "components" else [],
            )
            for version, names in ((1, old), (2, new))
        ]
        evolution_file = None
        if renames:
            migrations = {}
            for name_old, name_new in renames:
                migrations.setdefault(name_old, []).append(
                    {
                        "from_version": 1,
                        "to_version": 2,
                        "rename_datatype": {"from": name_old, "to": name_new},
                    }
                )
            evolution_file = self._write("evolution.yaml", {"migrations": migrations})

        changes = DataModelComparator(models[1]).compare(models[0])
        results = SchemaEvolutionJudge(models[1], evolution_file).judge(models[0], changes)
        self.assertEqual(results.errors, [])
        return sorted(str(change) for change in results.schema_changes), results.warnings

    @staticmethod
    def _renamed(old, new):
        """The description of a renamed datatype"""
        return f"'{new}': datatype '{old}' renamed to '{new}'."

    def test_single_datatype_rename(self):
        """One dropped and one added datatype are a rename"""
        changes, warnings = self._judge(["Old"], ["New"])
        self.assertEqual(changes, [self._renamed("Old", "New")])
        self.assertEqual(warnings, [])

    def test_one_dropped_two_added_datatypes(self):
        """It is not clear which one of the new datatypes is the renamed one"""
        changes, warnings = self._judge(["Old"], ["NewA", "NewB"])
        self.assertEqual(
            changes,
            ["'NewA' has been added", "'NewB' has been added", "'Old' has been dropped"],
        )
        self.assertEqual(len(warnings), 1)
        self.assertIn("'Old' into 'NewA', 'NewB'", warnings[0])

    def test_two_dropped_one_added_datatype(self):
        """It is not clear which one of the old datatypes has been renamed"""
        changes, warnings = self._judge(["OldA", "OldB"], ["New"])
        self.assertEqual(
            changes,
            ["'New' has been added", "'OldA' has been dropped", "'OldB' has been dropped"],
        )
        self.assertEqual(len(warnings), 2)

    def test_evolution_file_resolves_ambiguity(self):
        """A rename from the evolution file is used, the other datatypes stay as they are"""
        changes, warnings = self._judge(["Old"], ["NewA", "NewB"], renames=[("Old", "NewB")])
        self.assertEqual(changes, ["'NewA' has been added", self._renamed("Old", "NewB")])
        self.assertEqual(warnings, [])

        changes, warnings = self._judge(["OldA", "OldB"], ["New"], renames=[("OldB", "New")])
        self.assertEqual(changes, [self._renamed("OldB", "New"), "'OldA' has been dropped"])
        self.assertEqual(warnings, [])

    def test_several_renames_in_evolution_file(self):
        """Several renames of datatypes with the same members can be combined"""
        renames = [("OldA", "NewB"), ("OldB", "NewA")]
        changes, warnings = self._judge(["OldA", "OldB"], ["NewA", "NewB"], renames=renames)
        self.assertEqual(changes, [self._renamed("OldB", "NewA"), self._renamed("OldA", "NewB")])
        self.assertEqual(warnings, [])

        renames = [("OldA", "New"), ("OldB", "New")]
        changes, warnings = self._judge(["OldA", "OldB"], ["New"], renames=renames)
        self.assertEqual(changes, [self._renamed("OldA", "New"), self._renamed("OldB", "New")])
        self.assertEqual(warnings, [])

    def test_contradicting_evolution_file(self):
        """One datatype cannot be renamed to two new ones"""
        renames = [("Old", "NewA"), ("Old", "NewB")]
        changes, warnings = self._judge(["Old"], ["NewA", "NewB"], renames=renames)
        self.assertEqual(len(changes), 3)
        self.assertEqual(len(warnings), 1)

    def test_component_rename(self):
        """Renamed components are not handled automatically, but there is a warning"""
        changes, warnings = self._judge(["OldPoint"], ["NewPoint"], kind="components")
        self.assertEqual(changes, ["'NewPoint' has been added", "'OldPoint' has been dropped"])
        self.assertEqual(warnings, ["Potential rename of 'OldPoint' into 'NewPoint'."])

        _, warnings = self._judge(["OldPoint"], ["PointA", "PointB"], kind="components")
        self.assertEqual(
            sorted(warnings),
            [
                "Potential rename of 'OldPoint' into 'PointA'.",
                "Potential rename of 'OldPoint' into 'PointB'.",
            ],
        )


if __name__ == "__main__":
    unittest.main()
