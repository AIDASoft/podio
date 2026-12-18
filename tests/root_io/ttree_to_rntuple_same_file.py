#!/usr/bin/env python3
"""Check that same-file conversion is rejected without modifying the input."""

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


def check_same_file(tool, source, *options):
    """Verify that the converter rejects identical input and output files."""
    with tempfile.TemporaryDirectory() as tmpdir:
        path = Path(tmpdir) / source.name
        shutil.copyfile(source, path)
        original = path.read_bytes()

        result = subprocess.run(
            [sys.executable, tool, *options, str(path), str(path)],
            capture_output=True,
            text=True,
            check=False,
        )

        assert path.read_bytes() == original, f"Input file was modified: {source.name}"
        assert result.returncode == 2, result.stderr
        assert "Input and output files must be different" in result.stderr, result.stderr


if __name__ == "__main__":
    converter = sys.argv[1]
    input_dir = Path(sys.argv[2])

    check_same_file(converter, input_dir / "example_frame.root")
    check_same_file(converter, input_dir / "example_rntuple.root", "--reverse")
