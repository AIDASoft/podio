#!/usr/bin/env python3
"""Module for general reading functionality."""

import os

try:
    from ROOT import TFile
    from podio import root_io

    _has_root = True  # pylint: disable=invalid-name
except ImportError:
    _has_root = False  # pylint: disable=invalid-name

try:
    from podio import sio_io

    def _is_frame_sio_file(filename):
        """Peek into the sio file to determine whether this is a legacy file or not."""
        with open(filename, "rb") as sio_file:
            first_line = str(sio_file.readline())
            # The SIO Frame writer writes a podio_header_info at the beginning of the
            # file
            return first_line.find("podio_header_info") > 0

except ImportError:

    def _is_frame_sio_file(filename):
        """Stub raising a ValueError"""
        raise ValueError(
            "podio has not been built with SIO support, "
            "which is necessary to read this file, "
            "or there is a version mismatch"
        )


def _is_arrow_directory(filename):
    """Check whether the passed path is an Arrow/Parquet directory written by podio.

    Mirrors the logic of the c++ podio::makeReader: either the path ends on
    .podio_parquet or it is a directory with a metadata.json file in it.
    """
    if filename.rstrip(os.sep).endswith(".podio_parquet"):
        return True
    return os.path.isdir(filename) and os.path.isfile(os.path.join(filename, "metadata.json"))


class RootFileFormat:
    """Enum to specify the ROOT file format"""

    TTREE = 0  # Non-legacy TTree based file
    RNTUPLE = 1  # RNTuple based file
    LEGACY = 2  # Legacy TTree based file


def _determine_root_format(filename):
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


def get_reader(filenames):
    """Get an appropriate reader for the passed files.

    The reader is inferred from the first file if multiple are given.
    All files are assumed to be of the same I/O format.

    Arrow/Parquet inputs are directories (usually ending on .podio_parquet).
    Only one such directory can be read at a time.

    Args:
        filenames (str or list[str]): The input file(s) or Arrow/Parquet
            directory

    Returns:
        BaseReaderMixin: an initialized reader that is able to process the input
            file(s). One of root_io.Reader, root_io.RNTupleReader,
            root_io.LegacyReader, sio_io.Reader, sio_io.LegacyReader or
            arrow_io.Reader

    Raises:
        ValueError: If the files cannot be recognized, if podio has not been
            built with the necessary backend I/O support, or if more than one
            Arrow/Parquet directory is passed
        IndexError: If filenames is an empty list
    """

    if isinstance(filenames, str):
        filename = filenames
    else:
        filename = filenames[0]

    if filename.endswith(".sio"):
        if _is_frame_sio_file(filename):
            return sio_io.Reader(filenames)
        return sio_io.LegacyReader(filenames)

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

    if _is_arrow_directory(filename):
        if not isinstance(filenames, str) and len(filenames) > 1:
            raise ValueError(
                "The Arrow reader does currently not support reading multiple directories"
            )
        # Only import (and load the Arrow libraries) when an Arrow input is
        # actually requested
        try:
            from podio import arrow_io  # pylint: disable=import-outside-toplevel
        except ImportError as err:
            raise ValueError(
                "podio has not been built with Arrow and Parquet support, "
                "which is necessary to read this directory"
            ) from err
        return arrow_io.Reader(filename)

    raise ValueError("file must end on .root, .sio or .podio_parquet")
