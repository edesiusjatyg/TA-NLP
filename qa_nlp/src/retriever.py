import math
from collections import Counter

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from .question_processor import normalize_tokens


class PassageRetriever:
    def __init__(self, passages):
        if not passages:
            raise ValueError("Korpus tidak memiliki passage yang dapat digunakan.")
        self.passages = passages
        self.vectorizer = TfidfVectorizer(
            tokenizer=lambda text: normalize_tokens(text),
            token_pattern=None,
            lowercase=True,
            ngram_range=(1, 2),
            sublinear_tf=True,
        )
        self.matrix = self.vectorizer.fit_transform(
            [p["retrieval_text"] for p in passages]
        )
        # Document frequency unigram dihitung dari clean_text (tanpa judul bagian)
        # agar kata pada header tidak menggembungkan df.
        self.n_docs = len(passages)
        self.df = Counter()
        for p in passages:
            self.df.update(set(normalize_tokens(p["clean_text"])))

    def idf(self, term):
        """IDF terhaluskan. Istilah di luar korpus (df=0) mendapat nilai maksimum."""
        return math.log((self.n_docs + 1) / (self.df.get(term, 0) + 1)) + 1.0

    def search(self, question, top_k=5):
        query_vector = self.vectorizer.transform([question])
        scores = cosine_similarity(query_vector, self.matrix).ravel()
        ranked = scores.argsort()[::-1][:top_k]
        results = []
        for idx in ranked:
            if scores[idx] <= 0:  # passage tanpa kecocokan sama sekali tidak dikembalikan
                break
            item = dict(self.passages[idx])
            item["retrieval_score"] = float(scores[idx])
            results.append(item)
        return results