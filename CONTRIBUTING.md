# Contributing

Reproduce issues with synthetic records. For a new schema, add a minimal in-memory or temporary SQLite example to `tests/test_source.py`. Keep SQL projections explicit, exclude free text by default and check both HTML and JSON.

Run `python -m unittest discover -s tests`, then generate the demo in a fresh directory or use a new output file. For interface changes check keyboard navigation, narrow screens, both languages and the A01 to A04 cross-reference. Describe the observed and expected behavior and include only fictional data.
