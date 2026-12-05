import ast
import csv
import json
from pathlib import Path
import sys

import pytest

PROJECT_DIR = Path(__file__).resolve().parents[2]
if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))

from qa_nlp.src import evaluate as eval_mod


def write_questions(path, rows):
    with Path(path).open("w", encoding="utf-8") as file:
        for row in rows:
            file.write(json.dumps(row) + "\n")


def read_summary(output):
    for line in output.splitlines():
        if line.startswith("{'n':"):
            return ast.literal_eval(line)
    raise AssertionError("Evaluation summary was not printed")


def make_passages(pages):
    return [
        {
            "evidence_unit_id": f"passage-{number}",
            "pdf_page_start": page,
            "retrieval_score": 1.0 / number,
        }
        for number, page in enumerate(pages, 1)
    ]


def make_question(question_id, pages, answerable=True, split="test"):
    answers = ["air bersih"] if answerable else []
    return {
        "id": question_id,
        "question": question_id,
        "answers": answers,
        "source_pdf_pages": pages,
        "answerable": answerable,
        "split": split,
    }


class DummyQA:
    def __init__(self, handler):
        self.handler = handler

    def ask(self, question):
        return self.handler(question)


@pytest.mark.parametrize("pages,gold,expected", [
    ([20, 21, 22, 23, 24], {20}, 1.0),
    ([21, 20, 22, 23, 24], {20}, 0.5),
    ([21, 22, 20, 23, 24], {20}, 1 / 3),
    ([21, 22, 23, 20, 24], {20}, 0.25),
    ([21, 22, 23, 24, 20], {20}, 0.2),
    ([21, 22, 23, 24, 25], {20}, 0.0),
    ([], {20}, 0.0),
    ([21, 21, 20, 23, 24], {20}, 1 / 3),
    ([21, 22, 20, 23, 24], {20, 22}, 0.5),
])
def test_reciprocal_rank_uses_first_relevant_passage(pages, gold, expected):
    result = eval_mod.retrieval_reciprocal_rank(make_passages(pages), gold)
    assert result == pytest.approx(expected)


@pytest.mark.parametrize("prediction,answers,expected", [
    ("Air bersih [S1]", ["air bersih"], (1, 1.0)),
    ("Air bersih (S1)", ["air bersih"], (1, 1.0)),
    ("ＡＩＲ bersih （Ｓ１）", ["air bersih"], (1, 1.0)),
    ("air air bersih", ["air bersih"], (0, 0.8)),
    ("bersih air", ["air bersih"], (0, 1.0)),
    ("air bersih", ["air", "air bersih"], (1, 1.0)),
    ("", [""], (1, 1.0)),
    ("air", [], (0, 0.0)),
])
def test_exact_match_and_token_f1(prediction, answers, expected):
    exact, f1 = eval_mod.scores(prediction, answers)
    assert exact == expected[0]
    assert f1 == pytest.approx(expected[1])


