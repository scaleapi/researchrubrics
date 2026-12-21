"""A failed judge call must not enter the compliance score as 0.0 (offline; no API calls)."""
import asyncio
import json
import math
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src" / "calculate_metrics"))
sys.path.insert(0, str(ROOT / "src" / "evaluate_rubrics"))

import calculate_compliance_score as ccs  # noqa: E402
import evaluate_single_report as esr  # noqa: E402

WEIGHTS = [2, 1, -1]  # satisfies criterion 1, misses criterion 2, violates the penalty
SCORES = [1.0, 0.0, 1.0]


def _rows(sample_id, penalty_call_failed):
    scores = list(SCORES)
    successes = [True, True, not penalty_call_failed]
    if penalty_call_failed:
        scores[2] = 0.0  # what evaluate_rubric stores for a failed call
    return [
        {"sample_id": sample_id, "score": s, "weight": w, "success": ok}
        for s, w, ok in zip(scores, WEIGHTS, successes)
    ]


def test_compliance_score_function():
    assert ccs.compliance_score(SCORES, WEIGHTS, [True, True, True]) == 1 / 3
    # Failed penalty call: not 2/3, the sample is unscored.
    assert ccs.compliance_score([1.0, 0.0, 0.0], WEIGHTS, [True, True, False]) is None
    assert ccs.compliance_score([], [], []) is None


def test_average_excludes_samples_with_failed_calls(tmp_path, capsys):
    results = tmp_path / "results.jsonl"
    rows = _rows("ok", False) + _rows("fail", True)
    results.write_text("\n".join(json.dumps(r) for r in rows) + "\n")
    ccs.main(str(results))
    out = capsys.readouterr().out
    assert "Average Compliance Score: 0.3333" in out
    assert "Failed judge calls: 1" in out
    assert "left out of the average (failed judge call or no graded rows): 1" in out


def test_evaluate_task_rubrics_leaves_failed_report_unscored(tmp_path, monkeypatch):
    rubrics = [{"criterion": f"c{i}", "weight": w} for i, w in enumerate(WEIGHTS)]
    rubrics_path = tmp_path / "rubrics.jsonl"
    rubrics_path.write_text(json.dumps({"sample_id": "s1", "rubrics": rubrics}) + "\n")
    report = tmp_path / "s1.md"
    report.write_text("report")

    class FakeEvaluator:
        def __init__(self, *a, **k):
            pass

        async def evaluate_all_rubrics(self, rubrics, pdf_paths, save_results):
            return pd.DataFrame(
                {"score": [1.0, 0.0, 0.0], "success": [True, True, False]}
            )

    monkeypatch.setattr(esr, "RubricEvaluator", FakeEvaluator)
    _, score = asyncio.run(esr.evaluate_task_rubrics(str(report), str(rubrics_path)))
    assert math.isnan(score)
