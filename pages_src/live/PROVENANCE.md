# Pyodide in the live demo: provenance

The live demo runs the unchanged `wrongdoor` package in the visitor's browser on Pyodide. Pyodide is **not** in this repository: `tools/build_pages.py --pyodide-cache DIR` copies it into the Pages build and refuses any file whose SHA-256 differs from the table below.

- **Project:** Pyodide, https://github.com/pyodide/pyodide (licence: MPL-2.0; it bundles CPython, PSF licence, and SQLite, public domain)
- **Version:** 314.0.8 (Python 3.14.2, SQLite 3.39.0)
- **Source:** https://github.com/pyodide/pyodide/releases/download/314.0.8/pyodide-core-314.0.8.tar.bz2
- **Archive SHA-256:** `ff3e5f9d9bc8e98ff30b99515535fc24d375994f47a978c61975d653e162ca37` (equals the digest GitHub publishes for that release asset)
- **Approved by the owner:** 20 Dec 2026, before the download.

| File | SHA-256 |
|---|---|
| pyodide.mjs | `1bb8cc14f9405aaa7cd4e00c12edd0a8539de9cc026618d6ee5a9663f367dc70` |
| pyodide.asm.mjs | `22514b8be6980e28a02c8b1d6387ce8dfe666fc4edf8d547cff5dce29ff4d972` |
| pyodide.asm.wasm | `e14d49ceca9b4a0e274ea918f3a898de2d3880b6e5573a6cfe1a2267ecc70329` |
| python_stdlib.zip | `2bd3394a145bfbbe5bbc9d9d6ab9136abbb986c6fef6c142b3a2962227aa5c28` |
| pyodide-lock.json | `5dc2fc119108bc148c7457dc86e7675b5c87e1cafd420b9c34c1eaef7b36c010` |

To rebuild the cache: download the archive above, check its SHA-256, and extract its `pyodide/` folder.
