from .corpus_processor import prepare_passages
from .question_processor import preprocess_question
from .question_classifier import classify_question
from .linguistic_analysis import shallow_parse
from .retriever import PassageRetriever
from .answer_extractor import extract_candidates
from .answer_processor import process_answer


class QuestionAnsweringSystem:
    """
    use_pos / use_type dapat dimatikan untuk eksperimen ablation.
    threshold / min_coverage menentukan kapan sistem menolak menjawab.
    """

    def __init__(self, corpus_path, allow_pending=True, use_pos=True, use_type=True,
                 threshold=0.50, min_coverage=0.50):
        self.passages, self.skipped = prepare_passages(corpus_path, allow_pending)
        self.retriever = PassageRetriever(self.passages)
        self.use_pos, self.use_type = use_pos, use_type
        self.threshold, self.min_coverage = threshold, min_coverage

    def ask(self, question, top_k=None):
        # top_k = ukuran kolam kandidat. Default: seluruh passage yang cocok (korpus kecil);
        # ranking akhir ditentukan skor kalimat, bukan peringkat passage.
        top_k = top_k or len(self.passages)
        processed = preprocess_question(question)
        classification = classify_question(question)
        linguistic = shallow_parse(question)
        retrieved = self.retriever.search(question, top_k=top_k)
        candidates = extract_candidates(
            question, retrieved, classification["answer_type"],
            idf=self.retriever.idf, use_pos=self.use_pos, use_type=self.use_type,
        )
        result = process_answer(
            candidates, threshold=self.threshold, min_coverage=self.min_coverage,
            answer_type=classification["answer_type"],
        )
        result.update({
            "question": question,
            "question_processing": processed,
            "classification": classification,
            "linguistic_analysis": linguistic,
            "retrieved_passages": retrieved,
            "answer_candidates": candidates,
        })
        return result