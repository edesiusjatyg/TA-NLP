GATED_MESSAGES = {
    "NUMBER": "angka",
    "DURATION": "durasi atau satuan waktu",
}


def process_answer(candidates, threshold=0.50, min_coverage=0.35, answer_type=None):
    """
    Memilih jawaban terbaik atau menolak.
    Penolakan memakai dua syarat: cakupan istilah pertanyaan (coverage) dan skor
    gabungan. `reason` menjelaskan alasan penolakan agar mudah dianalisis.
    """
    def reject(message, reason, confidence=0.0):
        return {"answer": message, "confidence": round(confidence, 4),
                "sources": [], "found": False, "reason": reason}

    if not candidates:
        what = GATED_MESSAGES.get(answer_type)
        if what:
            return reject(f"Maaf, tidak ditemukan kalimat yang memuat {what} untuk pertanyaan ini.",
                          "no_type_match")
        return reject("Maaf, jawaban tidak ditemukan dalam korpus.", "no_candidates")

    best = candidates[0]
    if best["coverage"] < min_coverage:
        return reject("Maaf, topik pertanyaan tidak ditemukan secara memadai dalam korpus.",
                      "low_coverage", best["score"])
    if best["score"] < threshold:
        return reject("Maaf, jawaban yang cukup relevan tidak ditemukan dalam korpus.",
                      "low_score", best["score"])

    source = best["source"]
    return {
        "answer": best["answer"],
        "confidence": round(best["score"], 4),
        "sources": [{
            "evidence_unit_id": source.get("evidence_unit_id"),
            "section": source.get("section"),
            "pdf_page": source.get("pdf_page_start"),
            "book_page": source.get("book_page_start"),
            "review_status": source.get("review_status"),
            "source_quality_flag": source.get("source_quality_flag", []),
        }],
        "found": True,
        "reason": "ok",
    }