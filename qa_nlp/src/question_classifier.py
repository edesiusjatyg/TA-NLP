"""
Klasifikasi pertanyaan berbasis aturan (regex).

Satu tabel pola menghasilkan `intent`; `answer_type` diturunkan dari intent
lewat INTENT_TO_ANSWER_TYPE sehingga keduanya tidak bisa saling bertentangan.
Urutan pola penting: pola yang lebih spesifik harus berada di atas.
"""
import re

INTENT_PATTERNS = [
    ("DEFINITION", [r"\bapa\s+(itu|yang dimaksud|arti)\b", r"\bdefinisi\b", r"\bpengertian\b",
                    r"\bapa\s+maksud\b"]),
    ("CAUSE", [r"\b(mengapa|kenapa)\b", r"\bpenyebab\b", r"\bapa\s+yang\s+menyebabkan\b"]),
    ("PREVENTION", [r"\b(mencegah|pencegahan|menghindari|mitigasi)\b"]),
    ("IMPACT", [r"\b(dampak|akibat|pengaruh)\b"]),
    ("ACTION", [r"\bapa\s+yang\s+(harus|perlu|sebaiknya)\s+dilakukan\b",
                r"\bbagaimana\b", r"\b(langkah|tindakan|cara)\b"]),
    ("LOCATION", [r"\b(di\s*mana|ke\s*mana|dari\s*mana)\b"]),
    ("PERSON_OR_ORG", [r"\b(siapa|lembaga apa|instansi apa|institusi apa)\b"]),
    ("DURATION", [r"\bberapa\s+(lama|menit|jam|detik|hari)\b"]),
    ("TIME", [r"\b(kapan)\b"]),
    ("QUANTITY", [r"\b(berapa|jumlah|seberapa)\b"]),
]

INTENT_TO_ANSWER_TYPE = {
    "DEFINITION": "DEFINITION",
    "CAUSE": "CAUSE",
    "PREVENTION": "PROCEDURE",
    "ACTION": "PROCEDURE",
    "IMPACT": "IMPACT",
    "LOCATION": "LOCATION",
    "PERSON_OR_ORG": "PERSON_OR_ORG",
    "DURATION": "DURATION",
    "TIME": "TIME",
    "QUANTITY": "NUMBER",
    "GENERAL": "DESCRIPTION",
}


def classify_question(question):
    q = (question or "").lower().strip()
    intent = "GENERAL"
    for label, patterns in INTENT_PATTERNS:
        if any(re.search(p, q) for p in patterns):
            intent = label
            break
    return {"intent": intent, "answer_type": INTENT_TO_ANSWER_TYPE[intent]}