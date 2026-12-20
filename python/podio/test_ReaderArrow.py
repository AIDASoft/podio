#!/usr/bin/env python3
"""Python unit tests for the Arrow/Parquet backend (using Frames)"""

import os
import shutil
import tempfile
import unittest

# pylint: disable-next=import-error
from test_Reader import ReaderTestCaseMixin
from podio.reading import get_reader
from podio.test_utils import SKIP_ARROW_TESTS

ARROW_INPUT = "arrow_io/example_frame.podio_parquet"


@unittest.skipIf(SKIP_ARROW_TESTS, "no Arrow/Parquet support")
class ArrowReaderTestCase(ReaderTestCaseMixin, unittest.TestCase):
    """Test cases for Arrow/Parquet input directories"""

    def setUp(self):
        """Setup the corresponding reader"""
        from podio.arrow_io import Reader  # pylint: disable=import-outside-toplevel

        self.reader = Reader(ARROW_INPUT)


@unittest.skipIf(SKIP_ARROW_TESTS, "no Arrow/Parquet support")
class ArrowGetReaderTestCase(ReaderTestCaseMixin, unittest.TestCase):
    """Test cases for Arrow/Parquet input directories opened via get_reader"""

    def setUp(self):
        """Setup the reader via the generic get_reader"""
        self.reader = get_reader(ARROW_INPUT)

    def test_reader_type(self):
        """Make sure that get_reader picks the Arrow reader"""
        from podio.arrow_io import Reader  # pylint: disable=import-outside-toplevel

        self.assertIsInstance(self.reader, Reader)
        # A list with a single directory works as well
        self.assertIsInstance(get_reader([ARROW_INPUT]), Reader)

    def test_trailing_slash(self):
        """Make sure that a trailing slash (e.g. from shell completion) works"""
        reader = get_reader(ARROW_INPUT + "/")
        self.assertEqual(len(reader.get("events")), 10)

    def test_directory_without_suffix(self):
        """Make sure that a podio Arrow directory is detected without the suffix"""
        with tempfile.TemporaryDirectory() as tmpdir:
            dirname = os.path.join(tmpdir, "example_frame")
            shutil.copytree(ARROW_INPUT, dirname)
            reader = get_reader(dirname)
            self.assertEqual(len(reader.get("events")), 10)

    def test_multiple_directories(self):
        """Make sure that reading multiple directories is rejected"""
        with self.assertRaises(ValueError):
            get_reader([ARROW_INPUT, ARROW_INPUT])
