# canary-module: fieldwise.features.documents.config
# canary-rule: env-only-in-settings
from pydantic_settings import BaseSettings


class DocumentSettings(BaseSettings):
    max_pages: int = 50
