"""
Membentuk istilah kueri berbobot dari pertanyaan.

Bobot istilah = IDF korpus x bobot POS.
- IDF: kata langka (mis. 'nuklir') lebih menentukan daripada kata umum ('bencana').
  Kata yang tidak ada di korpus mendapat IDF maksimum, sehingga pertanyaan di
  luar korpus menghasilkan cakupan rendah dan ditolak.
- POS: NN/VB/CD lebih penting daripada kata fungsi.
- Kata 'bentuk pertanyaan' (penyebab, cara, definisi, dampak...) dibuang karena
  menandai jenis jawaban, bukan topik. Penanda jenis jawaban ditangani oleh
  `answer_type_match`.
"""
from .question_processor import get_stopwords, stem_token
from .linguistic_analysis import simple_pos_tag

POS_WEIGHT = {"NN": 1.0, "CD": 1.0, "VB": 0.8, "JJ": 0.8}
DEFAULT_POS_WEIGHT = 0.4

FORM_WORDS = {
    "CAUSE": ["penyebab", "sebab", "faktor", "menyebabkan"],
    "DEFINITION": ["definisi", "pengertian", "maksud", "arti"],
    "PROCEDURE": ["cara", "langkah", "tindakan", "lakukan", "dilakukan"],
    "IMPACT": ["dampak", "akibat", "pengaruh"],
    "DURATION": ["lama"],
    "NUMBER": ["jumlah", "banyak"],
}


def _form_stems(answer_type):
    return {stem_token(w) for w in FORM_WORDS.get(answer_type, [])}


def build_query_terms(question, answer_type="DESCRIPTION", idf=None, use_pos=True):
    """Mengembalikan {stem: bobot}."""
    idf = idf or (lambda _t: 1.0)
    stops = get_stopwords()
    tagged = [(t, tag) for t, tag in simple_pos_tag(question) if t not in stops]

    def collect(skip_stems):
        terms = {}
        for token, tag in tagged:
            stem = stem_token(token)
            if stem in skip_stems:
                continue
            pos_w = POS_WEIGHT.get(tag, DEFAULT_POS_WEIGHT) if use_pos else 1.0
            terms[stem] = max(terms.get(stem, 0.0), idf(stem) * pos_w)
        return terms

    terms = collect(_form_stems(answer_type))
    return terms or collect(set())
