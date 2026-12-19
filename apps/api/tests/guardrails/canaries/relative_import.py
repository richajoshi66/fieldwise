# canary-module: fieldwise.features.review.service
# canary-rule: no-relative-imports
from ..documents import repository

rows = repository.all()
