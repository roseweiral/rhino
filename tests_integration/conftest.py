"""No package pre-loading here deliberately -- these tests exercise
multiple services that each define their own top-level `app` package, and
load/unload them one at a time via the helper in test_marker_pipeline.py.
Pre-inserting any one service's directory here (the way tests/conftest.py
does for file-intake) would bias which service's `app` package "wins" by
default and make the isolation harder to reason about.
"""
