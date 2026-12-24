"""Both future tools use the same normalized n-gram comparison."""

import ast
import re
import math
from collections import Counter


def similarity(left, right, code=False, n=2):
    def vector(text):
        tokens = (
            [type(node).__name__ for node in ast.walk(ast.parse(text))]
            if code
            else re.findall(r"\w+", text.casefold())
        )
        size = min(len(tokens), max(1, n))
        return (
            Counter(tuple(tokens[i : i + size]) for i in range(len(tokens) - size + 1))
            if size
            else Counter()
        )

    a, b = vector(left), vector(right)

    def dot(x, y):
        return sum(v * y[k] for k, v in x.items())

    return dot(a, b) / math.sqrt(dot(a, a) * dot(b, b)) if a and b else 0.0
