"""The review API end to end: HTTP in, PostgreSQL underneath."""

import asyncio
from typing import Any

import pytest
from fastapi.testclient import TestClient

from fieldwise.core.settings import Settings
from fieldwise.pipeline.policy import load_operating_curve
from fieldwise.store.files import LocalFileStore
from tests.db.factories import CONFIDENCE_MODEL, processed, seed

CURVE = load_operating_curve(CONFIDENCE_MODEL)


def _seed_three(url: str) -> list[str]:
    return seed(
        url,
        processed("Receipt 1", {"total_price": 0.95, "tax_price": 0.42}),
        processed("Receipt 2", {"total_price": 0.97, "tax_price": 0.96}),
        processed("Receipt 3", {"total_price": 0.30, "tax_price": 0.99}),
    )


def _field(body: dict[str, Any], name: str) -> dict[str, Any]:
    field: dict[str, Any] = next(f for f in body["fields"] if f["name"] == name)
    return field


def _review(
    client: TestClient, document_id: str, name: str, version: str | None, **body: Any
) -> Any:
    headers = {"If-Match": version} if version is not None else {}
    return client.patch(f"/v1/documents/{document_id}/fields/{name}", json=body, headers=headers)


class TestDocuments:
    def test_the_queue_puts_the_least_confident_documents_first(
        self, db_client: TestClient, empty_db: str
    ) -> None:
        _seed_three(empty_db)
        body = db_client.get("/v1/documents").json()
        assert body["total"] == 3
        assert [d["reference"] for d in body["items"]] == ["Receipt 3", "Receipt 1", "Receipt 2"]
        first = body["items"][0]
        assert (first["needs_review"], first["auto_accepted"], first["lowest_confidence"]) == (
            1,
            1,
            0.3,
        )

    def test_the_queue_filters_by_status_and_pages(
        self, db_client: TestClient, empty_db: str
    ) -> None:
        _seed_three(empty_db)
        completed = db_client.get("/v1/documents", params={"status": "completed"}).json()
        assert [d["reference"] for d in completed["items"]] == ["Receipt 2"]
        page = db_client.get("/v1/documents", params={"limit": 1, "offset": 1}).json()
        assert page["total"] == 3
        assert [d["reference"] for d in page["items"]] == ["Receipt 1"]
        receipts = db_client.get("/v1/documents", params={"document_type": "receipt"}).json()
        assert receipts["total"] == 3

    def test_a_document_shows_its_fields_page_checks_and_policy(
        self, db_client: TestClient, empty_db: str
    ) -> None:
        [document_id] = seed(
            empty_db,
            processed(
                "Receipt 1",
                {"total_price": 0.95, "tax_price": 0.42},
                values={"tax_price": "1.50"},
                answer_keys={"total_price": ["10.00"], "tax_price": ["1.05"]},
            ),
        )
        body = db_client.get(f"/v1/documents/{document_id}").json()
        assert body["threshold"] == 0.9
        assert body["target_accuracy"] == 0.98
        assert body["page"] == {
            "number": 1,
            "width": 600,
            "height": 900,
            "image_url": f"/v1/documents/{document_id}/pages/1/image",
        }
        assert [f["name"] for f in body["fields"]] == ["total_price", "tax_price"]
        total = _field(body, "total_price")
        assert total["label"] == "Total"
        assert total["provenance"]["box"] == [0.1, 0.0, 0.5, 0.05]
        assert total["matches_answer_key"] is True
        assert _field(body, "tax_price")["matches_answer_key"] is False
        assert body["checks"][0]["status"] == "pass"
        assert body["items"] == [{"name": "Coffee", "quantity": "1", "price": "10.00"}]

    def test_an_unknown_document_is_404(self, db_client: TestClient) -> None:
        response = db_client.get("/v1/documents/00000000-0000-0000-0000-000000000000")
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "document_not_found"

    def test_the_page_image_is_served_with_a_long_cache(
        self, db_client: TestClient, empty_db: str, db_settings: Settings
    ) -> None:
        [document_id] = seed(empty_db, processed("Receipt 1", {"total_price": 0.95}))
        url = f"/v1/documents/{document_id}/pages/1/image"
        assert db_client.get(url).status_code == 404  # stored row, file not written yet

        asyncio.run(
            LocalFileStore(db_settings.storage_dir).put("pages/receipt-1.jpg", b"jpeg bytes")
        )
        response = db_client.get(url)
        assert response.status_code == 200
        assert response.content == b"jpeg bytes"
        assert response.headers["content-type"] == "image/jpeg"
        assert "immutable" in response.headers["cache-control"]
        assert db_client.get(f"/v1/documents/{document_id}/pages/2/image").status_code == 404


