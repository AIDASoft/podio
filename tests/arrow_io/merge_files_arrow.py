#!/usr/bin/env python3
"""Check that podio-merge-files can merge Arrow/Parquet directories"""

import os
import shutil
import subprocess
import sys

from podio.reading import get_reader

MERGE_TOOL = os.path.join(os.environ["PODIO_BASE"], "tools", "podio-merge-files")


def copy_input(directory, copy):
    """Create a copy of an input directory, so that it can be merged with itself"""
    shutil.rmtree(copy, ignore_errors=True)
    shutil.copytree(directory, copy)


def merge(files, output, metadata):
    """Merge the files with podio-merge-files and return a reader for the output"""
    shutil.rmtree(output, ignore_errors=True)
    subprocess.run(
        [sys.executable, MERGE_TOOL, "-o", output, "--metadata", metadata, *files], check=True
    )
    return get_reader(output)


# The input has no metadata category, so the merging creates one. The trailing
# slash mimics shell completion for directories
copy_input("example_frame.podio_parquet", "example_frame_copy.podio_parquet")
input_files = ["example_frame.podio_parquet", "example_frame_copy.podio_parquet/"]
reader = merge(input_files, "merged_frame.podio_parquet", "first")
assert len(reader.get("events")) == 20, "Expected 20 events in the merged output"
assert len(reader.get("other_events")) == 20, "Expected 20 other_events in the merged output"
metadata_frames = reader.get("metadata")
assert len(metadata_frames) == 1, f"Expected one metadata frame, got {len(metadata_frames)}"
merged_files = list(metadata_frames[0].get_parameter("MergedInputFiles"))
assert merged_files == input_files, f"Unexpected MergedInputFiles: {merged_files}"

# Merge the merged output (which now has metadata) with a copy of itself
copy_input("merged_frame.podio_parquet", "merged_frame_copy.podio_parquet")
input_files = ["merged_frame.podio_parquet", "merged_frame_copy.podio_parquet"]
reader = merge(input_files, "merged_frame_all.podio_parquet", "all")
assert len(reader.get("events")) == 40, "Expected 40 events in the merged output"
assert len(reader.get("metadata")) == 2, "Expected one metadata frame per input"

reader = merge(input_files, "merged_frame_none.podio_parquet", "none")
assert len(reader.get("events")) == 40, "Expected 40 events in the merged output"
assert "metadata" not in reader.categories, "Expected no metadata category"

# Directories without the suffix are detected as well, as in get_reader
copy_input("example_frame.podio_parquet", "example_frame_no_suffix")
copy_input("example_frame.podio_parquet", "example_frame_no_suffix_copy")
input_files = ["example_frame_no_suffix", "example_frame_no_suffix_copy"]
reader = merge(input_files, "merged_no_suffix.podio_parquet", "first")
assert len(reader.get("events")) == 20, "Expected 20 events in the merged output"
