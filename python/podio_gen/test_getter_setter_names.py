#!/usr/bin/env python3
"""Unit tests for the names of the getters and setters in the generated c++ code"""

import tempfile
import unittest
from pathlib import Path

from podio_gen.cpp_generator import CPPClassGenerator

DATAMODEL = """
schema_version: 1
options:
  getSyntax: {get_syntax}
  exposePODMembers: True
  includeSubfolder: True
components:
  Vec2:
    Members:
      - float x
  Shape:
    Members:
      - Vec2 center
      - double size
datatypes:
  Hit:
    Description: "A hit"
    Author: "podio"
    Members:
      - Shape shape // the shape
"""


class GetterSetterNamesTest(unittest.TestCase):
    """Check that the options for the getters and setters work together"""

    def _check_exposed_members(self, get_syntax, signatures):
        """Check that the signatures are declared and defined for Hit and MutableHit"""
        with tempfile.TemporaryDirectory() as tmpdir:
            outdir = Path(tmpdir)
            (outdir / "edm").mkdir()
            (outdir / "src").mkdir()
            yamlfile = outdir / "model.yaml"
            yamlfile.write_text(DATAMODEL.format(get_syntax=get_syntax), encoding="utf-8")

            CPPClassGenerator(
                str(yamlfile),
                tmpdir,
                "edm",
                ["ROOT"],
                verbose=False,
                dryrun=False,
                upstream_edm=None,
                old_descriptions=[],
                evolution_file=None,
            ).process()

            for cls, return_type, function in signatures:
                header = (outdir / "edm" / f"{cls}.h").read_text(encoding="utf-8")
                source = (outdir / "src" / f"{cls}.cc").read_text(encoding="utf-8")
                self.assertIn(f"  {return_type} {function};", header)
                self.assertIn(f"{return_type} {cls}::{function} {{", source)

    def test_exposed_members_with_get_syntax(self):
        """Members of components get the get and set prefixes as well"""
        self._check_exposed_members(
            True,
            [
                ("Hit", "const Vec2&", "getCenter() const"),
                ("Hit", "double", "getSize() const"),
                ("MutableHit", "const Vec2&", "getCenter() const"),
                ("MutableHit", "double", "getSize() const"),
                ("MutableHit", "void", "setCenter(Vec2 value)"),
                ("MutableHit", "void", "setSize(double value)"),
            ],
        )

    def test_exposed_members_without_get_syntax(self):
        """Members of components are accessible via their name"""
        self._check_exposed_members(
            False,
            [
                ("Hit", "const Vec2&", "center() const"),
                ("Hit", "double", "size() const"),
                ("MutableHit", "const Vec2&", "center() const"),
                ("MutableHit", "double", "size() const"),
                ("MutableHit", "void", "center(Vec2 value)"),
                ("MutableHit", "void", "size(double value)"),
            ],
        )


if __name__ == "__main__":
    unittest.main()
