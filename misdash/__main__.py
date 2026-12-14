"""
The command-line entry point.

    python -m misdash --input <folder with the CSV files> --output <folder>

The `run` (Mac/Linux) and `run.cmd` (Windows) scripts call this file.
It reads the two folder names, checks the input, then hands over to
pipeline.run_pipeline(), which does the actual work.
"""

import argparse
import os
import sys

from misdash import settings
from misdash.pipeline import run_pipeline


def parse_arguments(argv):
    """Read --input and --output from the command line."""
    parser = argparse.ArgumentParser(
        prog="run",
        description="Reconcile SAP, Tally and bank data and write the monthly MIS files.",
    )
    parser.add_argument("--input", required=True, help="Folder that holds the input CSV files")
    parser.add_argument("--output", required=True, help="Folder to write the output files into")
    return parser.parse_args(argv)


def check_input_folder(input_folder):
    """Stop with a clear message if the folder or a required file is missing."""
    if not os.path.isdir(input_folder):
        sys.exit("Input folder not found: " + input_folder)
    missing = [name for name in settings.REQUIRED_FILES
               if not os.path.isfile(os.path.join(input_folder, name))]
    if missing:
        sys.exit("Missing input file(s) in " + input_folder + ": " + ", ".join(missing))


def main(argv=None):
    # We only use features that exist in Python 3.9 and later, so the
    # reviewers' clean machine (for example a Mac's built-in Python) works.
    if sys.version_info < (3, 9):
        sys.exit("Python 3.9 or newer is needed. This is Python " + sys.version.split()[0])

    args = parse_arguments(argv)
    check_input_folder(args.input)
    print("Input folder : " + os.path.abspath(args.input))
    run_pipeline(args.input, args.output)


if __name__ == "__main__":
    main()
