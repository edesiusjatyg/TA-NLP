import warnings
from functools import lru_cache

from nltk.tokenize import RegexpTokenizer
from nltk.corpus import stopwords

try:
    from Sastrawi.Stemmer.StemmerFactory import StemmerFactory
    _stemmer = StemmerFactory().create_stemmer()
except Exception as exc:
    _stemmer = None
    warnings.warn(
        f"Sastrawi tidak dapat dimuat ({exc}). Stemming dimatikan sehingga "
        "kualitas pencarian akan turun. Jalankan: pip install Sastrawi",
        RuntimeWarning,
    )

TOKENIZER = RegexpTokenizer(r"[A-Za-zÀ-ÿ0-9]+")
FALLBACK_STOPWORDS = {
    "apa", "apakah", "yang", "di", "ke", "dari", "dan", "atau", "untuk", "pada",
    "saat", "ketika", "dengan", "dalam", "adalah", "itu", "ini", "agar",
    "bagaimana", "mengapa", "kenapa", "siapa", "kapan", "dimana", "berapa",
    "harus", "dapat", "bisa", "oleh", "sebuah", "tersebut", "anda", "kita",
    "saya", "kami", "jika", "bila", "apabila", "sebaiknya", "bolehkah", "kah",
}


def tokenize(text):
    return TOKENIZER.tokenize((text or "").lower())


@lru_cache(maxsize=1)
def get_stopwords():
    """Stopword NLTK (Indonesia) + daftar cadangan. Mencoba mengunduh otomatis."""
    words = set()
    try:
        words = set(stopwords.words("indonesian"))
    except LookupError:
        try:
            import nltk
            nltk.download("stopwords", quiet=True)
            words = set(stopwords.words("indonesian"))
        except Exception:
            warnings.warn(
                "Stopword NLTK tidak tersedia; memakai daftar cadangan yang "
                "lebih pendek. Jalankan: python -m nltk.downloader stopwords",
                RuntimeWarning,
            )
    return frozenset(words | FALLBACK_STOPWORDS)


@lru_cache(maxsize=None)
def stem_token(token):
    """Stem satu token (di-cache karena Sastrawi lambat)."""
    return _stemmer.stem(token) if _stemmer else token


def has_stemmer():
    return _stemmer is not None


def normalize_tokens(text, remove_stopwords=True, stemming=True):
    tokens = tokenize(text)
    if remove_stopwords:
        stops = get_stopwords()
        tokens = [t for t in tokens if t not in stops]
    if stemming:
        tokens = [stem_token(t) for t in tokens]
    return tokens


def preprocess_question(question):
    if not question or not question.strip():
        raise ValueError("Pertanyaan tidak boleh kosong.")
    tokens = normalize_tokens(question)
    return {
        "original": question.strip(),
        "tokens": tokens,
        "normalized": " ".join(tokens),
    }