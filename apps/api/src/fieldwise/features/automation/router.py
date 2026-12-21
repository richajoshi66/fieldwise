"""``/v1/policies`` and ``/v1/metrics/automation``.

An operations lead sets an accuracy target per document type. The threshold
is chosen on the confidence model's validation curve, exactly as in the
evaluation, and every unreviewed field is re-decided at once. The response
also says what that threshold achieved on held-out test data, so the promise
and the measurement are shown together.
"""

from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Path
from pydantic import BaseModel, Field
from sqlalchemy import Integer, func, select

from fieldwise.core.db import Session
from fieldwise.core.errors import AppError
from fieldwise.pipeline.policy import OperatingCurve, load_operating_curve
from fieldwise.store import tables
from fieldwise.store.views import matches
from fieldwise.store.workflow import PENDING, apply_threshold, rounded

router = APIRouter(tags=["automation"])
DocumentType = Literal["receipt", "commercial_invoice"]


class PolicyNotFoundError(AppError):
    status_code = 404
    code = "policy_not_found"


class TargetUnreachableError(AppError):
    status_code = 422
    code = "target_unreachable"


class CurvePointView(BaseModel):
    threshold: float
    coverage: float
    accuracy: float


class PolicyView(BaseModel):
    document_type: str
    confidence_model: str
    target_accuracy: float
    threshold: float
    highest_reachable_target: float
    validation_curve: list[CurvePointView]
    test_curve: list[CurvePointView]
    on_test: CurvePointView
    # Confidences of the fields nobody has reviewed yet, ascending: enough for a
    # client to show how any other threshold would split the current work.
    open_field_confidences: list[float]


async def _open_confidences(session: Session, document_type: str) -> list[float]:
    confidences = await session.scalars(
        select(tables.Field.confidence)
        .join(tables.Document, tables.Document.id == tables.Field.document_id)
        .where(tables.Document.document_type == document_type, tables.Field.status.in_(PENDING))
        .order_by(tables.Field.confidence)
    )
    return [float(c) for c in confidences]


def _view(policy: tables.Policy, curve: OperatingCurve, open_fields: list[float]) -> PolicyView:
    threshold = float(policy.threshold)
    return PolicyView(
        document_type=policy.document_type,
        confidence_model=policy.confidence_model,
        target_accuracy=float(policy.target_accuracy),
        threshold=threshold,
        highest_reachable_target=max(p.accuracy for p in curve.validation),
        validation_curve=[CurvePointView(**vars(p)) for p in curve.validation],
        test_curve=[CurvePointView(**vars(p)) for p in curve.test],
        on_test=CurvePointView(**vars(curve.on_test(threshold))),
        open_field_confidences=open_fields,
    )


@router.get("/v1/policies")
async def list_policies(session: Session) -> list[PolicyView]:
    policies = await session.scalars(select(tables.Policy).order_by(tables.Policy.document_type))
    return [
        _view(
            p,
            load_operating_curve(p.confidence_model),
            await _open_confidences(session, p.document_type),
        )
        for p in policies.all()
    ]


class TargetRequest(BaseModel):
    target_accuracy: float = Field(gt=0.5, lt=1)


@router.put("/v1/policies/{document_type}")
async def set_target(
    document_type: Annotated[DocumentType, Path()], body: TargetRequest, session: Session
) -> PolicyView:
    policy = await session.get(tables.Policy, document_type)
    if policy is None:
        raise PolicyNotFoundError("No policy for that document type.")
    curve = load_operating_curve(policy.confidence_model)
    threshold = curve.threshold_for(body.target_accuracy)
    if threshold is None:
        best = max(p.accuracy for p in curve.validation)
        raise TargetUnreachableError(
            f"No threshold reaches {body.target_accuracy:.1%} on validation; "
            f"the best is {best:.2%}.",
            {"highest_reachable_target": best},
        )
    policy.target_accuracy = Decimal(str(body.target_accuracy))
    policy.threshold = rounded(threshold)
    await apply_threshold(session, document_type, policy.threshold)
    await session.commit()
    return _view(policy, curve, await _open_confidences(session, document_type))


class FieldCounts(BaseModel):
    auto_accepted: int
    needs_review: int
    confirmed: int
    corrected: int


class AnswerKeyCheck(BaseModel):
    """For documents taken from an evaluation set, how the decisions compare with the key."""

    auto_accepted_checked: int
    auto_accepted_right: int
    auto_accepted_accuracy: float | None


class AutomationMetrics(BaseModel):
    document_type: str
    documents: int
    documents_completed: int
    straight_through: int
    straight_through_rate: float
    fields: FieldCounts
    reviews: int
    median_review_seconds: float | None
    answer_key: AnswerKeyCheck


@router.get("/v1/metrics/automation")
async def automation_metrics(session: Session) -> list[AutomationMetrics]:
    results = []
    types = await session.scalars(select(tables.Document.document_type).distinct())
    for document_type in sorted(types):
        of_type = select(tables.Document.id).where(tables.Document.document_type == document_type)
        counted = await session.execute(
            select(tables.Field.status, func.count())
            .where(tables.Field.document_id.in_(of_type))
            .group_by(tables.Field.status)
        )
        # Rows, not the Result: a Result has .keys(), so dict() would treat it as a mapping.
        statuses: dict[str, int] = dict(counted.all())
        documents = await session.scalar(select(func.count()).select_from(of_type.subquery())) or 0
        completed = await session.scalar(
            select(func.count()).where(
                tables.Document.document_type == document_type,
                tables.Document.status == "completed",
            )
        ) or 0  # fmt: skip
        not_auto = func.sum(func.cast(tables.Field.status != "auto_accepted", Integer))
        straight = await session.scalar(
            select(func.count()).select_from(
                select(tables.Field.document_id)
                .where(tables.Field.document_id.in_(of_type))
                .group_by(tables.Field.document_id)
                .having(not_auto == 0)
                .subquery()
            )
        ) or 0  # fmt: skip
        reviews = (
            await session.execute(
                select(
                    func.count(),
                    func.percentile_cont(0.5).within_group(tables.Review.seconds_spent),
                )
                .join(tables.Field, tables.Field.id == tables.Review.field_id)
                .where(tables.Field.document_id.in_(of_type))
            )
        ).one()
        checked = (
            await session.scalars(
                select(tables.Field).where(
                    tables.Field.document_id.in_(of_type),
                    tables.Field.status == "auto_accepted",
                    tables.Field.answer_key.is_not(None),
                )
            )
        ).all()
        right = sum(bool(matches(f.kind, f.value, f.answer_key)) for f in checked)
        results.append(
            AutomationMetrics(
                document_type=document_type,
                documents=documents,
                documents_completed=completed,
                straight_through=straight,
                straight_through_rate=straight / documents if documents else 0.0,
                fields=FieldCounts(
                    **{
                        s: statuses.get(s, 0)
                        for s in ("auto_accepted", "needs_review", "confirmed", "corrected")
                    }
                ),
                reviews=reviews[0],
                median_review_seconds=float(reviews[1]) if reviews[1] is not None else None,
                answer_key=AnswerKeyCheck(
                    auto_accepted_checked=len(checked),
                    auto_accepted_right=right,
                    auto_accepted_accuracy=right / len(checked) if checked else None,
                ),
            )
        )
    return results
