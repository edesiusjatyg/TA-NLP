import argparse
from collections import Counter
import csv
from datetime import datetime
import json
from pathlib import Path
import re
import unicodedata

from .qa_pipeline import QuestionAnsweringSystem

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CORPUS_PATH = PROJECT_ROOT / "corpus" / "output" / "classic_passages.jsonl"
DEFAULT_QA_PATH = PROJECT_ROOT / "evaluation" / "qa_pairs.jsonl"
DEFAULT_OUTPUT_DIR = PROJECT_ROOT / "qa_nlp"
DEFAULT_SPLIT = "test"
DEFAULT_TOP_K = 5


def tokens(text):
    text = unicodedata.normalize("NFKC", text or "")
    text = re.sub(r"\[S\d+\]|\(S\d+\)", " ", text, flags=re.IGNORECASE)
    text = text.casefold()
    return re.findall(r"\w+", text)


def scores(prediction, answers):
    predicted = tokens(prediction)
    predicted_counts = Counter(predicted)
    exact = 0
    best_f1 = 0.0

    for reference_answer in answers:
        gold = tokens(reference_answer)
        if predicted == gold:
            exact = 1

        gold_counts = Counter(gold)
        overlap = sum(
            min(count, gold_counts[token])
            for token, count in predicted_counts.items()
        )

        total_tokens = len(predicted) + len(gold)
        f1 = 1.0 if total_tokens == 0 else (2 * overlap / total_tokens)
        if f1 > best_f1:
            best_f1 = f1

    return exact, best_f1


def passage_pdf_page(passage):
    if "pdf_page_start" in passage and passage["pdf_page_start"] is not None:
        return passage["pdf_page_start"]
    if "pdf_page" in passage and passage["pdf_page"] is not None:
        return passage["pdf_page"]
    source = passage.get("source")
    if isinstance(source, dict):
        return source.get("pdf_page")
    return None


def retrieval_reciprocal_rank(passages, gold_pages):
    for rank, passage in enumerate(passages, 1):
        if passage_pdf_page(passage) in gold_pages:
            return 1.0 / rank
    return 0.0


def load_questions(qa_path, split=DEFAULT_SPLIT):
    rows = []
    with Path(qa_path).open("r", encoding="utf-8") as file:
        for line in file:
            if not line.strip():
                continue
            row = json.loads(line)
            if row.get("split") == split:
                rows.append(row)
    if not rows:
        raise ValueError(f"No questions found for split {split}.")
    return rows


