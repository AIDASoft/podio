#!/usr/bin/env python3
"""Unit tests for the c++ code generator"""

import os
import tempfile
import unittest

from podio_gen.cpp_generator import CPPClassGenerator

DATAMODEL = """
schema_version: 1
options:
  includeSubfolder: {subfolder}
components:
  Vec3:
    Members:
      - float x
datatypes:
  Particle:
    Description: "A particle"
    Author: "podio"
    Members:
      - Vec3 momentum // momentum
      - std::array<Vec3, 2> points // points
    OneToOneRelations:
      - Particle parent // parent
    OneToManyRelations:
      - Cluster clusters // clusters
    ExtraCode:
      includes: |
        #include "helper.h"
        #include <cmath>
  Cluster:
    Description: "A cluster"
    Author: "podio"
    VectorMembers:
      - Vec3 positions // positions
"""


class CPPClassGeneratorTest(unittest.TestCase):
    """Unit tests for the CPPClassGenerator"""

    def _generate(self, subfolder):
        """Generate the test datamodel and return the lines of all files by name"""
        with tempfile.TemporaryDirectory() as tmpdir:
            yamlfile = os.path.join(tmpdir, "model.yaml")
            with open(yamlfile, "w", encoding="utf-8") as outfile:
                outfile.write(DATAMODEL.format(subfolder=subfolder))
            for folder in ("edm", "src"):
                os.mkdir(os.path.join(tmpdir, folder))

            CPPClassGenerator(
                yamlfile,
                tmpdir,
                "edm",
                ["ROOT"],
                verbose=False,
                dryrun=False,
                upstream_edm=None,
                old_descriptions=[],
                evolution_file=None,
            ).process()

            files = {}
            for folder in ("edm", "src"):
                for name in os.listdir(os.path.join(tmpdir, folder)):
                    with open(os.path.join(tmpdir, folder, name), encoding="utf-8") as infile:
                        files[name] = infile.read().splitlines()
            return files

    def test_includes_without_subfolder(self):
        """Without a subfolder the headers of the datamodel are still included"""
        files = self._generate(subfolder=False)
        for name, includes in {
            "ParticleData.h": ["Vec3.h"],
            "ParticleObj.cc": ["Particle.h"],
            "Particle.h": ["Vec3.h", "Cluster.h", "helper.h"],
            "ParticleCollection.cc": ["ClusterCollection.h"],
            "ClusterObj.h": ["Vec3.h"],
        }.items():
            for include in includes:
                self.assertIn(f'#include "{include}"', files[name], name)

    def test_subfolder_only_changes_prefix(self):
        """The includeSubfolder option must only change the prefix of the includes"""
        without, with_subfolder = self._generate(False), self._generate(True)
        self.assertEqual(without.keys(), with_subfolder.keys())
        for name, lines in with_subfolder.items():
            includes = [line for line in without[name] if line.startswith("#include")]
            expected = [
                line.replace('"edm/', '"') for line in lines if line.startswith("#include")
            ]
            self.assertEqual(sorted(includes), sorted(expected), name)


if __name__ == "__main__":
    unittest.main()