class TestReview:
    def test_confirming_the_last_open_field_completes_the_document(
        self, db_client: TestClient, empty_db: str
    ) -> None:
        [document_id] = seed(empty_db, processed("Receipt 1", {"total_price": 0.4}))
        response = _review(db_client, document_id, "total_price", '"1"', action="confirm")
        assert response.status_code == 200
        assert response.headers["etag"] == '"2"'
        body = response.json()
        assert body["field"]["status"] == "confirmed"
        assert body["field"]["version"] == 2
        assert body["document_status"] == "completed"

    def test_a_correction_changes_the_value_and_keeps_what_was_extracted(
        self, db_client: TestClient, empty_db: str
    ) -> None:
        [document_id] = seed(empty_db, processed("Receipt 1", {"total_price": 0.4}))
        response = _review(
            db_client, document_id, "total_price", "1", action="correct", value="12.00"
        )
        field = response.json()["field"]
        assert (field["status"], field["value"], field["extracted_value"]) == (
            "corrected",
            "12.00",
            "10.00",
        )

    def test_a_correction_to_the_same_value_counts_as_a_confirmation(
        self, db_client: TestClient, empty_db: str
    ) -> None:
        [document_id] = seed(empty_db, processed("Receipt 1", {"total_price": 0.4}))
        response = _review(
            db_client, document_id, "total_price", 'W/"1"', action="correct", value="10.00"
        )
        assert response.json()["field"]["status"] == "confirmed"

    def test_a_correction_may_say_the_field_is_not_printed(
        self, db_client: TestClient, empty_db: str
    ) -> None:
        [document_id] = seed(empty_db, processed("Receipt 1", {"total_price": 0.4}))
        response = _review(db_client, document_id, "total_price", "1", action="correct", value=None)
        assert response.json()["field"]["value"] is None

    def test_a_correction_without_a_value_is_rejected(
        self, db_client: TestClient, empty_db: str
    ) -> None:
        [document_id] = seed(empty_db, processed("Receipt 1", {"total_price": 0.4}))
        response = _review(db_client, document_id, "total_price", "1", action="correct")
        assert response.status_code == 422

    def test_a_second_reviewer_with_a_stale_version_gets_412_and_the_current_field(
        self, db_client: TestClient, empty_db: str
    ) -> None:
        [document_id] = seed(empty_db, processed("Receipt 1", {"total_price": 0.4}))
        first = _review(db_client, document_id, "total_price", "1", action="correct", value="9.00")
        assert first.status_code == 200
        second = _review(db_client, document_id, "total_price", "1", action="confirm")
        assert second.status_code == 412
        error = second.json()["error"]
        assert error["code"] == "version_conflict"
        assert error["current"]["version"] == 2
        assert error["current"]["value"] == "9.00"
        assert "correlation_id" in error

    @pytest.mark.parametrize("version", [None, "latest"])
    def test_a_review_without_a_usable_version_is_428(
        self, db_client: TestClient, empty_db: str, version: str | None
    ) -> None:
        [document_id] = seed(empty_db, processed("Receipt 1", {"total_price": 0.4}))
        response = _review(db_client, document_id, "total_price", version, action="confirm")
        assert response.status_code == 428
        assert response.json()["error"]["code"] == "version_required"

    def test_an_unknown_field_is_404(self, db_client: TestClient, empty_db: str) -> None:
        [document_id] = seed(empty_db, processed("Receipt 1", {"total_price": 0.4}))
        response = _review(db_client, document_id, "nonsense", "1", action="confirm")
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "field_not_found"

    def test_the_review_queue_lists_open_fields_least_confident_first(
        self, db_client: TestClient, empty_db: str
    ) -> None:
        _seed_three(empty_db)
        queue = db_client.get("/v1/review-queue").json()
        assert [(q["reference"], q["field"], q["confidence"]) for q in queue] == [
            ("Receipt 3", "total_price", 0.3),
            ("Receipt 1", "tax_price", 0.42),
        ]
        assert queue[0]["label"] == "Total"
        assert db_client.get("/v1/review-queue", params={"limit": 1}).json()[0]["field"] == (
            "total_price"
        )
        invoices = db_client.get("/v1/review-queue", params={"document_type": "commercial_invoice"})
        assert invoices.json() == []


