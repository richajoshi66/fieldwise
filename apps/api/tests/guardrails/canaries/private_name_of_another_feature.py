# canary-module: fieldwise.features.review.service
# canary-rule: feature-isolation
# canary-public-api: documents=router,get_document
from fieldwise.features.documents import repository

rows = repository.all()
