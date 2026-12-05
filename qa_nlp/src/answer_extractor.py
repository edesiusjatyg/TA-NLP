import re
from functools import lru_cache

from .question_processor import normalize_tokens, tokenize, stem_token
from .query_terms import build_query_terms

W_COVERAGE, W_TYPE, W_RETRIEVAL = 0.55, 0.25, 0.20
SECTION_DISCOUNT = 0.60  # istilah yang hanya cocok dengan judul bagian bernilai 60%
GATED_TYPES = {"NUMBER", "DURATION"}

_ABBREV = ("dll", "dsb", "dst", "no", "hal", "dr", "ir", "prof", "mis", "yg", "dgn", "tsb")
_ABBREV_RE = re.compile(r"\b(" + "|".join(_ABBREV) + r")\.", re.IGNORECASE)
SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"“(])|\n+")
MIN_CHARS, MIN_WORDS = 20, 4


def split_sentences(text):
    protected = _ABBREV_RE.sub(lambda m: m.group(1) + "\u2024", text)  # titik pengganti
    parts = SENTENCE_SPLIT.split(protected)
    sentences = [p.replace("\u2024", ".").strip() for p in parts if p]
    return [s for s in sentences if len(s) >= MIN_CHARS and len(s.split()) >= MIN_WORDS]


@lru_cache(maxsize=None)
def _tokens(text):
    return frozenset(normalize_tokens(text))


_RE = lambda p: re.compile(p, re.IGNORECASE)
DEF_RE = _RE(r"\b(adalah|merupakan|yaitu|ialah|terdiri (dari|atas)|disebut|berupa|didefinisikan)\b")
CAUSE_RE = _RE(r"\b(disebabkan|penyebab|menyebabkan|karena|dipicu|memicu|dikarenakan|faktor|timbul|akibat)\b")
IMPACT_RE = _RE(r"\b(dampak|mengakibatkan|menyebabkan|merusak|kerusakan|korban|kerugian|menimbulkan|merobohkan|mematikan)\b")
PROCEDURE_RE = _RE(
    r"\b(lakukan|melakukan|gunakan|hindari|hindarkan|jauhi|segera|pastikan|siapkan|menyiapkan|menuju|"
    r"berlindung|lindungi|matikan|periksa|ikuti|dengarkan|tinggalkan|evakuasi|hubungi|jangan|bawa|"
    r"tutup|bersihkan|waspada|waspadai|perhatikan|upayakan|usahakan|berhenti|membuat|mencegah|"
    r"membangun|menanam|penghijauan|mitigasi|cabut|nyalakan|tetap)\b")
LOCATION_RE = _RE(r"\b(wilayah|provinsi|kabupaten|kota|pantai|dataran|lereng|sungai|laut|daerah|kawasan|"
                  r"zona|jalur|tempat|lokasi|posko|shelter|bukit|gedung|lapangan|pesisir|bangunan|tebing)\b")
ORG_RE = _RE(r"\b(bnpb|bpbd|bmkg|pvmbg|basarnas|tni|polri|pemerintah|dinas|kementerian|petugas|"
             r"institusi|lembaga|badan|relawan|tim|pihak berwenang)\b")
TIME_RE = _RE(r"\b(pukul|hari|tanggal|bulan|tahun|menit|jam|detik|minggu|segera|sebelum|sesudah|setelah)\b|\d")
NUMBER_RE = _RE(r"\d|\b(satu|dua|tiga|empat|lima|enam|tujuh|delapan|sembilan|sepuluh)\b")
DURATION_RE = _RE(r"\d|\b(menit|detik|jam|hari|minggu|bulan|tahun|sebentar|singkat|beberapa saat)\b")

SIMPLE_PATTERNS = {
    "CAUSE": CAUSE_RE, "IMPACT": IMPACT_RE, "PROCEDURE": PROCEDURE_RE,
    "LOCATION": LOCATION_RE, "PERSON_OR_ORG": ORG_RE, "TIME": TIME_RE,
    "NUMBER": NUMBER_RE, "DURATION": DURATION_RE,
}


def _definition_match(sentence, term_stems, max_subject_tokens=6):
    """Kalimat definisi: subjek pertanyaan berada di bagian SEBELUM kata definisi
    ('X adalah/merupakan/terdiri dari ...') dan subjek itu pendek (<= 6 token)."""
    match = DEF_RE.search(sentence)
    if not match:
        return False
    subject_tokens = tokenize(sentence[:match.start()])
    if not subject_tokens or len(subject_tokens) > max_subject_tokens:
        return False
    return bool({stem_token(t) for t in subject_tokens} & term_stems)


def answer_type_match(sentence, answer_type, term_stems=frozenset()):
    """True/False jika tipe punya pola; None jika tipe tidak punya pola (DESCRIPTION)."""
    if answer_type == "DEFINITION":
        return _definition_match(sentence, term_stems)
    pattern = SIMPLE_PATTERNS.get(answer_type)
    return bool(pattern.search(sentence)) if pattern else None


def extract_candidates(question, passages, answer_type, idf=None,
                       use_pos=True, use_type=True, top_n=8):
    if not passages:
        return []
    terms = build_query_terms(question, answer_type, idf=idf, use_pos=use_pos)
    total_weight = sum(terms.values()) or 1.0
    term_stems = frozenset(terms)
    max_retrieval = max(p["retrieval_score"] for p in passages) or 1.0

    candidates, seen = [], set()
    for passage in passages:
        relevance = passage["retrieval_score"] / max_retrieval
        section_tokens = _tokens(passage.get("section", ""))
        for sentence in split_sentences(passage["clean_text"]):
            key = sentence.lower()
            if key in seen:
                continue
            seen.add(key)

            type_ok = answer_type_match(sentence, answer_type, term_stems) if use_type else None
            if use_type and answer_type in GATED_TYPES and not type_ok:
                continue

            s_tokens = _tokens(sentence)
            matched = sum(w if t in s_tokens else SECTION_DISCOUNT * w
                          for t, w in terms.items() if t in s_tokens or t in section_tokens)
            coverage = matched / total_weight
            score = (W_COVERAGE * coverage
                     + W_TYPE * (1.0 if type_ok else 0.0)
                     + W_RETRIEVAL * relevance)
            candidates.append({
                "answer": sentence,
                "score": float(score),
                "coverage": float(coverage),
                "type_match": type_ok,
                "retrieval_score": passage["retrieval_score"],
                "source": passage,
            })
    candidates.sort(key=lambda c: c["score"], reverse=True)
    return candidates[:top_n]