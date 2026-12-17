#!/usr/bin/env python3
"""Python module for reading root files containing podio Frames"""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path

from ROOT import gSystem

gSystem.Load("libpodioRootIO")  # noqa: E402
from ROOT import podio  # noqa: E402 # pylint: disable=wrong-import-position

from podio.base_reader import BaseReaderMixin  # pylint: disable=wrong-import-position # noqa: E402
from podio.base_writer import BaseWriterMixin  # pylint: disable=wrong-import-position # noqa: E402
from podio.utils import convert_to_str_paths  # pylint: disable=wrong-import-position # noqa: E402


class Reader(BaseReaderMixin):
    """Reader class for reading podio root files."""

    def __init__(self, filenames: str | Path | Iterable[str | Path]) -> None:
        """Create a reader that reads from the passed file(s).

        Args:
            filenames (str or list[str] or Path or list[Path]): file(s) to open and read data from
        """
        str_filenames = convert_to_str_paths(filenames)
        self._reader = podio.ROOTReader()
        self._reader.openFiles(str_filenames)

        super().__init__()


class RNTupleReader(BaseReaderMixin):
    """Reader class for reading podio RNTuple root files."""

    def __init__(self, filenames: str | Path | Iterable[str | Path]) -> None:
        """Create an RNTuple reader that reads from the passed file(s).

        Args:
            filenames (str or list[str] or Path or list[Path]): file(s) to open and read data from
        """
        str_filenames = convert_to_str_paths(filenames)
        self._reader = podio.RNTupleReader()
        self._reader.openFiles(str_filenames)

        super().__init__()


class LegacyReader(BaseReaderMixin):
    """Reader class for reading legacy podio root files.

    This reader can be used to read files that have not yet been written using
    Frame based I/O into Frames for a more seamless transition.
    """

    def __init__(self, filenames: str | Path | Iterable[str | Path]) -> None:
        """Create a reader that reads from the passed file(s).

        Args:
            filenames (str or list[str] or Path or list[Path]): file(s) to open and read data from
        """
        str_filenames = convert_to_str_paths(filenames)
        self._reader = podio.ROOTLegacyReader()
        self._reader.openFiles(str_filenames)
        self._is_legacy = True

        super().__init__()


class Writer(BaseWriterMixin):
    """Writer class for writing podio root files"""

    def __init__(self, filename: str | Path) -> None:
        """Create a writer for writing files

        Args:
            filename (str or Path): The name of the output file
        """
        str_filename = convert_to_str_paths(filename)[0]
        self._writer = podio.ROOTWriter(str_filename)
        super().__init__()


class RNTupleWriter(BaseWriterMixin):
    """Writer class for writing podio root files"""

    def __init__(self, filename: str | Path) -> None:
        """Create a writer for writing files

        Args:
            filename (str or Path): The name of the output file
        """
        str_filename = convert_to_str_paths(filename)[0]
        self._writer = podio.RNTupleWriter(str_filename)
        super().__init__()
