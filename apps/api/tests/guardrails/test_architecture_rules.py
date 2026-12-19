"""The architecture rules hold, and each rule can still catch a violation.

A canary is a file of deliberately bad code in ``canaries/``. Its header says
which module it pretends to be and which rule must reject it::

    # canary-module: fieldwise.features.review.service
    # canary-rule: feature-isolation
    # canary-public-api: documents=router        (optional)

If a rule is weakened or deleted, its canary stops failing and this suite goes red.
"""

from pathlib import Path

import pytest
from check_architecture import Violation, check_source, check_tree, declared_all, main

API_ROOT = Path(__file__).resolve().parents[2]
SRC_ROOT = API_ROOT / "src"
CANARIES = sorted((Path(__file__).parent / "canaries").glob("*.py"))
ALL_RULES = {
    "env-only-in-settings",
    "feature-isolation",
    "http-only-in-adapters",
    "layering",
    "no-relative-imports",
    "no-dynamic-imports",
}


def _header(source: str) -> dict[str, str]:
    fields: dict[str, str] = {}
    for line in source.splitlines():
        if not line.startswith("# canary-"):
            break
        key, _, value = line.removeprefix("# canary-").partition(":")
        fields[key.strip()] = value.strip()
    return fields


def _public_api(spec: str | None) -> dict[str, frozenset[str]] | None:
    if spec is None:
        return None
    feature, _, names = spec.partition("=")
    return {feature: frozenset(names.split(","))}


def _rules(violations: list[Violation]) -> set[str]:
    return {violation.rule for violation in violations}


def test_the_codebase_has_no_violations() -> None:
    assert check_tree(SRC_ROOT) == []


def test_the_command_line_check_passes_on_the_codebase(capsys: pytest.CaptureFixture[str]) -> None:
    assert main([str(SRC_ROOT)]) == 0
    assert "no violations" in capsys.readouterr().out


@pytest.mark.parametrize("canary", CANARIES, ids=lambda path: path.stem)
def test_each_canary_is_rejected_by_its_rule(canary: Path) -> None:
    source = canary.read_text(encoding="utf-8")
    header = _header(source)

    violations = check_source(
        header["module"], source, public_api=_public_api(header.get("public-api"))
    )

    assert header["rule"] in _rules(violations), f"{canary.name} was not rejected"


def test_every_rule_has_a_canary() -> None:
    covered = {_header(path.read_text(encoding="utf-8"))["rule"] for path in CANARIES}

    assert covered == ALL_RULES


def test_the_command_line_check_fails_on_a_bad_tree(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    feature = tmp_path / "fieldwise" / "features" / "documents"
    feature.mkdir(parents=True)
    (feature / "__init__.py").write_text("", encoding="utf-8")
    (feature / "service.py").write_text("import os\nKEY = os.environ['KEY']\n", encoding="utf-8")

    assert main([str(tmp_path)]) == 1

    output = capsys.readouterr()
    assert "[feature-public-api]" in output.out
    assert "fieldwise.features.documents.service:2: [env-only-in-settings]" in output.out
    assert "2 violation(s)" in output.err


@pytest.mark.parametrize(
    ("module", "source"),
    [
        pytest.param(
            "fieldwise.core.settings",
            "import os\nfrom pydantic_settings import BaseSettings\nHOME = os.environ['HOME']\n",
            id="settings-may-read-the-environment",
        ),
        pytest.param(
            "fieldwise.features.review.service",
            "from fieldwise.features.review.repository import ReviewRepository\n",
            id="a-feature-may-import-its-own-internals",
        ),
        pytest.param(
            "fieldwise.features.review.service",
            "from fieldwise.features.documents import router\n",
            id="a-public-name-of-another-feature",
        ),
        pytest.param(
            "fieldwise.ai.adapters.gemini",
            "import httpx\n",
            id="adapters-may-use-an-http-client",
        ),
        pytest.param(
            "fieldwise.features.review.service",
            "import os\nSEPARATOR = os.sep\n",
            id="os-is-fine-when-it-is-not-the-environment",
        ),
        pytest.param(
            "fieldwise.main",
            "from fieldwise.core.errors import AppError\nfrom fieldwise import features\n",
            id="the-application-root-may-import-core-and-features",
        ),
    ],
)
def test_allowed_code_is_not_flagged(module: str, source: str) -> None:
    public_api = {"documents": frozenset({"router"})}

    assert check_source(module, source, public_api=public_api) == []


def test_declared_all_reads_a_literal_list_or_tuple() -> None:
    assert declared_all('__all__ = ["router", "Health"]\n') == frozenset({"router", "Health"})
    assert declared_all('__all__: tuple[str, ...] = ("router",)\n') == frozenset({"router"})
    assert declared_all("router = None\n") is None
