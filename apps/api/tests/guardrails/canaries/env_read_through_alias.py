# canary-module: fieldwise.pipeline.extract
# canary-rule: env-only-in-settings
import os as system

MODEL = system.getenv("FIELDWISE_MODEL", "fast")