def test_evaluate_exports_all_four_metrics_at_top_five(tmp_path, capsys):
    qa_path = tmp_path / "qa_pairs.jsonl"
    out_csv = tmp_path / "review.csv"
    rankings = {
        "rank-1": [20, 99, 98, 97, 96],
        "rank-2": [99, 20, 98, 97, 96],
        "rank-3": [99, 98, 20, 97, 96],
        "rank-5": [99, 99, 99, 99, 20],
        "missing": [99, 98, 97, 96, 95, 20],
        "unanswerable": [99, 98, 97, 96, 95],
    }
    rows = [
        make_question("rank-1", [20, 21]),
        make_question("rank-2", [20]),
        make_question("rank-3", [20]),
        make_question("rank-5", [20]),
        make_question("missing", [20]),
        make_question("unanswerable", [], answerable=False),
        make_question("other-split", [20], split="dev"),
    ]
    write_questions(qa_path, rows)

    def handler(question):
        passages = make_passages(rankings[question])
        return {
            "answer": "air bersih",
            "found": True,
            "reason": "ok",
            "confidence": 0.85,
            "sources": [{"pdf_page": rankings[question][0]}],
            "retrieved_passages": passages,
        }

    summary, _, saved_path = eval_mod.evaluate(
        system=DummyQA(handler),
        qa_path=qa_path,
        split="test",
        top_k=5,
        output_path=out_csv,
    )
    printed = read_summary(capsys.readouterr().out)
    assert saved_path == out_csv
    assert printed == summary
    assert summary["n"] == 6
    assert summary["n_answerable"] == 5
    assert summary["retrieval_top_k"] == 5
    assert summary["exact_match"] == pytest.approx(1.0)
    assert summary["token_f1"] == pytest.approx(1.0)
    assert summary["page_recall_at_k"] == pytest.approx((0.5 + 1.0 + 1.0 + 1.0 + 0.0) / 5)
    assert summary["retrieval_mrr_at_k"] == pytest.approx((1.0 + 0.5 + 1 / 3 + 0.2 + 0.0) / 5)

    with out_csv.open("r", encoding="utf-8", newline="") as file:
        csv_rows = list(csv.DictReader(file))
    assert len(csv_rows) == 6
    assert json.loads(csv_rows[3]["retrieved_page_ranking"]) == [99, 99, 99, 99, 20]
    assert float(csv_rows[3]["retrieval_reciprocal_rank"]) == pytest.approx(0.2)
    assert float(csv_rows[3]["page_recall"]) == pytest.approx(1.0)
    assert json.loads(csv_rows[4]["retrieved_page_ranking"]) == [99, 98, 97, 96, 95]
    assert float(csv_rows[4]["page_recall"]) == 0.0
    assert float(csv_rows[4]["retrieval_reciprocal_rank"]) == 0.0
    for field in ["exact_match", "token_f1", "page_recall", "retrieval_reciprocal_rank"]:
        assert csv_rows[5][field] == ""


def test_ask_exception_records_zero_metrics_and_error(tmp_path):
    qa_path = tmp_path / "qa_pairs.jsonl"
    out_csv = tmp_path / "review.csv"
    write_questions(qa_path, [make_question("failed", [20])])

    def handler(_question):
        raise RuntimeError("Pipeline failed")

    summary, results, _ = eval_mod.evaluate(
        system=DummyQA(handler),
        qa_path=qa_path,
        output_path=out_csv,
    )
    assert summary["exact_match"] == 0.0
    assert summary["token_f1"] == 0.0
    assert summary["page_recall_at_k"] == 0.0
    assert summary["retrieval_mrr_at_k"] == 0.0
    assert results[0]["error"] == "Pipeline failed"


def test_unanswerable_only_split_has_no_metric_average(tmp_path):
    qa_path = tmp_path / "qa_pairs.jsonl"
    out_csv = tmp_path / "review.csv"
    write_questions(qa_path, [make_question("unanswerable", [], answerable=False)])

    def handler(_question):
        return {
            "answer": "Maaf, tidak ditemukan.",
            "found": False,
            "reason": "low_coverage",
            "confidence": 0.1,
            "sources": [],
            "retrieved_passages": [],
        }

    summary, _, _ = eval_mod.evaluate(
        system=DummyQA(handler),
        qa_path=qa_path,
        output_path=out_csv,
    )
    assert summary["n_answerable"] == 0
    for field in ["exact_match", "token_f1", "page_recall_at_k", "retrieval_mrr_at_k"]:
        assert summary[field] is None


def test_answerable_question_requires_evidence_pages(tmp_path):
    qa_path = tmp_path / "qa_pairs.jsonl"
    write_questions(qa_path, [make_question("invalid", [])])
    with pytest.raises(ValueError, match="requires source_pdf_pages"):
        eval_mod.evaluate(system=DummyQA(lambda _q: {}), qa_path=qa_path)


def test_empty_selected_split_is_rejected(tmp_path):
    qa_path = tmp_path / "qa_pairs.jsonl"
    write_questions(qa_path, [])
    with pytest.raises(ValueError, match="No questions found"):
        eval_mod.evaluate(system=DummyQA(lambda _q: {}), qa_path=qa_path)
