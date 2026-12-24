"""Bounded read-only analysis. Student source never becomes a callable here."""

import ast
import re
import symtable
from db import Invalid


def review(source):
    if (
        not isinstance(source, str)
        or not source.strip()
        or len(source) > 8000
        or "\0" in source
    ):
        raise Invalid()
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError, RecursionError, MemoryError) as error:
        return dict(
            valid=False,
            complexity=None,
            issues=[["Syntax error", getattr(error, "lineno", 1) or 1, ""]],
        )
    nodes = list(ast.walk(tree))
    if len(nodes) > 1600:
        raise Invalid()
    issues = []
    complexity = 1
    # Resolve reads in the correct lexical scope, including captured locals.
    try:
        root = symtable.symtable(source, "<practice>", "exec")
    except (SyntaxError, ValueError, RecursionError, MemoryError) as error:
        return dict(valid=False, complexity=None,
                    issues=[["Syntax error", getattr(error, "lineno", 1) or 1, ""]])
    scopes = {}
    tables = [root]
    while tables:
        table = tables.pop()
        scopes[(table.get_name(), table.get_lineno())] = table
        tables.extend(table.get_children())

    def unused(table, name):
        if table is None or name not in table.get_identifiers():
            return False
        symbol = table.lookup(name)
        return (symbol.is_local() and not symbol.is_referenced()
                and not any(name in child.get_identifiers() and child.lookup(name).is_free()
                            for child in table.get_children()))

    def warn(kind, node, name=""):
        issues.append([kind, node.lineno, name[:64]])

    branches = (ast.If, ast.For, ast.While, ast.AsyncFor, ast.ExceptHandler, ast.IfExp)
    pending = [(tree, 0, 0, root)]
    while pending:
        node, level, depth, scope = pending.pop()
        if depth > 80:
            raise Invalid()
        if isinstance(node, branches):
            level += 1
            complexity += 1
            if level == 4:
                warn("Reduce nesting with an early return", node)
        if isinstance(node, ast.BoolOp):
            complexity += len(node.values) - 1
        if isinstance(node, ast.comprehension):
            complexity += 1 + len(node.ifs)
        if isinstance(node, ast.Match):
            complexity += sum(
                not isinstance(c.pattern, ast.MatchAs) or c.guard is not None
                for c in node.cases
            )
        name = ""
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            name = node.name
            if not ast.get_docstring(node):
                warn("Add a function docstring", node, name)
        if isinstance(node, ast.arg):
            name = node.arg
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            name = node.id
            if unused(scope, name) and not name.startswith("_"):
                warn("Remove unused variable", node, name)
        if name and re.search("[A-Z]", name) and not (scope is root and isinstance(node, ast.Name) and name.isupper()):
            warn("Use snake_case", node, name)
        for child in ast.iter_child_nodes(node):
            inner, nesting = scope, level
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and child in node.body:
                inner = scopes.get((node.name, node.lineno))
                nesting = 0
            elif isinstance(node, ast.Lambda) and child is node.body:
                inner = scopes.get(("lambda", node.lineno))
            pending.append((child, nesting, depth + 1, inner))
    valid = any(isinstance(f, ast.FunctionDef) and f.name == "solve" for f in tree.body)
    if not valid:
        issues.append(["Define solve", 1, ""])
    return dict(
        valid=valid,
        complexity=complexity,
        issues=sorted(issues, key=lambda x: x[1])[:20],
    )
