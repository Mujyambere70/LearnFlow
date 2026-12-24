"""Translate our internal qmark SQL templates. Values always go to the driver."""

import re
from functools import lru_cache

_DOLLAR = re.compile(r"\$(?:[a-zA-Z_]\w*)?\$")


@lru_cache(maxsize=512)
def postgres_sql(sql):
    # psycopg processes percent signs even inside SQL literals. Escape those
    # before emitting placeholders. Use ?? for the bare JSON existence operator.
    sql = sql.replace("%", "%%")
    out = []
    i = count = 0
    while i < len(sql):
        start = i
        c = sql[i]
        if sql.startswith("--", i):
            end = sql.find("\n", i)
            i = len(sql) if end < 0 else end
        elif sql.startswith("/*", i):
            depth = 1
            i += 2
            while depth and i < len(sql):
                if sql.startswith("/*", i):
                    depth += 1
                    i += 2
                elif sql.startswith("*/", i):
                    depth -= 1
                    i += 2
                else:
                    i += 1
            if depth:
                raise ValueError("Unclosed SQL comment")
        elif c in ("'", '"'):
            escape = (
                c == "'"
                and i > 0
                and sql[i - 1] in "Ee"
                and (i == 1 or not (sql[i - 2].isalnum() or sql[i - 2] == "_"))
            )
            i += 1
            while i < len(sql):
                if escape and sql[i] == "\\":
                    i += 2
                elif sql.startswith(c + c, i):
                    i += 2
                elif sql[i] == c:
                    i += 1
                    break
                else:
                    i += 1
            else:
                raise ValueError("Unclosed SQL quote")
        elif c == "$" and (match := _DOLLAR.match(sql, i)):
            tag = match.group()
            end = sql.find(tag, match.end())
            if end < 0:
                raise ValueError("Unclosed dollar quote")
            i = end + len(tag)
        elif sql.startswith("??", i):
            out.append("?")
            i += 2
            continue
        elif (
            c == "?"
            and not sql.startswith(("?|", "?&"), i)
            and not (i and sql[i - 1] == "@")
        ):
            out.append("%s")
            count += 1
            i += 1
            continue
        else:
            i += 1
        out.append(sql[start:i])
    return "".join(out), count
