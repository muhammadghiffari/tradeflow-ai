# Memory of the demo, without Docker

**R13 is not shown by this.** R13 asks for `docker stats`, and Docker was not running. This is the same program started by `demo.py` on Windows 11, measured on 2026-12-25 after one shipment went from upload to accepted, with the stub provider.

| Process | Private memory |
|---|---|
| api | 107 MB |
| worker | 125 MB |
| web | 97 MB |
| simulator | 40 MB |
| PostgreSQL, all its processes | 30 MB |
| Total | 399 MB |

It is the sum of `PrivateMemorySize64` of each process and its children. Shared memory of PostgreSQL and the file cache are not in it. Reading large scans was not measured.
