#!/usr/bin/env python3
"""Module for general reading functionality."""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    # BaseReaderMixin indirectly imports ROOT via Frame, so defer to type checking.
    # pylint: disable-next=ungrouped-imports
    from podio.base_reader import BaseReaderMixin

try:
    from ROOT import TFile
    from podio import root_io

    _has_root = True  # pylint: disable=invalid-name
except ImportError:
    _has_root = False  # pylint: disable=invalid-name

try:
    from podio import sio_io

    def _is_frame_sio_file(filename: str) -> bool:
        """Peek into the sio file to determine whether this is a legacy file or not."""
        with open(filename, "rb") as sio_file:
            first_line = str(sio_file.readline())
            # The SIO Frame writer writes a podio_header_info at the beginning of the
            # file
            return first_line.find("podio_header_info") > 0

except ImportError:

    def _is_frame_sio_file(filename: str) -> bool:
        """Stub raising a ValueError"""
        raise ValueError(
            "podio has not been built with SIO support, "
            "which is necessary to read this file, "
            "or there is a version mismatch"
        )


class RootFileFormat:
    """Enum to specify the ROOT file format"""

    TTREE = 0  # Non-legacy TTree based file
    RNTUPLE = 1  # RNTuple based file
    LEGACY = 2  # Legacy TTree based file


def _determine_root_format(filename: str) -> int:
    """Peek into the root file to determine which flavor we have at hand."""
    file = TFile.Open(filename)

    # Only look at the key instead of reading the object, since TDirectoryFile.Get
    # leaks objects that are not owned by the directory, like an RNTuple. Using
    # Get will be fine again once https://github.com/root-project/root/pull/23798
    # is available
    metadata = file.GetKey("podio_metadata")
    if not metadata:
        return RootFileFormat.LEGACY

    md_class = metadata.GetClassName()
    if "TTree" in md_class:
        return RootFileFormat.TTREE

    return RootFileFormat.RNTUPLE


def get_reader(filenames: str | Sequence[str]) -> BaseReaderMixin:
    """Get an appropriate reader for the passed files.

    The reader is inferred from the first file if multiple are given.
    All files are assumed to be of the same I/O format.

    Args:
        filenames (str or list[str]): The input file(s)

    Returns:
        BaseReaderMixin: an initialized reader that is able to process the input
            file(s). One of root_io.Reader, root_io.RNTupleReader,
            root_io.LegacyReader, sio_io.Reader or sio_io.LegacyReader

    Raises:
        ValueError: If the files cannot be recognized, or if podio has not been
            built with the necessary backend I/O support
        IndexError: If filenames is an empty list
    """

    if isinstance(filenames, str):
        filename = filenames
    else:
        filename = filenames[0]

    if filename.endswith(".sio"):
        if _is_frame_sio_file(filename):
            return sio_io.Reader(filename)
        return sio_io.LegacyReader(filename)

    if filename.endswith(".root"):
        if not _has_root:
            raise ValueError(
                "podio has not been built with ROOT support, or ROOT is not available"
            )
        root_flavor = _determine_root_format(filename)
        if root_flavor == RootFileFormat.TTREE:
            return root_io.Reader(filenames)
        if root_flavor == RootFileFormat.RNTUPLE:
            return root_io.RNTupleReader(filenames)
        if root_flavor == RootFileFormat.LEGACY:
            return root_io.LegacyReader(filenames)

    raise ValueError("file must end on .root or .sio")
