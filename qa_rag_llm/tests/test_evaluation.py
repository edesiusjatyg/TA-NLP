from collections import Counter
from datetime import datetime
import ast
import csv
import json
import os
import re
import unicodedata

import pytest


PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
NOTEBOOK_PATH = os.path.join(PROJECT_DIR, "qa_rag_llm", "qa_rag_ollama.ipynb")
DATASET_PATH = os.path.join(PROJECT_DIR, "evaluation", "qa_pairs.jsonl")


@pytest.fixture
def evaluation(tmp_path):
    root = str(tmp_path)
    os.makedirs(os.path.join(root, "qa_rag_llm"))
    namespace = {
        "Counter": Counter,
        "datetime": datetime,
        "csv": csv,
        "json": json,
        "os": os,
        "re": re,
        "unicodedata": unicodedata,
        "ROOT": root,
        "QA_PATH": os.path.join(root, "questions.jsonl"),
        "EVAL_SPLIT": "test",
        "TOP_K": 4,
    }
    with open(NOTEBOOK_PATH, encoding="utf-8") as file:
        notebook = json.load(file)
    for cell in notebook["cells"]:
        if cell.get("id") in {"scoring", "evaluation"}:
            exec("".join(cell["source"]), namespace)
    return namespace


def write_questions(namespace, rows):
    with open(namespace["QA_PATH"], "w", encoding="utf-8") as file:
        for row in rows:
            file.write(json.dumps(row) + "\n")