class TestPolicies:
    def test_a_policy_shows_its_curves_and_what_its_threshold_did_on_test(
        self, db_client: TestClient, empty_db: str
    ) -> None:
        _seed_three(empty_db)
        [policy] = db_client.get("/v1/policies").json()
        assert policy["document_type"] == "receipt"
        assert policy["threshold"] == 0.9
        assert len(policy["validation_curve"]) == len(CURVE.validation)
        assert len(policy["test_curve"]) == len(CURVE.test)
        assert policy["highest_reachable_target"] == max(p.accuracy for p in CURVE.validation)
        assert policy["on_test"]["coverage"] == CURVE.on_test(0.9).coverage
        assert policy["open_field_confidences"] == [0.3, 0.42, 0.95, 0.96, 0.97, 0.99]

    def test_reviewed_fields_leave_the_open_confidences(
        self, db_client: TestClient, empty_db: str
    ) -> None:
        [first, *_] = _seed_three(empty_db)
        _review(db_client, first, "tax_price", "1", action="confirm")
        [policy] = db_client.get("/v1/policies").json()
        assert 0.42 not in policy["open_field_confidences"]
        assert len(policy["open_field_confidences"]) == 5

    def test_a_new_target_sets_the_threshold_and_re_decides_open_fields(
        self, db_client: TestClient, empty_db: str
    ) -> None:
        [first, *_] = _seed_three(empty_db)
        _review(db_client, first, "tax_price", "1", action="confirm")
        target = 0.95
        expected = CURVE.threshold_for(target)
        assert expected is not None

        policy = db_client.put("/v1/policies/receipt", json={"target_accuracy": target}).json()
        assert policy["target_accuracy"] == target
        assert policy["threshold"] == round(expected, 4)

        detail = db_client.get(f"/v1/documents/{first}").json()
        assert _field(detail, "tax_price")["status"] == "confirmed"  # reviewed: never re-decided
        open_fields = {
            q["confidence"] for q in db_client.get("/v1/review-queue").json()
        }  # fmt: skip
        assert all(c < policy["threshold"] for c in open_fields)

    def test_an_unreachable_target_is_refused_with_the_best_one(
        self, db_client: TestClient, empty_db: str
    ) -> None:
        _seed_three(empty_db)
        response = db_client.put("/v1/policies/receipt", json={"target_accuracy": 0.9999})
        assert response.status_code == 422
        error = response.json()["error"]
        assert error["code"] == "target_unreachable"
        assert error["highest_reachable_target"] == max(p.accuracy for p in CURVE.validation)

    def test_a_type_without_a_policy_is_404(self, db_client: TestClient) -> None:
        response = db_client.put("/v1/policies/commercial_invoice", json={"target_accuracy": 0.95})
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "policy_not_found"

    @pytest.mark.parametrize("target", [0.5, 1.0, 1.2])
    def test_a_target_must_be_a_meaningful_accuracy(
        self, db_client: TestClient, target: float
    ) -> None:
        response = db_client.put("/v1/policies/receipt", json={"target_accuracy": target})
        assert response.status_code == 422


class TestMetrics:
    def test_automation_metrics_count_decisions_reviews_and_the_answer_key(
        self, db_client: TestClient, empty_db: str
    ) -> None:
        ids = seed(
            empty_db,
            processed(
                "Receipt 1",
                {"total_price": 0.95, "tax_price": 0.42},
                answer_keys={"total_price": ["10.00"], "tax_price": ["10.00"]},
            ),
            processed(
                "Receipt 2",
                {"total_price": 0.97, "tax_price": 0.96},
                answer_keys={"total_price": ["10.00"], "tax_price": ["99.00"]},
            ),
        )
        _review(db_client, ids[0], "tax_price", "1", action="confirm", seconds_spent=4)
        [metrics] = db_client.get("/v1/metrics/automation").json()
        assert metrics["document_type"] == "receipt"
        assert (metrics["documents"], metrics["documents_completed"]) == (2, 2)
        assert (metrics["straight_through"], metrics["straight_through_rate"]) == (1, 0.5)
        assert metrics["fields"] == {
            "auto_accepted": 3,
            "needs_review": 0,
            "confirmed": 1,
            "corrected": 0,
        }
        assert (metrics["reviews"], metrics["median_review_seconds"]) == (1, 4.0)
        assert metrics["answer_key"] == {
            "auto_accepted_checked": 3,
            "auto_accepted_right": 2,
            "auto_accepted_accuracy": 2 / 3,
        }

    def test_metrics_are_empty_without_documents(self, db_client: TestClient) -> None:
        assert db_client.get("/v1/metrics/automation").json() == []
