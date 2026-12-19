# canary-module: fieldwise.jobs.worker
# canary-rule: env-only-in-settings
from os import getenv

CONCURRENCY = int(getenv("FIELDWISE_WORKERS", "2"))