def read_review(namespace):
    folder = os.path.join(namespace["ROOT"], "qa_rag_llm")
    filenames = os.listdir(folder)
    assert len(filenames) == 1
    with open(os.path.join(folder, filenames[0]), encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


def read_summary(output):
    for line in output.splitlines():
        if line.startswith("{'n':"):
            return ast.literal_eval(line)
    raise AssertionError("Evaluation summary was not printed")


def make_hits(pages):
    hits = []
    for number, page in enumerate(pages, 1):
        hits.append({"id": f"chunk-{number}", "source": {"pdf_page": page}})
    return hits


def make_question(question_id, pages, answerable=True):
    answers = []
    if answerable:
        answers.append("air bersih")
    return {
        "id": question_id,
        "question": question_id,
        "answers": answers,
        "source_pdf_pages": pages,
        "answerable": answerable,
        "split": "test",
    }


@pytest.mark.parametrize("pages,gold,expected", [
    ([20, 21, 22, 23], {20}, 1.0),
    ([21, 20, 22, 23], {20}, 0.5),
    ([21, 22, 20, 23], {20}, 1 / 3),
    ([21, 22, 23, 20], {20}, 0.25),
    ([21, 22, 23, 24], {20}, 0.0),
    ([], {20}, 0.0),
    ([21, 21, 20, 23], {20}, 1 / 3),
    ([21, 22, 20, 23], {20, 22}, 0.5),
])
def test_reciprocal_rank_uses_first_relevant_chunk(evaluation, pages, gold, expected):
    result = evaluation["retrieval_reciprocal_rank"](make_hits(pages), gold)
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
def test_exact_match_and_token_f1(evaluation, prediction, answers, expected):
    exact, f1 = evaluation["scores"](prediction, answers)
    assert exact == expected[0]
    assert f1 == pytest.approx(expected[1])


def test_evaluation_exports_all_four_metrics_at_top_four(evaluation, capsys):
    rankings = {
        "rank-1": [20, 99, 98, 97],
        "rank-2": [99, 20, 98, 97],
        "rank-3": [99, 98, 20, 97],
        "rank-4": [99, 99, 99, 20],
        "missing": [99, 98, 97, 96, 20],
        "unanswerable": [99, 98, 97, 96],
    }
    rows = []
    for question_id in rankings:
        if question_id == "unanswerable":
            row = make_question(question_id, [], answerable=False)
        elif question_id == "rank-1":
            row = make_question(question_id, [20, 21])
        else:
            row = make_question(question_id, [20])
        rows.append(row)
    skipped = make_question("other-split", [20])
    skipped["split"] = "dev"
    rows.append(skipped)
    write_questions(evaluation, rows)

    def answer(question):
        hits = make_hits(rankings[question])
        return {"text": "air bersih (S1)", "retrieved": hits, "hits": hits[:1], "error": ""}

    evaluation["answer"] = answer
    evaluation["evaluate"]()
    summary = read_summary(capsys.readouterr().out)
    assert summary["n"] == 6
    assert summary["n_answerable"] == 5
    assert summary["retrieval_top_k"] == 4
    assert summary["exact_match"] == 1.0
    assert summary["token_f1"] == 1.0
    assert summary["page_recall_at_k"] == pytest.approx(0.7)
    assert summary["retrieval_mrr_at_k"] == pytest.approx((1 + 0.5 + 1 / 3 + 0.25) / 5)

    results = read_review(evaluation)
    assert len(results) == 6
    assert json.loads(results[3]["retrieved_page_ranking"]) == [99, 99, 99, 20]
    assert float(results[3]["retrieval_reciprocal_rank"]) == 0.25
    assert float(results[3]["page_recall"]) == 1.0
    assert json.loads(results[4]["retrieved_page_ranking"]) == [99, 98, 97, 96]
    assert float(results[4]["page_recall"]) == 0.0
    assert float(results[4]["retrieval_reciprocal_rank"]) == 0.0
    for field in ["exact_match", "token_f1", "page_recall", "retrieval_reciprocal_rank"]:
        assert results[5][field] == ""


def test_generator_error_keeps_retrieval_metrics(evaluation, capsys):
    write_questions(evaluation, [make_question("request-error", [20])])
    hits = make_hits([20, 21, 22, 23])

    def answer(question):
        return {"text": "", "retrieved": hits, "hits": hits, "error": "Ollama unavailable"}

    evaluation["answer"] = answer
    evaluation["evaluate"]()
    summary = read_summary(capsys.readouterr().out)
    assert summary["exact_match"] == 0
    assert summary["token_f1"] == 0
    assert summary["page_recall_at_k"] == 1
    assert summary["retrieval_mrr_at_k"] == 1
    assert read_review(evaluation)[0]["error"] == "Ollama unavailable"


def test_answer_exception_records_zero_metrics_and_error(evaluation, capsys):
    write_questions(evaluation, [make_question("failed", [20])])

    def answer(question):
        raise RuntimeError("Retrieval failed")

    evaluation["answer"] = answer
    evaluation["evaluate"]()
    summary = read_summary(capsys.readouterr().out)
    assert summary["page_recall_at_k"] == 0
    assert summary["retrieval_mrr_at_k"] == 0
    assert read_review(evaluation)[0]["error"] == "Retrieval failed"


def test_unanswerable_only_split_has_no_metric_average(evaluation, capsys):
    write_questions(evaluation, [make_question("unanswerable", [], answerable=False)])

    def answer(question):
        return {"text": "Tidak ditemukan", "retrieved": [], "hits": [], "error": ""}

    evaluation["answer"] = answer
    evaluation["evaluate"]()
    summary = read_summary(capsys.readouterr().out)
    assert summary["n_answerable"] == 0
    for field in ["exact_match", "token_f1", "page_recall_at_k", "retrieval_mrr_at_k"]:
        assert summary[field] is None


def test_answerable_question_requires_evidence_pages(evaluation):
    write_questions(evaluation, [make_question("invalid", [])])
    with pytest.raises(ValueError, match="requires source_pdf_pages"):
        evaluation["evaluate"]()


def test_empty_selected_split_is_rejected(evaluation):
    write_questions(evaluation, [])
    with pytest.raises(ValueError, match="No questions found"):
        evaluation["evaluate"]()


def test_selected_twenty_questions_have_valid_evidence():
    with open(DATASET_PATH, encoding="utf-8") as file:
        rows = []
        for line in file:
            rows.append(json.loads(line))
    corpus_path = os.path.join(PROJECT_DIR, "corpus", "output", "classic_passages.jsonl")
    pages = set()
    with open(corpus_path, encoding="utf-8") as file:
        for line in file:
            pages.add(json.loads(line)["source"]["pdf_page"])
    assert len(rows) == 20
    ids = set()
    for number, row in enumerate(rows, 1):
        assert row["id"] == f"test-{number:02d}"
        assert row["id"] not in ids
        ids.add(row["id"])
        assert row["split"] == "test"
        if row["answerable"]:
            assert row["answers"]
            assert row["source_pdf_pages"]
            assert set(row["source_pdf_pages"]).issubset(pages)
        else:
            assert number == 20
            assert row["answers"] == []
            assert row["source_pdf_pages"] == []