def evaluate(
    system=None,
    qa_path=DEFAULT_QA_PATH,
    corpus_path=DEFAULT_CORPUS_PATH,
    split=DEFAULT_SPLIT,
    top_k=DEFAULT_TOP_K,
    output_path=None,
    allow_pending=True,
    use_pos=True,
    use_type=True,
    threshold=0.50,
    min_coverage=0.30,
):
    rows = load_questions(qa_path, split=split)

    for number, row in enumerate(rows, 1):
        if row["answerable"] and not row.get("source_pdf_pages"):
            raise ValueError(
                f"Answerable question {row.get('id', number)} requires source_pdf_pages."
            )

    if system is None:
        system = QuestionAnsweringSystem(
            corpus_path,
            allow_pending=allow_pending,
            use_pos=use_pos,
            use_type=use_type,
            threshold=threshold,
            min_coverage=min_coverage,
        )

    results = []
    for number, row in enumerate(rows, 1):
        qid = row.get("id", str(number))
        gold_pages = set(row.get("source_pdf_pages", []))
        error = ""

        try:
            result = system.ask(row["question"])
        except Exception as exc:
            error = str(exc)
            result = {
                "answer": "",
                "found": False,
                "reason": "error",
                "confidence": 0.0,
                "sources": [],
                "retrieved_passages": [],
            }

        retrieved = result.get("retrieved_passages", [])[:top_k]
        retrieved_page_ranking = [passage_pdf_page(p) for p in retrieved]
        found_pages = {page for page in retrieved_page_ranking if page is not None}
        source_pages = {
            source.get("pdf_page")
            for source in result.get("sources", [])
            if source.get("pdf_page") is not None
        }
        prediction = result.get("answer", "")

        if row["answerable"]:
            exact, f1 = scores(prediction, row["answers"])
            matched_pages = gold_pages.intersection(found_pages)
            recall = len(matched_pages) / len(gold_pages)
            reciprocal_rank = retrieval_reciprocal_rank(retrieved, gold_pages)
        else:
            exact = ""
            f1 = ""
            recall = ""
            reciprocal_rank = ""

        results.append({
            "id": qid,
            "question": row["question"],
            "gold_answers": row["answers"],
            "prediction": prediction,
            "found": result.get("found", False),
            "reason": result.get("reason", ""),
            "confidence": result.get("confidence", 0.0),
            "gold_pages": sorted(gold_pages),
            "retrieved_pages": sorted(found_pages),
            "retrieved_page_ranking": retrieved_page_ranking,
            "source_pages": sorted(source_pages),
            "exact_match": exact,
            "token_f1": f1,
            "page_recall": recall,
            "retrieval_reciprocal_rank": reciprocal_rank,
            "error": error,
            "correctness": "",
            "notes": "",
        })
        print(f"{number}/{len(rows)}: {qid}")

    if output_path is None:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        output_path = DEFAULT_OUTPUT_DIR / f"review_{timestamp}.csv"
    else:
        output_path = Path(output_path)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=results[0].keys())
        writer.writeheader()
        for row in results:
            csv_row = row.copy()
            csv_row["gold_answers"] = json.dumps(row["gold_answers"], ensure_ascii=False)
            csv_row["retrieved_page_ranking"] = json.dumps(row["retrieved_page_ranking"])
            writer.writerow(csv_row)

    answerable_rows = [row for row in results if row["exact_match"] != ""]
    answerable_count = len(answerable_rows)

    if answerable_count > 0:
        mean_exact = sum(row["exact_match"] for row in answerable_rows) / answerable_count
        mean_f1 = sum(row["token_f1"] for row in answerable_rows) / answerable_count
        mean_recall = sum(row["page_recall"] for row in answerable_rows) / answerable_count
        mean_reciprocal_rank = (
            sum(row["retrieval_reciprocal_rank"] for row in answerable_rows)
            / answerable_count
        )
    else:
        mean_exact = None
        mean_f1 = None
        mean_recall = None
        mean_reciprocal_rank = None

    summary = {
        "n": len(results),
        "n_answerable": answerable_count,
        "retrieval_top_k": top_k,
        "exact_match": mean_exact,
        "token_f1": mean_f1,
        "page_recall_at_k": mean_recall,
        "retrieval_mrr_at_k": mean_reciprocal_rank,
    }
    print(summary)
    print("Review:", str(output_path))
    return summary, results, output_path


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description="Evaluasi batch sistem QA NLP (EM, Token F1, Page Recall@K, MRR@K)."
    )
    parser.add_argument("--qa-path", type=Path, default=DEFAULT_QA_PATH)
    parser.add_argument("--corpus-path", type=Path, default=DEFAULT_CORPUS_PATH)
    parser.add_argument("--split", default=DEFAULT_SPLIT)
    parser.add_argument("--top-k", type=int, default=DEFAULT_TOP_K)
    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument("--approved-only", action="store_true")
    parser.add_argument("--no-pos", action="store_true")
    parser.add_argument("--no-type", action="store_true")
    parser.add_argument("--threshold", type=float, default=0.50)
    parser.add_argument("--min-coverage", type=float, default=0.30)
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    evaluate(
        qa_path=args.qa_path,
        corpus_path=args.corpus_path,
        split=args.split,
        top_k=args.top_k,
        output_path=args.output,
        allow_pending=not args.approved_only,
        use_pos=not args.no_pos,
        use_type=not args.no_type,
        threshold=args.threshold,
        min_coverage=args.min_coverage,
    )


if __name__ == "__main__":
    main()
