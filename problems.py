"""Original function exercises. Tests and expected values are public learning material."""

from python_track import LABS

PROBLEMS = {}
LEVELS = ("Beginner", "Intermediate", "Challenge")


def problem(slug, title, arg, task, first, second, *examples):
    level = LEVELS[len(PROBLEMS) // 8]
    PROBLEMS[slug] = dict(
        slug=slug,
        mode="function",
        title=title,
        level=level,
        task=task,
        starter=f"def solve({arg}):\n    pass\n",
        hints=[first, second],
        tests=[[[value], expected] for value, expected in examples],
        xp={"Beginner": 10, "Intermediate": 20, "Challenge": 30}[level],
        revision=1,
    )


problem(
    "hello",
    "Hello, student",
    "name",
    "Trim the name and return a greeting. Use friend for a blank name.",
    "Remove surrounding whitespace.",
    "Use or to choose a fallback.",
    (" Ada ", "Hello, Ada!"),
    ("", "Hello, friend!"),
    ("Анна", "Hello, Анна!"),
    ("  ", "Hello, friend!"),
)
problem(
    "crowsnest",
    "Crowsnest",
    "item",
    "Return a or an followed by the item. Choose an for an initial English vowel, ignoring case. Items are nonempty.",
    "Inspect the first character.",
    "Test membership in aeiou after lowercasing.",
    ("owl", "an owl"),
    ("ship", "a ship"),
    ("Apple", "an Apple"),
    ("yacht", "a yacht"),
)
problem(
    "picnic",
    "Picnic",
    "items",
    "Join the items with commas and a space. Put and before the last item without a final comma. An empty list gives an empty string.",
    "Treat lists of length zero or one separately.",
    "Join all but the last item using a slice.",
    (["tea", "cake"], "tea and cake"),
    (["a", "b", "c"], "a, b and c"),
    ([], ""),
    (["rice"], "rice"),
)
problem(
    "jump",
    "Jump the Five",
    "text",
    "Replace each digit in 1234567890 with the matching digit in 9876043215. Keep all other characters.",
    "Make a character mapping.",
    "Try str.maketrans and translate.",
    ("123", "987"),
    ("50", "05"),
    ("Room 86!", "Room 24!"),
    ("", ""),
)
problem(
    "howler",
    "Howler",
    "text",
    "Return uppercase text, keeping whitespace and punctuation.",
    "Use a string method.",
    "The upper method returns a new string.",
    ("Hi!", "HI!"),
    ("наука", "НАУКА"),
    (" a b ", " A B "),
    ("", ""),
)
problem(
    "count",
    "Word counter",
    "text",
    "Count whitespace-separated words.",
    "A blank line has no words.",
    "Call split without a separator.",
    ("a b", 2),
    ("", 0),
    ("  red\nblue  green", 3),
    ("can’t", 1),
)
problem(
    "apples",
    "Apples and Bananas",
    "text",
    "Replace each English vowel with i or I, keeping its case.",
    "Check each character separately.",
    "Choose I for upper-case vowels.",
    ("apple", "ippli"),
    ("BANANA", "BININI"),
    ("A day", "I diy"),
    ("sky", "sky"),
)
problem(
    "minutes",
    "Study minutes",
    "minutes",
    "Return total minutes for a list of study sessions.",
    "Start at zero.",
    "The sum function accepts a list.",
    ([25, 30, 45], 100),
    ([], 0),
    ([0, 5], 5),
    ([120], 120),
)
problem(
    "gashlycrumb",
    "Gashlycrumb",
    "words",
    "Return a dictionary from lowercase first letter to the first nonempty word with that initial. Preserve each original word.",
    "Skip empty words.",
    "Use setdefault to preserve earlier entries.",
    (["Ada", "ant", "Book"], {"a": "Ada", "b": "Book"}),
    ([], {}),
    (["", "Яна"], {"я": "Яна"}),
    (["Sun", "Sea"], {"s": "Sun"}),
)
problem(
    "telephone",
    "Telephone",
    "text",
    "Return the text with adjacent repeated characters collapsed. Case matters.",
    "Remember the previous character.",
    "Append only when the last output character differs.",
    ("book", "bok"),
    ("Aaa", "Aa"),
    ("", ""),
    ("abbaaa", "aba"),
)
problem(
    "bottles",
    "Bottles",
    "n",
    "Return a list of lines counting down from n to 1. Use bottle for one and bottles otherwise.",
    "Use a descending range.",
    "Add s only for counts above one.",
    (2, ["2 bottles", "1 bottle"]),
    (0, []),
    (1, ["1 bottle"]),
    (3, ["3 bottles", "2 bottles", "1 bottle"]),
)
problem(
    "ransom",
    "Letter supply",
    "pair",
    "Given [supply, target], return whether the target can be formed using each supply character at most once. Case matters.",
    "Count characters, including repeats.",
    "Compare two collections.Counter objects.",
    (["cat", "act"], True),
    (["ab", "aa"], False),
    (["", ""], True),
    (["Ada", "ada"], False),
)
problem(
    "rhyme",
    "Rhyme groups",
    "words",
    "Group words by their last two lowercase characters. Keep input order and original spelling in each list.",
    "Use negative slicing.",
    "Set a missing key to an empty list.",
    (["Cat", "bat"], {"at": ["Cat", "bat"]}),
    ([], {}),
    (["I"], {"i": ["I"]}),
    (["red", "BED", "on"], {"ed": ["red", "BED"], "on": ["on"]}),
)
problem(
    "shuffle",
    "Inside out",
    "word",
    "Reverse the inner characters while leaving the first and last in place.",
    "Short words stay unchanged.",
    "Reverse the slice from index 1 up to the final character.",
    ("study", "sduty"),
    ("a", "a"),
    ("", ""),
    ("paper", "pepar"),
)
problem(
    "score",
    "Letter points",
    "text",
    "Sum positions of English letters, A=1 through Z=26. Ignore case and non-ASCII letters.",
    "Filter to the ASCII alphabet.",
    "Subtract the character code just before a.",
    ("ABC", 6),
    ("Zoo!", 56),
    ("Я1", 0),
    ("a z", 27),
)
problem(
    "median",
    "Median",
    "values",
    "Return the median of a nonempty integer list as a float, including odd lengths.",
    "Sort before indexing.",
    "Average the elements at (n-1)//2 and n//2.",
    ([4, 1, 2], 2.0),
    ([8, 3], 5.5),
    ([-1], -1.0),
    ([5, 2, 7, 3], 4.0),
)
problem(
    "streak",
    "Study streak",
    "days",
    "Return the longest run of consecutive integer day numbers. Ignore repeated days and input order.",
    "Consider the sorted distinct days.",
    "Track current and best lengths separately.",
    ([3, 1, 2, 2], 3),
    ([], 0),
    ([9, 2, 5], 1),
    ([5, 6, 9, 10, 11], 3),
)
problem(
    "brackets",
    "Balanced brackets",
    "text",
    "Check nesting of (), [] and {}. Ignore other characters.",
    "Keep a stack of open brackets.",
    "A closing bracket must match the most recent opening bracket.",
    ("([x])", True),
    ("([)]", False),
    ("x]", False),
    ("{a", False),
    ("", True),
)
problem(
    "grid",
    "Three in a row",
    "rows",
    "Given three strings of three X, O or . characters, return the winning symbol or . for no winner. At most one winner exists.",
    "Collect rows, columns and both diagonals.",
    "Check for three equal symbols other than a dot.",
    (["XXX", "O..", "..O"], "X"),
    (["X.O", ".O.", "O.X"], "O"),
    ([".X.", ".X.", "OXO"], "X"),
    (["XOO", "OXX", "XXO"], "."),
    (["O..", ".O.", "X.O"], "O"),
)
problem(
    "encode",
    "Run lengths",
    "text",
    "Return consecutive runs as [character, count] pairs in a list.",
    "Do not merge separated occurrences.",
    "Extend the last pair if its character matches.",
    ("aab", [["a", 2], ["b", 1]]),
    ("", []),
    ("aba", [["a", 1], ["b", 1], ["a", 1]]),
    ("111", [["1", 3]]),
)
problem(
    "transpose",
    "Transpose",
    "matrix",
    "Transpose a rectangular list of rows. Return lists, not tuples. Empty input returns an empty list.",
    "Each column becomes a row.",
    "Try zip with argument unpacking.",
    ([[1, 2], [3, 4]], [[1, 3], [2, 4]]),
    ([], []),
    ([[1, 2, 3]], [[1], [2], [3]]),
    ([[1], [4]], [[1, 4]]),
)
problem(
    "ranges",
    "Merge intervals",
    "intervals",
    "Merge overlapping closed intervals including shared endpoints. Return sorted pairs.",
    "Sort by the first value.",
    "Update the last end with the larger endpoint when intervals overlap.",
    ([[2, 5], [1, 3]], [[1, 5]]),
    ([], []),
    ([[1, 2], [2, 3], [5, 6]], [[1, 3], [5, 6]]),
    ([[0, 8], [2, 3]], [[0, 8]]),
)
problem(
    "unique",
    "Distinct window",
    "text",
    "Return the length of the longest substring with no repeated characters.",
    "Track the left edge of a sliding window.",
    "Move the edge past the last occurrence, never backwards.",
    ("abba", 2),
    ("", 0),
    ("aaaa", 1),
    ("abcad", 4),
)
problem(
    "coins",
    "Fewest coins",
    "amount",
    "For a nonnegative amount up to 1000, return the minimum number of coins using values 1, 3 and 4.",
    "Greedy choices fail for six.",
    "Build the minimum for each amount from smaller totals.",
    (6, 2),
    (0, 0),
    (7, 2),
    (10, 3),
    (2, 2),
)


def console_problem(slug, title, level, task, hints, cases):
    PROBLEMS[slug] = dict(
        slug=slug, title=title, level=level, mode="stdio",
        task=task + " Define solve() with no arguments. Use input() and print(). "
        "Include the last newline. Do not print a prompt.",
        starter="def solve():\n    pass\n", hints=hints,
        tests=[[[stdin], stdout] for stdin, stdout in cases],
        xp=dict(Beginner=10, Intermediate=20, Challenge=30)[level],
        revision=1,
    )


console_problem(
    "roll-call", "Roll call", "Beginner",
    "Read a first name and a family name on separate lines. Strip their edges. "
    "Print the family name followed by a comma, a space and the first name.",
    ["Read both lines before printing.", "Use strip() on each name and an f-string."],
    [("Ada\nLovelace\n", "Lovelace, Ada\n"), (" Jean \n Martin \n", "Martin, Jean\n"),
     ("Иван\nПетров\n", "Петров, Иван\n"), ("Mei\nLi\n", "Li, Mei\n")],
)
console_problem(
    "running-balance", "Running balance", "Intermediate",
    "Read an integer count, then that many signed integers on separate lines. "
    "Print the running sum after each change. For zero changes print nothing.",
    ["Start the balance at zero.", "Convert each line with int() inside a loop."],
    [("3\n5\n-2\n4\n", "5\n3\n7\n"), ("0\n", ""),
     ("2\n-4\n4\n", "-4\n0\n"), ("1\n0\n", "0\n")],
)
console_problem(
    "word-podium", "Word podium", "Challenge",
    "Read one line. Count whitespace-separated words after lowercasing them. "
    "Print up to three distinct words, one per line with a space and its count. "
    "Sort by descending count, then ascending word. A blank line produces no output.",
    ["Build a frequency dictionary.", "Sort words by the pair (-counts[word], word)."],
    [("Red blue red green\n", "red 2\nblue 1\ngreen 1\n"), ("\n", ""),
     ("z y x w\n", "w 1\nx 1\ny 1\n"), ("A a A\n", "a 3\n")],
)

PROBLEMS.update(LABS)
