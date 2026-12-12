"""Python sources with known metrics, shared by the tests."""

CLEAN = """\
def add(a, b):
    return a + b


class Greeter:
    def greet(self, name):
        return f"hi {name}"
"""

# nesting 5, cyclomatic 7: deep nesting (red at 6? no: 5 < 4*1.5) -> warn smell
NESTED = """\
def parse(rows):
    out = []
    for row in rows:
        if row:
            for cell in row:
                if cell:
                    while cell > 0:
                        cell -= 1
    return out
"""

# One more level and two more branches than NESTED: nesting 6 -> red deep nesting.
NESTED_WORSE = """\
def parse(rows):
    out = []
    for row in rows:
        if row:
            for cell in row:
                if cell:
                    while cell > 0:
                        if cell % 2:
                            cell -= 1
                        cell -= 1
    return out
"""

ELIF_CHAIN = """\
def grade(x):
    if x > 90:
        return "a"
    elif x > 80:
        return "b"
    elif x > 70:
        return "c"
    elif x > 60:
        return "d"
    else:
        return "f"
"""

BUMPY = """\
def bumpy(items):
    for i in items:
        if i:
            print(i)
    for j in items:
        if j:
            print(j)
"""

CONDITIONAL = """\
def check(a, b, c, d):
    if a and b and c or d:
        return 1
    return 0
"""

MANY_ARGS = """\
class Thing:
    def build(self, a, b, c, d, e, *, f):
        return a
"""


def big_function(name: str, lines: int) -> str:
    body = "\n".join(f"    x{i} = {i}" for i in range(lines))
    return f"def {name}():\n{body}\n    return 0\n"


def complex_function(name: str, branches: int) -> str:
    body = "\n".join(f"    if x == {i}:\n        return {i}" for i in range(branches))
    return f"def {name}(x):\n{body}\n    return -1\n"


def test_with_asserts(count: int) -> str:
    body = "\n".join(f"    assert {i} == {i}" for i in range(count))
    return f"def test_many():\n{body}\n"
