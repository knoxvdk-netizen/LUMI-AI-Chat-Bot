"""
Turns a piece of Wikipedia (a .parquet file) into plain reading text for Lumi.

    python corpus.py corpus/wiki_en.parquet [max_million_chars]

Writes corpus/en.txt: real paragraphs of text. train.py --corpus corpus/en.txt mixes
it into the training, so Lumi learns what the language sounds like.

Get a file from https://huggingface.co/datasets/wikimedia/wikipedia (license CC BY-SA),
for example 20231101.en/train-00000-of-00041.parquet. Needs: pip install pyarrow

Cleaning: only real paragraphs (no headings, lists or categories), no tiny
stub articles, and only characters Lumi knows.
"""
import re
import sys
import unicodedata

import pyarrow.parquet as pq

ALLOWED = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
              " .,;:!?'\"-()%/&+=\n")
REPLACE = {"’": "'", "‘": "'", "“": '"', "”": '"', "–": "-", "—": "-", "…": "...",
           " ": " ", "×": "x", "°": " degrees"}


def clean(text):
    text = unicodedata.normalize("NFC", text)
    for a, b in REPLACE.items():
        text = text.replace(a, b)
    return text


def ok(par):
    return all(c in ALLOWED for c in par)


def main(path, max_chars):
    t = pq.read_table(path, columns=["text"])
    out, n_art, total = [], 0, 0
    for text in t.column("text").to_pylist():
        if len(text) < 1200:  # too short: usually stub articles about a beetle or a village
            continue
        pars = []
        for p in clean(text).split("\n"):
            p = re.sub(r"\s+", " ", p).strip()
            # a real paragraph: long enough, ends like a sentence, only known characters
            if len(p) >= 150 and p.endswith((".", "!", "?")) and ok(p):
                pars.append(p)
        if not pars:
            continue
        block = "\n".join(pars)
        out.append(block)
        n_art += 1
        total += len(block) + 2
        if total >= max_chars:
            break
    corpus = "\n\n".join(out)
    with open("corpus/en.txt", "w", encoding="utf-8") as f:
        f.write(corpus)
    print(f"{n_art:,} articles, {len(corpus) / 1e6:.1f} million characters -> corpus/en.txt")


if __name__ == "__main__":
    main(sys.argv[1], float(sys.argv[2]) * 1e6 if len(sys.argv) > 2 else 60e6)
