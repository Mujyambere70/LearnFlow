"""Common word and AST n-gram comparison. Spans use original character offsets."""

import ast
import re
import math
from collections import Counter


def grams(tokens, n):
    size = min(len(tokens), max(1, n))
    if size:
        for i in range(len(tokens) - size + 1):
            yield tuple(tokens[i : i + size])


def vector(text, code=False, n=2):
    tokens = (
        [type(node).__name__ for node in ast.walk(ast.parse(text))]
        if code
        else re.findall(r"\w+", text.casefold())
    )
    return Counter(grams(tokens, n))


def cosine(a, b):
    def dot(x, y):
        return sum(v * y[k] for k, v in x.items())

    return dot(a, b) / math.sqrt(dot(a, a) * dot(b, b)) if a and b else 0.0


def similarity(left, right, code=False, n=2):
    return cosine(vector(left, code, n), vector(right, code, n))


def compare(draft, sources):
    """Reuse one draft vector. Count each overlapping three-word match only once."""
    words = list(re.finditer(r"\w+", draft))
    if not words:
        return [], [], 100
    n = min(len(words), 3)
    seq = list(grams([m[0].casefold() for m in words], n))
    counts = Counter(seq)
    matched = set()
    scores = []
    for label, text in sources:
        ref = vector(text, n=n)
        score = cosine(counts, ref)
        scores.append((label, round(100 * score, 1)))
        matched.update(counts.keys() & ref.keys())
    hits = set()
    for i, gram in enumerate(seq):
        if gram in matched:
            hits.update(range(i, i + n))
    parts = []
    mark = False
    start = 0
    for i, w in enumerate(words):
        if mark != (i in hits):
            end = w.start() if not mark else words[i - 1].end()
            parts.append((draft[start:end], mark))
            start = end
            mark = not mark
    parts.append((draft[start:], mark))
    return (
        sorted(scores, key=lambda r: -r[1]),
        parts,
        round(100 * (1 - len(hits) / len(words)), 1),
    )


def code_vectors(source):
    """Use identifier-independent tokens alongside syntax node sequences."""
    import io
    import keyword
    import tokenize

    tokens = []
    for item in tokenize.generate_tokens(io.StringIO(source).readline):
        if item.type in (tokenize.COMMENT, tokenize.NL, tokenize.ENDMARKER):
            continue
        if item.type == tokenize.NAME and not keyword.iskeyword(item.string):
            tokens.append("NAME")
        elif item.type in (tokenize.NEWLINE, tokenize.INDENT, tokenize.DEDENT):
            tokens.append(tokenize.tok_name[item.type])
        else:
            tokens.append(item.string)
    return vector(source, code=True, n=3), Counter(grams(tokens, 4))


def code_similarity(left, right):
    return sum(cosine(a, b) for a, b in zip(left, right)) / 2
