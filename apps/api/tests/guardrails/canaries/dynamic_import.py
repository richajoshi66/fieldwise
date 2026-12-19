# canary-module: fieldwise.features.review.service
# canary-rule: no-dynamic-imports
import importlib

repository = importlib.import_module("fieldwise.features.documents.repository")
