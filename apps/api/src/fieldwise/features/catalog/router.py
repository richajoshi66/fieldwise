"""``/v1/document-types`` and ``/v1/leaderboard``: what the service can read, and how
the candidate models compare on the evaluation test splits."""

import json
from importlib import resources
from typing import Any, Literal

from fastapi import APIRouter
from pydantic import BaseModel

from fieldwise.pipeline.document_types import DOCUMENT_TYPES, scoring_for

router = APIRouter(tags=["catalog"])


class FieldSpec(BaseModel):
    name: str
    label: str
    kind: str


class DocumentTypeView(BaseModel):
    name: Literal["receipt", "commercial_invoice"]
    label: str
    prompt_version: str
    confidence_model: str
    # False until a confidence model has been fitted for the type; uploads of an
    # unavailable type are refused.
    available: bool
    fields: list[FieldSpec]


@router.get("/v1/document-types")
async def document_types() -> list[DocumentTypeView]:
    return [
        DocumentTypeView(
            name=t.name,
            label=t.label,
            prompt_version=t.prompt_version,
            confidence_model=t.confidence_model,
            available=scoring_for(t.name) is not None,
            fields=[
                FieldSpec(name=name, label=t.labels.get(name, name), kind=kind)
                for name, kind in t.fields.items()
            ],
        )
        for t in DOCUMENT_TYPES.values()
    ]


@router.get("/v1/leaderboard")
async def leaderboard() -> dict[str, Any]:
    """Built by ``evals.leaderboard`` from recorded runs; see its docstring."""
    text = resources.files("fieldwise.features.catalog").joinpath("leaderboard.json")
    data: dict[str, Any] = json.loads(text.read_text(encoding="utf-8"))
    return data
