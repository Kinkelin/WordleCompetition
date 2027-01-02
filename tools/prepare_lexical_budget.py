"""Prepare domain-independent English word statistics for LexicalBudget.

Run once at the repository root after installing msgpack. No benchmark inputs
are read. Both snapshots pre-date the competition. Source references:
https://github.com/rspeer/wordfreq
https://github.com/LibreOffice/dictionaries/tree/master/en
"""

import gzip
import hashlib
from pathlib import Path
from urllib.request import urlopen

import msgpack


SOURCES = (
    ("https://raw.githubusercontent.com/rspeer/wordfreq/"
     "ec48c0a1237f271b343fa4e38fb896c8da587804/wordfreq/data/large_en.msgpack.gz",
     "dffae8066b78dce0a6667cf5f58e567054f902674667090a7ac8a8a44628b05c"),
    ("https://raw.githubusercontent.com/LibreOffice/dictionaries/"
     "4fa94195b8136364dd40bf2b0366a0fe32058899/en/en_US.dic",
     "f0b1a234bd178bdd01875b2a392a9647f888b8fe879f79c52aae62c2759b3647"),
)


def download(url, expected):
    print("Reading", url)
    with urlopen(url, timeout=60) as response:
        data = response.read()
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError("Unexpected source version at " + url)
    return data


def prepare():
    buckets = msgpack.unpackb(gzip.decompress(download(*SOURCES[0])), raw=False)
    if buckets[0] != {"format": "cB", "version": 1}:
        raise ValueError("Unexpected wordfreq data format")
    frequencies = {word: 9.0 - i / 100.0
                   for i, words in enumerate(buckets[1:], 1)
                   for word in words if len(word) == 5}
    entries = download(*SOURCES[1]).decode("utf-8").splitlines()
    roots = {line.partition("/")[0] for line in entries}
    output = Path("data/lexical_budget/general_english.tsv")
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", encoding="ascii", newline="\n") as handle:
        for word in sorted(frequencies.keys() | roots):
            if len(word) == 5 and word.isascii() and word.isalpha() and word.islower():
                handle.write(f"{word}\t{frequencies.get(word, 0):.2f}\t{int(word in roots)}\n")
    print("Wrote", output)


if __name__ == "__main__":
    prepare()
