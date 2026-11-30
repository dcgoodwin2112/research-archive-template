#!/bin/sh
# Run the regression tests (tools/test_archive.py) in a throwaway tree; last line is "TESTS: passed/total".
cd "$(dirname "$0")/.." && exec python3 -I tools/test_archive.py
