# Memory of all containers, measured in CI

GitHub Actions run [51718276992](https://github.com/muhammadghiffari/tradeflow-ai/actions/runs/51718276992), job `compose`, 2026-12-25, commit `197e024`, Ubuntu. Taken with `docker stats --no-stream` after one set of documents went from upload to `accepted` (12 s), with the stub provider.

| Container | Memory |
|---|---|
| web | 44.23 MiB |
| worker | 168.1 MiB |
| api | 164.3 MiB |
| db | 32.98 MiB |
| simulator | 32.97 MiB |
| Total | 443 MiB |

The job fails when the total reaches 2 GB, so every later run checks R13 again. Reading large scans was not measured.
