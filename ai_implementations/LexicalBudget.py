"""A feedback-partition strategy for the public Competition.py protocol."""

from pathlib import Path
from warnings import warn

import numpy as np

from WordleAI import LetterInformation, WordleAI


def _weights(words):
    # Independent lexical priors only. Every permitted word keeps a chance.
    source = Path("data/lexical_budget/general_english.tsv")
    if not source.exists():
        warn("Run python tools/prepare_lexical_budget.py for the full "
             "English prior. Using the repository's common-word fallback.")
        from WordleJudge import WordleJudge
        judge = WordleJudge()
        return np.array([judge.is_wordle_probability(w) *
                         (0.06 if w.endswith("s") and not w.endswith("ss") else 1.0)
                         for w in words])
    lexicon = {}
    for line in source.read_text(encoding="ascii").splitlines():
        word, zipf, headword = line.split()
        lexicon[word] = (float(zipf), int(headword))
    scores = []
    for word in words:
        zipf, headword = lexicon.get(word, (0.0, 0))
        common = 1.0 / (1.0 + np.exp((2.48 - zipf) / 0.32))
        # A dictionary root is a stronger signal than raw corpus frequency.
        # An absent dictionary entry may be a common name or inflected form.
        if headword:
            weight = 0.18 + 0.82 * common
        else:
            weight = 0.0012 + 0.075 * common
            if word.endswith("s"):
                weight *= 0.04
            elif word.endswith("ed"):
                weight *= 0.23
        scores.append(weight)
    return np.array(scores)


class LexicalBudget(WordleAI):
    """Minimize expected remaining guesses with a finite-horizon penalty."""

    _digits = {LetterInformation.NOT_PRESENT: 0,
               LetterInformation.PRESENT: 1, LetterInformation.CORRECT: 2}

    def __init__(self, words):
        super().__init__(words)
        self._idx = {w: i for i, w in enumerate(words)}
        self._weights = _weights(words)
        alphabet = np.arange(26, dtype=np.uint8)
        self._letters = np.frombuffer("".join(words).encode("ascii"),
                                      dtype=np.uint8).reshape(-1, 5) - 97
        # Match Competition.play: a present letter is tested by membership,
        # even for repeated letters. Exact position adds a second unit.
        matches = self._letters.T[:, None, :] == alphabet[None, :, None]
        member = matches.any(axis=0).astype(np.uint8)
        place = np.array([1, 3, 9, 27, 81], dtype=np.uint8)
        self._codes = (matches + member) * place[:, None, None]
        self._all = np.arange(len(words))
        self._states = {(): np.argsort(-self._weights, kind="stable")}
        self._decisions = {}

    def get_author(self):
        return "Yihao WANG"

    def _options(self, key):
        if key not in self._states:
            old = self._options(key[:-1])
            probe, value = key[-1]
            code = self._codes[np.arange(5), self._letters[probe]].sum(
                axis=0, dtype=np.uint8)
            self._states[key] = old[code[old] == value]
        return self._states[key]

    def _evaluate(self, active, probes, turn):
        # Group the possible targets by feedback from each legal probe.
        # Micro-batches cap memory independently of the vocabulary size.
        weights = self._weights[active]
        table = np.ascontiguousarray(self._codes[:, :, active])
        size = min(1024, max(48, 1200000 // len(active)))
        offsets = np.arange(size, dtype=np.int32)[:, None] * 243
        costs = np.empty(len(probes))
        for start in range(0, len(probes), size):
            batch = probes[start:start + size]
            count = len(batch)
            letters = self._letters[batch]
            matches = table[0, letters[:, 0]]
            for p in range(1, 5):
                matches += table[p, letters[:, p]]
            keys = (matches + offsets[:count]).ravel()
            repeated = np.tile(weights, count)
            masses = np.bincount(keys, weights=repeated, minlength=count * 243)
            peaks = np.zeros_like(masses)
            np.maximum.at(peaks, keys, repeated)
            # Ignore the solved branch. Every other branch needs one more
            # guess, and all but its most likely member need at least two.
            masses[242::243] = 0.0
            peaks[242::243] = 0.0
            if turn == 5:
                # After the fifth guess only one try remains. A miss costs
                # 10 rather than 6, hence four extra points on the tail.
                fee = 5 * masses - 4 * peaks
            else:
                fee = 2 * masses - peaks
                # Larger unresolved groups may require additional probes.
                # Use a smooth correction in effective, not raw, group size.
                nontrivial = masses > peaks
                ratio = masses[nontrivial] / peaks[nontrivial] - 1.0
                penalty = 0.32 * np.log1p((ratio / 10.0) ** 1.4)
                if turn == 4:
                    penalty *= 3.5
                fee[nontrivial] += masses[nontrivial] * penalty
            costs[start:start + count] = fee.reshape(count, -1).sum(axis=1)
        return costs

    def _choose(self, active, turn):
        if not len(active):
            raise ValueError("Feedback is inconsistent with all legal words")
        if len(active) <= 2 or turn == 6:
            return active[0]
        if len(active) <= 64:
            # A non-answer probe costs at least one further guess. If a
            # possible answer beats this, testing other probes is unnecessary.
            scores = self._evaluate(active, active, turn)
            best = scores.argmin()
            if scores[best] < self._weights[active].sum():
                return active[best]
        return self._evaluate(active, self._all, turn).argmin()

    def guess(self, guess_history):
        key = tuple((self._idx[word], sum(self._digits[d] * 3 ** p
                                           for p, d in enumerate(feedback)))
                    for word, feedback in guess_history)
        if key not in self._decisions:
            self._decisions[key] = self._choose(self._options(key), len(key) + 1)
        return self.words[self._decisions[key]]
