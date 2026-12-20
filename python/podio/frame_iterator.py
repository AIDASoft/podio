#!/usr/bin/env python3
"""Module defining the Frame iterator used by the Reader interface"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

# pylint: disable-next=import-error # gbl is a dynamic module from cppyy
from cppyy.gbl import std
from podio.frame import Frame


class FrameCategoryIterator:
    """Iterator for iterating over all Frames of a given category available from a
    reader as well as accessing specific entries
    """

    def __init__(
        self, reader: Any, category: str, coll_names: Sequence[str] | None = None
    ) -> None:
        """Construct the iterator from the reader and the category.

        Args:
            reader: Any (C++) podio reader offering access to Frames
            category (str): The category name of the Frames to be iterated over
            coll_names (list[str]): The list of collections to read (optional,
                all available collections will by default)
        """
        self._reader: Any = reader
        self._category: str = category
        self._coll_names: Sequence[str] = coll_names or []

    def __iter__(self) -> FrameCategoryIterator:
        """The trivial implementation for the iterator protocol."""
        return self

    def __next__(self) -> Frame:
        """Get the next available Frame or stop."""
        try:
            frame_data = self._reader.readNextEntry(self._category, self._coll_names)
            if frame_data:
                return Frame(std.move(frame_data))
        except std.invalid_argument as e:
            raise ValueError(e.what()) from e

        raise StopIteration

    def __len__(self) -> int:
        """Get the number of available Frames for the passed category."""
        return self._reader.getEntries(self._category)

    def __getitem__(self, entry: int) -> Frame:
        """Get a specific entry.

        Args:
            entry (int): The entry to access
        """
        # Handle python negative indexing to start from the end
        if entry < 0:
            entry = self._reader.getEntries(self._category) + entry

        if entry < 0:
            # If we are below 0 now, we do not have enough entries to serve the request
            raise IndexError

        try:
            frame_data = self._reader.readEntry(self._category, entry, self._coll_names)
        except std.bad_function_call:
            print(
                "Error: Unable to read an entry of the input file. This can "
                "happen when the ROOT model dictionaries are not in "
                "LD_LIBRARY_PATH. Make sure that LD_LIBRARY_PATH points to the "
                "library folder of the installation of podio and also to the"
                "library folder with your data model\n"
            )
            raise
        except std.invalid_argument as e:
            raise ValueError(e.what()) from e

        if frame_data:
            return Frame(std.move(frame_data))

        raise IndexError
