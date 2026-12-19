from typing import Any

import pytest

from evals.cord import Truth, TruthItem
from evals.scoring import (
    DocumentScore,
    Outcome,
    field_outcome,
    item_f1,
    median,
    percentile,
    score_document,
    summarise_fields,
)
from fieldwise.pipeline.receipt import AMOUNT_FIELDS, LineItem, ReceiptExtraction


def extraction(
    items: list[tuple[str, str | None]] | None = None, **amounts: Any
) -> ReceiptExtraction:
    return ReceiptExtraction(
        items=[LineItem(name=name, quantity=None, price=price) for name, price in items or []],
        **{name: amounts.get(name) for name in AMOUNT_FIELDS},
    )


def truth(items: list[str | None] | None = None, **amounts: tuple[str, ...]) -> Truth:
    return Truth(
        amounts={name: amounts.get(name, ()) for name in AMOUNT_FIELDS},
        items=tuple(TruthItem(f"item {i}", None, price) for i, price in enumerate(items or [])),
    )


@pytest.mark.parametrize(
    ("printed", "predicted", "expected"),
    [
        (("60.000",), "60000", "correct"),
        (("60.000",), "Rp 60,000", "correct"),
        (("60.000",), "6.000", "wrong"),
        (("60.000",), None, "missed"),
        (("60.000",), "-", "missed"),
        ((), "5.000", "invented"),
        ((), None, "correctly_absent"),
        (("1.000", "2.000"), "2.000", "correct"),
        (("1.000", "2.000"), "3.000", "wrong"),
        (("-",), None, "correctly_absent"),
    ],
)
def test_field_outcomes(printed: tuple[str, ...], predicted: str | None, expected: Outcome) -> None:
    assert field_outcome(printed, predicted) == expected


def test_a_document_is_right_only_when_no_amount_is_wrong_missed_or_invented() -> None:
    gt = truth(total_price=("33.000",), tax_price=("3.000",))

    assert score_document(gt, extraction(total_price="33000", tax_price="3,000")).all_amounts_right
    assert not score_document(gt, extraction(total_price="33000")).all_amounts_right
    assert not score_document(
        gt, extraction(total_price="33000", tax_price="3000", cash_price="50000")
    ).all_amounts_right


def test_items_match_on_price_as_a_multiset() -> None:
    gt = truth(items=["15.000", "15.000", "4.000", None])
    predicted = extraction(items=[("A", "15000"), ("B", "4,000"), ("C", "9.000"), ("D", None)])

    score = score_document(gt, predicted)

    assert (score.item_matches, score.items_predicted, score.items_true) == (2, 3, 3)


def test_field_summaries_count_each_outcome() -> None:
    gt = truth(total_price=("10",))
    scores = [
        score_document(gt, extraction(total_price="10")),
        score_document(gt, extraction(total_price="11")),
        score_document(gt, extraction()),
        score_document(truth(), extraction(total_price="10")),
    ]

    total = summarise_fields(scores)["total_price"]

    assert dict(total.counts) == {
        "correct": 1,
        "wrong": 1,
        "missed": 1,
        "invented": 1,
        "correctly_absent": 0,
    }
    assert total.printed == 3
    assert total.accuracy == 0.25
    assert total.accuracy_when_printed == pytest.approx(1 / 3)
    assert summarise_fields(scores)["tax_price"].accuracy_when_printed is None


def test_item_f1_is_micro_averaged() -> None:
    scores = [
        DocumentScore({}, item_matches=3, items_predicted=4, items_true=3),
        DocumentScore({}, item_matches=1, items_predicted=1, items_true=3),
    ]

    precision, recall, f1 = item_f1(scores)

    assert (precision, recall) == (0.8, 4 / 6)
    assert f1 == pytest.approx(2 * 0.8 * (4 / 6) / (0.8 + 4 / 6))
    assert item_f1([DocumentScore({}, 0, 0, 0)]) == (0.0, 0.0, 0.0)


def test_percentiles_use_nearest_rank() -> None:
    values = [float(v) for v in range(1, 101)]

    assert percentile(values, 95) == 95.0
    assert percentile(values, 100) == 100.0
    assert percentile([7.0], 50) == 7.0
    assert percentile([], 95) == 0.0
    assert median([3.0, 1.0, 2.0]) == 2.0
    assert median([]) == 0.0
