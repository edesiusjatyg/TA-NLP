"""
POS tagging dan shallow parsing sederhana untuk Bahasa Indonesia.

Tagger berbasis aturan + leksikon kecil (transparan, bukan model statistik).
Urutan keputusan:
  1. kelas tertutup (kata tanya, preposisi, konjungsi, determiner, modal, negasi)
  2. angka
  3. leksikon (kata kerja imperatif, kata sifat, kata benda yang sering salah)
  4. pola nominalisasi (pe-..-an, ke-..-an, per-..-an, ..-an) -> NN
  5. prefiks verba (me-, di-, ber-, ter-) -> VB, HANYA jika stemmer Sastrawi
     benar-benar mengubah kata (menghindari "dinas", "pemerintah" jadi VB)
  6. default NN

Hasil POS dipakai oleh `query_terms.py` untuk memberi bobot pada kata
pertanyaan (NN/VB/CD lebih penting daripada kata fungsi).
"""
import re
from nltk.tokenize import RegexpTokenizer
from nltk.chunk import RegexpParser

from .question_processor import stem_token, has_stemmer

TOKENIZER = RegexpTokenizer(r"[A-Za-zÀ-ÿ0-9]+")

QUESTION_WORDS = {"apa", "apakah", "siapa", "kapan", "dimana", "mana", "mengapa",
                  "kenapa", "bagaimana", "berapa", "adakah", "bolehkah"}
PREPOSITIONS = {"di", "ke", "dari", "pada", "dengan", "untuk", "oleh", "dalam",
                "terhadap", "antara", "sejak", "hingga", "sampai", "tentang", "bagi"}
CONJUNCTIONS = {"dan", "atau", "tetapi", "karena", "sehingga", "jika", "bila",
                "apabila", "ketika", "saat", "agar", "serta", "namun"}
DETERMINERS = {"yang", "itu", "ini", "para", "sebuah", "suatu", "tersebut",
               "setiap", "semua", "beberapa"}
MODALS = {"harus", "dapat", "bisa", "boleh", "akan", "sedang", "telah", "sudah",
          "perlu", "mesti", "sebaiknya"}
NEGATIONS = {"tidak", "jangan", "bukan", "belum"}
NUMBER_WORDS = {"satu", "dua", "tiga", "empat", "lima", "enam", "tujuh",
                "delapan", "sembilan", "sepuluh", "puluhan", "ratusan", "ribuan"}

# Kata kerja yang tidak berimbuhan (imperatif) atau sering muncul di korpus.
COMMON_VERBS = {
    "terjadi", "dilakukan", "melakukan", "menyebabkan", "mengakibatkan", "mencegah",
    "menghindari", "melindungi", "menjauhi", "menuju", "gunakan", "menggunakan",
    "berlindung", "menyelamatkan", "menyiapkan", "mengetahui", "lakukan", "jauhi",
    "hindari", "siapkan", "pastikan", "matikan", "periksa", "ikuti", "dengarkan",
    "tinggalkan", "hubungi", "tutup", "bersihkan", "waspadai", "perhatikan",
    "lindungi", "cabut", "nyalakan", "ketahui", "kenali", "simak", "bawa",
    "berhenti", "bertahan", "berlari",
}
COMMON_ADJECTIVES = {"besar", "kecil", "tinggi", "rendah", "kuat", "aman", "rawan",
                     "berbahaya", "terjal", "labil", "deras", "kokoh", "panas",
                     "dingin", "kering", "basah", "cepat", "lama", "singkat"}
# Kata benda yang polanya mirip kata kerja berimbuhan.
KNOWN_NOUNS = {"pemerintah", "dinas", "petugas", "pengungsi", "penduduk", "pemukiman",
               "perahu", "pelabuhan", "pegunungan", "penyebab", "dampak", "mitigasi",
               "bencana", "bahaya", "gempa", "bumi", "tsunami", "banjir", "longsor",
               "gunungapi", "erupsi", "korban", "kendaraan", "peringatan", "kebakaran"}

SUPERLATIVE_RE = re.compile(r"^ter(" + "|".join(sorted(COMMON_ADJECTIVES, key=len, reverse=True)) + r")$")
NOMINAL_RE = re.compile(r"^(pe|per|ke|peng|pem|pen|peny)\w{3,}an$")
VERB_PREFIX_RE = re.compile(r"^(me|di|ber|ter)\w+")


def _tag_token(token):
    if token in QUESTION_WORDS:
        return "WH"
    if token.isdigit() or token in NUMBER_WORDS:
        return "CD"
    if token in PREPOSITIONS:
        return "IN"
    if token in CONJUNCTIONS:
        return "CC"
    if token in DETERMINERS:
        return "DT"
    if token in MODALS:
        return "MD"
    if token in NEGATIONS:
        return "NEG"
    if token in KNOWN_NOUNS:
        return "NN"
    if token in COMMON_ADJECTIVES or SUPERLATIVE_RE.match(token):
        return "JJ"
    if token in COMMON_VERBS:
        return "VB"
    if NOMINAL_RE.match(token):
        return "NN"
    if VERB_PREFIX_RE.match(token):
        if has_stemmer():
            stem = stem_token(token)
            if stem != token and len(stem) >= 3:
                return "VB"
        elif len(token) >= 7:
            return "VB"
    return "NN"


def simple_pos_tag(text):
    return [(t, _tag_token(t)) for t in TOKENIZER.tokenize((text or "").lower())]


GRAMMAR = r"""
    WH_PHRASE: {<WH><NN|VB|JJ>*}
    NOUN_PHRASE: {<NN><NN|JJ|CD>*}
    VERB_PHRASE: {<MD|NEG>*<VB><NN|JJ|IN>*}
    PREP_PHRASE: {<IN><NN>+}
"""
_PARSER = RegexpParser(GRAMMAR)


def shallow_parse(text):
    tagged = simple_pos_tag(text)
    tree = _PARSER.parse(tagged)
    return {
        "pos_tags": tagged,
        "chunks": [(subtree.label(), " ".join(word for word, _ in subtree.leaves()))
                   for subtree in tree.subtrees() if subtree.label() != "S"],
    }