# canary-module: fieldwise.features.documents.service
# canary-rule: env-only-in-settings
import os

BUCKET = os.environ["FIELDWISE_BUCKET"]
