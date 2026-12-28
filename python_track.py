"""Original LearnFlow Python 3 sequence. Each block contains a guided trace,
an assessment and a separate, public, single-argument practice contract."""
import json
from uuid import NAMESPACE_URL, uuid5

EDITION = "python-studio-1"
COURSES = [
    ("Python 1: Foundations", "Begin here. Write your first Python 3 script, trace decisions and loops, then build a checkout calculator and a grade tracker.",
     ["First programs", "Control flow and text", "Data structures and functions", "Build and assess"]),
    ("Python 2: Practical applications", "For learners comfortable with loops and functions. Turn records into reliable programs with files, classes and tests. Build a sales importer and a library.",
     ["Function design", "Inputs and persistence", "Objects and tests", "Build and assess"]),
    ("Python 3: Advanced engineering and data", "For learners who can write classes and tests. Build streaming pipelines, reason about cost and concurrency, query data and produce a report.",
     ["Python protocols", "Algorithms and reliability", "Data systems", "Build and assess"]),
]


def identity(name):
    return uuid5(NAMESPACE_URL, EDITION + "/" + name).hex


def parse(number, block):
    title, concept, code, output, trace, check, choice, task, hints, cases, extend, *exam = block.splitlines()
    question, answer = check.split("|")
    slug = f"py{number}-{len(TRACK[number])+1:02}"
    code = code.replace("§", "\n")
    project = title.startswith("Project")
    notes = f"""### The idea

{concept}

### Predict the output

Read this Python 3 example from top to bottom. Write down the result before you run it.

```python
{code}
```

### Trace the result

```text
{output}
```

{trace}

### {"Project brief" if project else "Practice"}

{task}

### {"Deliverables" if project else "Take it further"}

{extend}"""
    if project:
        notes += """

### Self-review out of 10

- 4 points for the core function passing all four examples in PyJudge.
- 2 for two extra boundary tests with expected results.
- 2 for separating input and output from the calculation.
- 2 for a README with a sample run and one design tradeoff.

Keep your full project locally. LearnFlow records the practice result and the quiz separately. The extended project is self-assessed."""
    if not exam:
        notes += "\n\nReturn your result from `solve(value)` in the coding panel. Run all cases and submit a passing attempt before the quiz."
        level = ["Beginner", "Intermediate", "Challenge"][number-1]
        LABS[slug] = dict(slug=slug, title=title, mode="function", level=level, task=task,
                          starter="def solve(value):\n    pass\n", hints=hints.split("|"),
                          tests=[[[x], y] for x, y in json.loads(cases)], xp=number*10, revision=1)
    quiz = "\n".join((["!final"] if exam else []) + [choice] + exam)
    TRACK[number].append(dict(slug=slug, title=title, notes=notes, question=question, answer=answer,
                              quiz=quiz, lab="" if exam else "code:" + slug, code=code, output=output,
                              narration=[concept, trace, task]))


TRACK = {1: [], 2: [], 3: []}
LABS = {}
FOUNDATIONS = r"""Your first Python script
Open a Python shell for one quick expression. Save several instructions in a file ending in dot py to run them together. A name refers to a value, and print displays that value.
name = "Mina"§greeting = "Hi " + name§print(greeting)
Hi Mina
Python joins the two strings before assigning the greeting. The space inside the quotes keeps the words apart. In a notebook, restart and run all cells to catch missing assignments.
What does print(2 + 3) display?|5
Which expression produces text?|str(5)|int("5")|5 + 0
Return a name badge by putting the supplied text between square brackets. Keep every space.
Start with a string containing the left bracket.|Join three strings with plus.
[["Mo","[Mo]"],["","[]"],[" A ","[ A ]"],["李","[李]"]]
Save the example as hello.py and run `python hello.py` from its folder. Change the name and run it again. The browser exercises need no local installation.

Input and conversion
Input returns text even if the user types digits. Decide which values are quantities and which are labels. Keep leading zeros on an identifier, but convert a count before adding to it.
raw = "007"§count = int(raw)§print(raw, count + 1)
007 8
The original text still has three characters. Converting it creates the integer seven. Adding one gives eight. A decimal string such as three point five needs a different conversion.
What is int("04") * 3?|12
Which type does input() return?|str|float|int
Convert a string containing whole minutes into seconds. Return an integer.
Use int on the text first.|A minute contains sixty seconds.
[["2",120],["00",0],[" 5 ",300],["12",720]]
Replace raw with `input("Count? ")` in your local file. Try a blank line and record the exception name.

Arithmetic and precedence
Divide a group into full teams and leftover players. Floor division counts the full teams for positive numbers. The remainder tells us how many people still need places.
players = 23§size = 5§print(players // size, players % size)
4 3
Four teams use twenty places. Three people remain. Multiplication and division bind more tightly than addition. Use parentheses whenever the grouping changes the meaning.
What is 2 + 3 ** 2?|11
Which operator gives the remainder?|%|//|**
Split nonnegative seconds into a list of whole minutes and remaining seconds.
The two parts should reconstruct the input.|Use divmod and convert its result to a list.
[[0,[0,0]],[59,[0,59]],[60,[1,0]],[185,[3,5]]]
Predict `-7 // 3` and `-7 % 3`. Check that quotient times divisor plus remainder still gives the input.

Conditions and boundaries
A comparison produces a Boolean. A chain of branches runs the first matching block. Check the highest score first so a lower threshold cannot hide a distinction.
score = 80§if score >= 80:§    print("gold")§elif score >= 50:§    print("pass")§else:§    print("retry")
gold
Eighty is included because the first comparison allows equality. Indent each branch consistently. With independent if statements both conditions could print a message.
What Boolean is 4 < 6 and 9 < 2?|False
Which comparison includes zero and excludes ten?|0 <= x < 10|0 < x <= 10|0 < x < 10
Classify a temperature as ice at zero or below, steam at a hundred or above, and water otherwise. Use lowercase text.
Check the two boundaries separately.|Return early from each outer case.
[[-4,"ice"],[0,"ice"],[99,"water"],[100,"steam"]]
Test one number below, at and above each boundary. Explain when `and` skips its second expression.

Counting with for and range
Use a for loop when you can describe the items in advance. Start a running total once, before the loop. Each iteration updates that total using one new item.
total = 0§for n in range(2, 8, 2):§    total += n§print(total)
12
The step is two. The loop visits two, four and six. Eight is the stopping boundary and stays out. Moving the initialization inside the loop would erase earlier work.
How many values are in range(1, 5)?|4
Which range counts down from three through one?|range(3, 0, -1)|range(3, 1)|range(0, 3)
Return the sum of the odd positive integers up to and including the supplied nonnegative limit.
Begin at one and step by two.|Set the stop to one more than the limit.
[[0,0],[1,1],[4,4],[7,16]]
Make a trace table showing the loop variable and total after every iteration for a limit of nine.

Stopping a loop
A while loop checks a condition before each step. Identify what changes to make the loop stop. Use break to end a search early and continue to skip an unwanted item.
fuel = 7§trips = 0§while fuel >= 3:§    fuel -= 3§    trips += 1§print(trips, fuel)
2 1
The fuel falls to four and then one. A third trip would cost more than we have. If a continue statement skips the update, the condition could stay true forever.
How many times does while False run its body?|0
Which statement ends the nearest loop?|break|continue|pass
Sum the readings before the first negative number. Ignore all later readings. Return zero for an empty list.
Scan from left to right.|Break before adding a negative reading.
[[[],0],[[-1,4],0],[[0,2,3],5],[[3,4,-2,7],7]]
Rewrite your solution using a while loop and an index. Check the index before reading the item.

Slices and formatted strings
Strings are immutable sequences. The first index is zero. A slice includes the start and leaves out the stop. Negative indexes count from the right.
tag = "lab-008"§part = tag[-3:]§print(f"{part}: {int(part):02d}")
008: 08
The slice keeps the final three characters. Converting to an integer removes the zeros. The format specification adds padding to a minimum width of two for display.
What is the length of "python"[1:4]?|3
What reverses a string s?|s[::-1]|s[-1]|s[1:]
Return a code made of the first three characters in uppercase, a hyphen and the length of the original text.
A short slice is safe even on empty text.|Use upper and len inside a formatted string.
[["apple","APP-5"],["IT","IT-2"],["","-0"],["north","NOR-5"]]
Compare `tag[-1]` and `tag[-1:]` on an empty string. Explain why only one raises an exception.

Lists, tuples and aliases
A list can change after creation. Assigning a second name to a list shares the same object. Make a shallow copy when you want independent outer containers.
a = [2, 4]§b = a.copy()§b.append(6)§pair = (len(a), len(b))§print(pair)
(2, 3)
The original list still has two items. The tuple keeps both lengths in order. A shallow copy still shares any nested lists, so changing a row may affect both copies.
What is the last value of [3, 8, 2]?|2
Which makes a one element tuple?|(7,)|(7)|[7]
Rotate a list left by one place. Move the first item to the end and return a new list.
Take the tail starting at index one.|Add the first one-item slice to the tail.
[[[],[]],[[3],[3]],[[1,2,3],[2,3,1]],[["a","b"],["b","a"]]]
Create two nested lists with `rows = [[0]] * 2`. Change one cell and explain the result. Rebuild them with independent rows.

Sets and membership
A set stores distinct hashable values. It is useful for answering membership questions and comparing collections. Sort a result if your reader needs a predictable order.
a = {"red", "blue"}§b = {"blue", "gold"}§print(sorted(a & b))
['blue']
Intersection keeps only the shared colour. Repeating blue would make no difference. Empty braces make a dictionary, so call set with no arguments for an empty set.
How many elements are in set("level")?|3
Which expression keeps members of a missing from b?|a - b|a & b|a == b
Return the sorted list of distinct lowercase words in a space separated string. Preserve punctuation.
Lowercase the entire string and split on whitespace.|Apply set before sorted.
[["Tea tea",["tea"]],["B a b",["a","b"]],["",[]],["Hi! hi",["hi","hi!"]]]
Compare membership in a list and a set for a class register with duplicate student names.

Dictionaries and frequency
Use a dictionary to associate each key with a value. A counter needs a starting value for a key it has never seen. The get method lets us supply one.
counts = {}§for key in "aba":§    counts[key] = counts.get(key, 0) + 1§print(counts["a"])
2
The first letter starts at zero and rises to one. The second occurrence reads one and stores two. Direct indexing of a missing key would raise a key error.
What does an empty dictionary return for get("x", 9)?|9
Which can be a dictionary key?|a string|a list|a set
Count each digit in the string. Return ten counts in order from zero through nine.
Use the digit text as a key.|Look up each digit with a default of zero.
[["",[0,0,0,0,0,0,0,0,0,0]],["001",[2,1,0,0,0,0,0,0,0,0]],["9",[0,0,0,0,0,0,0,0,0,1]],["575",[0,0,0,0,0,2,0,1,0,0]]]
Use the same pattern to count words. Sort the pairs by word and print one row per line.

Functions and return values
A function separates a calculation from its display. Parameters name the inputs. A return statement sends a result back to the caller and ends this call.
def cost(n, price=3):§    return n * price§§print(cost(2), cost(2, price=5))
6 10
The first call uses the default price of three. The second overrides it with five. Printing inside the function without returning a result would leave the caller with None.
What does cost(4) return in this example?|12
Which punctuation ends a function header?|colon|comma|period
Return the area of a rectangle from a list containing width and height. Write a helper function for multiplication.
Unpack the list into two names.|Return the helper result from solve.
[[[3,4],12],[[0,7],0],[[2,2],4],[[11,5],55]]
Give the helper a short docstring. Add a keyword argument to switch from area to perimeter.

Debugging a boundary error
Start with the smallest input that fails. Read the last line of the traceback for the exception type. Trace the values that led to that line before changing anything.
items = [5, 9]§i = len(items) - 1§print(i, items[i])
1 9
A list of length two ends at index one. Using the length as an index would step outside the list. An empty list needs its own case even if we use a negative index.
Name the exception raised by [1][2].|IndexError
Which comparison checks value equality?|==|=|is
Return the last number from a list or zero when it is empty.
An empty list is false in a condition.|Use index minus one only after checking.
[[[],0],[[5],5],[[3,-1],-1],[[0,2,0],0]]
In a local debugger set a breakpoint before indexing. Inspect the length and the index. Add a regression test for an empty list.

Project 1: Checkout calculator
Build a small checkout in integer cents. Separate the line total, the discount rule and the final receipt. Integer amounts avoid the rounding surprises of adding binary fractions as money.
prices = [350, 750]§subtotal = sum(prices)§discount = subtotal // 10§print(subtotal - discount)
990
This basket qualifies for a discount. Its subtotal is eleven hundred cents and the saving is one hundred and ten. Always test the exact threshold as well as a basket just below it.
How many cents are saved on 1500 cents at ten percent?|150
Where should display formatting happen?|when printing the receipt|before summing prices|inside the input list
Given a list of prices in cents, return the subtotal, saving and amount due as a list. Save ten percent rounded down only from a subtotal of one thousand cents.
Sum first and apply the threshold once.|Use integer floor division by ten.
[[[],[0,0,0]],[[999],[999,0,999]],[[600,400],[1000,100,900]],[[1501,8],[1509,150,1359]]]
Create a local checkout.py file. Accept one price per line until a blank line, reject negative prices and print an itemized receipt in currency units with two decimal places. Include a sample receipt.

Project 2: Grade tracker
A class summary needs a clear rule for missing data. Keep a count, a total and a pass count. Calculate an average only when the count is positive.
grades = [40, 60, 80]§passed = 0§for mark in grades:§    if mark >= 60:§        passed += 1§print(passed, sum(grades) // len(grades))
2 60
Two marks reach sixty and the total is one hundred and eighty. Dividing by three gives sixty. Floor division drops any fractional part, so state that choice in your report.
What is the floor average of 50 and 55?|52
Which check prevents division by zero here?|len(grades) > 0|max(grades) > 0|sum(grades) >= 0
Return the number of marks at least sixty and the floor average as a list. For no marks return two zeros.
First handle the empty case.|Count a passing mark once even if it equals sixty.
[[[],[0,0]],[[60],[1,60]],[[40,99],[1,69]],[[0,59,61],[1,40]]]
Create a gradebook with one list per subject. Validate marks from zero to one hundred, show a subject summary and print which subjects need revision. Include an empty subject and one with a zero mark.

Final exam: Foundations
Work without running the examples on your first attempt. Track the type of each value, list the items visited by a loop and mark every branch that runs.
s = 0§for x in [1, 2, 4]:§    if x % 2 == 0:§        s += x§print(s)
6
The condition ignores one and accepts two and four. The running total ends at six. Try to explain each change using a sentence before answering the exam.
What is sum(range(2, 10, 3))?|15
Which value is a string?|"42"|42|4.2
Complete the previous lessons first. Answer the written trace and at least eight of the ten multiple choice questions.
-
-
Check your mistakes against the relevant worked examples and retry with a fresh trace.
What does 17 // 5 produce?|3|2|3.4
What is bool([])?|False|True|None
What is "wind"[1:3]?|in|ind|wi
Which method adds one list item at the end?|append|remove|index
What is len({1, 1, 2})?|2|3|1
Which statement skips to the next iteration?|continue|break|return
What does a function with no explicit return produce on normal completion?|None|0|False
Which structure maps names to scores?|dict|set|str
What is 8 % 3 * 2?|4|2|1"""

APPLICATIONS = r"""Comprehensions and sorting
A comprehension describes how to build a new collection. Read the iteration and filter before the expression at the front. A sorting key tells Python which property to compare.
words = ["ink", "a", "to"]§kept = [w for w in words if len(w) > 1]§print(sorted(kept, key=len))
['to', 'ink']
The filter removes the one letter word. Sorting compares lengths and leaves the original list alone. Equal keys retain their original order because Python sorting is stable.
How many items are in [x for x in range(6) if x % 2]?|3
What does list.sort() return?|None|a new list|a tuple
Keep nonempty words from a list and return them sorted by length, then alphabetically within ties.
Use a comprehension to discard empty strings.|Use a lambda returning a pair of length and word.
[[[],[]],[["b","a",""],["a","b"]],[["bbb","aa","cc"],["aa","cc","bbb"]],[["A","a","A"],["A","A","a"]]]
Write a dictionary comprehension mapping each distinct word to its length. Compare it with the list when two identical words occur.

Scope and flexible arguments
Python looks up names in local, enclosing, global and built in scopes. A function can collect extra positional arguments into a tuple and named arguments into a dictionary.
def charge(*fees, **options):§    tax = options.get("tax", 0)§    return sum(fees) + tax§print(charge(4, 5, tax=2))
11
The tuple contains four and five. The tax arrives separately by name. Default values are evaluated when a function is defined, so create a fresh list inside each call if needed.
How many values are in fees for charge(1, 2, tax=4)?|2
Which keyword rebinds an enclosing function variable?|nonlocal|global|yield
Return the sum of all fees except the first one, which represents a discount to subtract. An empty list costs zero. Negative results are allowed.
Handle the empty list before unpacking.|Unpack discount and the remaining fees with a star.
[[[],0],[[3],-3],[[2,4,8],10],[[0,5],5]]
Build a helper with a keyword only discount and call it with unpacked fees. Demonstrate two independent calls with an optional history list.

Recursion and the call stack
A recursive function needs a base case and a smaller problem. Each call waits for the next answer. Draw the calls going down, then calculate the return values on the way back.
def fact(n):§    if n == 0:§        return 1§    return n * fact(n - 1)§print(fact(4))
24
Four waits for three, and the chain reaches zero. The base case returns one. Multiplying back up gives twenty four. For long chains an iterative loop avoids the recursion limit.
How many calls including the base case does fact(3) make?|4
What breaks this recursive rule for negative n?|it moves away from zero|it returns zero immediately|multiplication is invalid
Recursively sum the digits of a nonnegative integer. Return zero for zero.
Stop when there is a single digit.|Add the last digit to the result for the integer divided by ten with floor division.
[[0,0],[7,7],[102,3],[9999,36]]
Trace the calls for 502. Rewrite with a loop and compare memory use. Add a guard for negative input to the local version.

Modules and command lines
A module is a file of Python definitions and statements. Import a module once and reuse its functions. Keep command line work behind a main guard to avoid prompts during imports.
from pathlib import Path§def label(path):§    return Path(path).stem§if __name__ == "__main__":§    print(label("data/log.csv"))
log
Running the file directly executes the guarded block. Importing the module only defines the helper here. The stem removes the last suffix and keeps the rest of the filename.
Which special name holds the module name?|__name__
Which command creates an isolated environment?|python -m venv .venv|python -m pip list|python -V
Given a slash separated file path, return the last filename without its final extension. Keep earlier dots.
Use a path object even if the file does not exist.|Import PurePosixPath from pathlib and read its stem.
[["a/b.csv","b"],["report.v2.pdf","report.v2"],["plain","plain"],[".env",".env"]]
Save this as labels.py. Pass a filename using `sys.argv[1]`, print usage when missing and try importing the module from a second script. Activate your environment before installing optional packages.

Handling bad input
Catch the specific exception you can handle. Keep the protected block small so bugs elsewhere stay visible. A successful conversion can still produce a number outside the allowed range.
def read(text):§    try:§        return int(text)§    except ValueError:§        return None§print(read("4.2"))
None
An integer parser rejects the decimal point. The handler returns a marker for missing input. Returning zero instead would mix invalid text with a genuine score of zero.
Which exception is raised by int("abc")?|ValueError
Which block runs after normal completion or an exception in a try statement?|finally|else|elif
Read integer marks from a list of strings. Keep valid values from zero to one hundred inclusive in original order.
Convert one item per try block.|Skip ValueError and check the range after conversion.
[[[],[]],[["0","100","101"],[0,100]],[["-5","8","?"],[8]],[[" 9 ","4.0"],[9]]]
Report rejected row numbers using enumerate starting at one. Use raise to reject an invalid configured minimum before processing the file.

Text files and streams
A file object is a stream. Read one line at a time when the input might be large. A with block closes the stream even if a calculation raises an exception.
from io import StringIO§with StringIO("red\nblue\n") as f:§    sizes = [len(s.strip()) for s in f]§print(sizes)
[3, 4]
This in memory file has two lines. Stripping whitespace removes the line endings before counting letters. On disk, specify the text encoding so other machines can read the same file.
Which method reads one line?|readline
Which open mode appends text without truncating the file?|a|w|r
Given multiline text, trim each line and return a list of nonblank lines that do not start with a hash after trimming.
Split the text with splitlines.|Check startswith after stripping whitespace.
[["",[]],[" x \n y ",["x","y"]],[" # no\nOK",["OK"]],["a#b\r\n\n",["a#b"]]]
Replace StringIO with `open("notes.txt", encoding="utf-8")`. Write the cleaned results to a different file so your original remains intact.

CSV records and quoted fields
A comma inside a quoted field is part of the value. Use the standard CSV parser to interpret quotes and line endings. A dictionary reader uses the first row as field names.
import csv, io§text = 'city,n\n"North, A",2'§rows = csv.DictReader(io.StringIO(text))§row = next(rows)§print(row["city"], int(row["n"]))
North, A 2
The city contains a comma but still occupies one column. The count arrives as text and needs conversion. Open real CSV files with newline set to an empty string.
What is the type of row["n"] before conversion?|str
What supplies keys to DictReader by default?|header row|last row|column types
Read a CSV string with columns name and qty. Return the sum of integer quantities. The header may be the only row.
Use io.StringIO to present the text as a file.|Sum int conversions of the qty field from csv.DictReader.
[["name,qty",0],["name,qty\npen,2",2],["name,qty\n\"a,b\",3\nx,4",7],["name,qty\nx,0\nx,2",2]]
Export a second CSV with a computed column using DictWriter. Read it back and check the number of records and the quoted name.

JSON and safe exchange
JSON represents common data such as objects, arrays and numbers. Decode the text first, then validate the structure before using fields. Never unpickle an untrusted file.
import json§raw = '{"ids":[7,9]}'§record = json.loads(raw)§print(record["ids"][1])
9
The decoded object becomes a dictionary and the array becomes a list. Index one gives the second identifier. A valid document can still be missing an expected key.
What Python value represents JSON null?|None
Which call turns a dictionary into JSON text?|json.dumps|json.loads|json.load
Decode a JSON object supplied as text. Return the sorted list of keys whose values are exactly the Boolean true.
Use json.loads and iterate over items.|Check identity with True so that the integer one stays out.
[["{}",[]],["{\"b\":true,\"a\":true}",["a","b"]],["{\"x\":1,\"y\":false}",[]],["{\"ok\":true,\"n\":null}",["ok"]]]
Add an optional schema version to a settings file. Reject an unknown version with a useful message. Compare the result of encoding a tuple and decoding it again.

Regular expressions and dates
A pattern checks the shape of text. A calendar checks whether the date actually exists. Apply these checks in order so that a date with a valid shape can still be rejected.
import re§from datetime import date§s = "2024-02-29"§if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):§    print(date.fromisoformat(s).day)
29
The expression matches the entire string. The date constructor accepts the leap day in this year. Changing the year to twenty twenty three would raise a value error.
How many digits does the pattern [0-9]{4} require?|4
Which function checks a pattern against all of the text?|re.fullmatch|re.search|re.split
Return a Boolean indicating whether the text is a real date in the exact four digit year, two digit month and two digit day format with hyphens.
Check the full shape before parsing.|Use date.fromisoformat and handle ValueError.
[["2024-02-29",true],["2023-02-29",false],["2024-2-01",false],["2024-04-31",false]]
Read two valid dates, subtract them and show the number of days between them. Explain why a pattern alone cannot detect the end of February.

Classes and instance state
An object groups state with the operations that change it. The initializer sets the starting state. Each instance needs its own mutable data unless sharing is intentional.
class Counter:§    def __init__(self):§        self.n = 0§    def add(self):§        self.n += 1§c = Counter()§c.add()§print(c.n)
1
The method receives the instance as its first argument. Only the selected counter changes. A second counter would start at zero even after the first counter has been used.
Which method initializes this instance?|__init__
Which decorator receives the class as the first argument?|classmethod|staticmethod|property
Model a counter starting at zero. For each command add one for plus, subtract one for minus and reset for R. Return its final value.
Keep the state in an instance created inside solve.|Treat reset as assignment to zero.
[["",0],["++-",1],["++R-", -1],["R++",2]]
Give Counter a reset method, a class method that builds a counter from a string and a static method to validate commands. Show two independent objects.

Inheritance and composition
Inheritance lets a specialized class replace a method. Composition lets an object use a separate helper. Choose inheritance when the new type can stand in for the original one.
class Pass:§    def fee(self):§        return 10§class Junior(Pass):§    def fee(self):§        return super().fee() // 2§print(Junior().fee())
5
The junior pass asks for the next implementation in the method resolution order and halves its price. A client calling fee can use either type without knowing the pricing rule.
What does Pass().fee() return?|10
Which attribute exposes the class lookup order?|__mro__|__doc__|__name__
Compute a total for a list of pass types. An adult costs ten, a junior five and a guest zero. Return an integer.
Select a fee policy for each name.|Sum the results of a fee method or fee lookup.
[[[],0],[["adult","junior"],15],[["guest","guest"],0],[["junior","adult","junior"],20]]
Build a Basket that contains pass objects and sums their fees. Add a new pass type without modifying the Basket class.

Automated tests
A useful test specifies an input, an expected result and one behavior. Start with a normal case, a boundary and a failure. A failing test should help locate a specific mistake.
import unittest§class TestSize(unittest.TestCase):§    def test_blank(self):§        self.assertEqual(len(""), 0)§TestSize("test_blank").debug()§print("ok")
ok
The assertion compares the actual length with zero. Calling debug runs this test directly. In a real project use discovery so that a new test method joins the suite automatically.
What prefix identifies test methods by default?|test
Which assertion expects a specific exception?|assertRaises|assertEqual|assertIsNone
Given a list of pairs containing actual and expected integers, return the zero based indexes of all mismatches.
Use enumerate for the case numbers.|Compare the two values in each pair.
[[[],[]],[[[1,1]],[]],[[[1,2],[4,4]],[0]],[[[5,5],[1,0],[2,3]],[1,2]]]
Save the test as test_size.py, remove the direct call and run `python -m unittest discover -v`. Deliberately break a result and read the failure message before fixing it.

Project 1: Sales importer
Develop a sales importer that groups repeated product lines. Parse records, validate fields and aggregate totals in separate steps. Keep currency in cents throughout the pipeline.
rows = [("pen", 2, 30), ("pen", 1, 20)]§totals = {}§for name, qty, price in rows:§    amount = qty * price§    totals[name] = totals.get(name, 0) + amount§print(totals["pen"])
80
The first line contributes sixty cents. The second adds twenty instead of replacing the earlier total. A product can appear at several prices, so calculate each line before grouping.
What is the line total for three items at 125 cents?|375
Which calculation avoids losing repeated rows?|add to the previous total|overwrite the total|keep the last price
Given rows of product name, quantity and unit cents, return a list of product and total pairs as lists, sorted by product name. Include zero totals.
Use a dictionary indexed by product.|Build a list of two element lists from sorted keys.
[[[],[]],[[["b",2,4]],[["b",8]]],[[["z",0,5],["a",3,2]],[["a",6],["z",0]]],[[["x",2,10],["x",1,5]],[["x",25]]]]
Implement a command line importer reading a CSV with name, qty and cents fields. Reject malformed or negative rows with line numbers, write a JSON summary and test a quoted product name and repeated items.

Project 2: Lending library
Design a library with a small set of commands. Keep the catalog independent of the user interface. An action should have a defined result even if the same command is repeated.
available = {"Sun", "Sea"}§available.discard("Sea")§available.discard("Sea")§available.add("Sky")§print(sorted(available))
['Sky', 'Sun']
Discarding a missing title has no effect. Removing it with the remove method would raise an error. This rule makes a repeated checkout request safe for our simple catalog.
What is len(set(["A", "A"]))?|1
Which part should own the lending rules?|catalog model|window title|print formatting
Start empty. Each command begins with plus to add or minus to discard a title. Return sorted available titles with no duplicates.
The first character is the action and the rest is the title.|Use add and discard on a set.
[[[],[]],[["+X","+X"],["X"]],[["-A","+B","+A","-B"],["A"]],[["+Red Sea","+Blue"],["Blue","Red Sea"]]]
Write a Catalog class with checkout, return and search methods. Save and reload a JSON list. Build a terminal menu or a local Tkinter window with a title entry, two buttons and a list display. Test that restarting preserves availability.

Final exam: Practical applications
Review how data crosses a boundary. A file supplies text, a parser converts it and a function checks its meaning. Identify which step is responsible for a malformed record.
raw = ["5", "bad", "7"]§valid = []§for s in raw:§    if s.isdecimal():§        valid.append(int(s))§print(sum(valid))
12
The middle entry fails the decimal digit test. The two remaining strings become integers. This particular filter would also reject a signed number, so check the specification first.
What is len([x for x in range(8) if x % 3 == 0])?|3
Which built in accepts a sorting key and returns a new list?|sorted|reversed|enumerate
Finish the earlier lessons. Pass the written trace and at least eight of ten questions on files, functions, objects and tests.
-
-
For each missed item, create a tiny failing example and fix it before retrying.
Which argument collects extra named values?|**kwargs|*args|self
Which property helps recursion terminate?|a shrinking problem with a base case|a global list|a large argument
When does a main guard run its body?|direct execution|every ordinary import|only during installation
Which exception matches a missing dictionary key?|KeyError|IndexError|TypeError
What does a context manager usually handle for an open file?|closing it|sorting it|encrypting it
Which parser handles quoted commas?|csv.reader|str.split|str.strip
What does json.loads("[]") return?|empty list|empty dictionary|empty string
Which method is chosen first on an instance of a subclass that overrides it?|subclass method|base method|both at once
What is the purpose of a regression test?|detect a returning bug|speed up execution|discard edge cases"""

ADVANCED = r"""Iterators and lazy pipelines
An iterable supplies an iterator. The iterator remembers where it stopped. A generator pauses at yield and resumes on demand, so a consumer can process a stream without storing every result.
def squares(nums):§    for n in nums:§        yield n * n§g = squares([2, 3, 4])§print(next(g), sum(g))
4 25
The first request consumes four. The sum sees only nine and sixteen. Asking again would find an exhausted generator. Create a fresh generator when you need a second pass.
What does sum(g) return after this example?|0
Which exception signals the end of an iterator?|StopIteration|EOFError|GeneratorExit
Generate the squares of all even numbers in a list. Return their sum without storing the squares.
Filter before multiplying.|Pass a generator expression to sum.
[[[],0],[[1,3],0],[[-2,4,5],20],[[0,6],36]]
Compare a list comprehension and a generator with a million values locally using tracemalloc. Record peak bytes and check that the sums agree.

Closures and decorators
A closure retains access to names from an enclosing call. A decorator accepts a function and usually returns a replacement. The wrapper can change inputs or outputs without editing the original function.
def twice(fn):§    def wrap(x):§        return 2 * fn(x)§    return wrap§@twice§def inc(x):§    return x + 1§print(inc(3))
8
The original function turns three into four. The wrapper doubles that result. The order matters because doubling the input first would give seven. Preserve metadata when writing reusable wrappers.
What does the decorated inc(5) return?|12
Which utility preserves the original function metadata?|functools.wraps|itertools.chain|contextlib.closing
Build a closure that adds the first number in a nonempty list to each remaining number. Return the resulting list.
Create an inner function capturing the offset.|Map the inner function over the tail.
[[[1],[]],[[2,1,3],[3,5]],[[-2,2,0],[0,-2]],[[0,-7],[-7]]]
Add functools.wraps to the example. Write a decorator that counts calls with nonlocal and test that two wrapped functions maintain separate counts.

Custom context managers
Use a context manager to pair acquisition with cleanup. A generator decorated with contextmanager yields exactly once. Put cleanup in a finally block so it runs when the body raises.
from contextlib import contextmanager§@contextmanager§def scope(log):§    try: yield log§    finally: log.append("end")§events = []§with scope(events) as e: e.append("run")§print(events)
['run', 'end']
The yielded object is the same list that the caller supplied. Leaving the block appends the final event. A missing finally block could lose this event on an exception.
How many times should scope yield per use?|1
Which method is called when leaving a class based context manager?|__exit__|__iter__|__new__
Wrap the given list of events with open at the beginning and close at the end. Use a context manager to append the closing event. Return the complete list.
Initialize a fresh log with open.|Extend the log inside a with block and append close in finally.
[[[],["open","close"]],[["read"],["open","read","close"]],[["a","b"],["open","a","b","close"]],[["close"],["open","close","close"]]]
Test cleanup by deliberately raising a ValueError inside the block. Catch it outside the block and verify both the log and the original exception.

Data classes and value semantics
Data classes generate common methods from annotated fields. An annotation documents the intended type but does not check every value at runtime. Frozen records prevent ordinary field reassignment.
from dataclasses import dataclass§@dataclass(frozen=True)§class Point:§    x: int§    y: int§p = Point(2, 3)§print(p == Point(2, 3))
True
These are two different instances. Generated equality compares their fields because both have the same class. A frozen record can still refer to a mutable object, so consider the field types.
Which keyword argument prevents ordinary field reassignment?|frozen
Which option creates a separate list for each record?|field(default_factory=list)|field(default=[])|a shared global list
Given a list of integer coordinate pairs, count distinct points. Compare both coordinates.
Turn each point into an immutable pair.|Build a set of tuples and return its length.
[[[],0],[[[1,2],[1,2]],1],[[[2,1],[1,2]],2],[[[0,0],[0,1],[0,0]],2]]
Repeat with frozen Point instances in a local script. Add a distance method and test equality, identity and membership of independently created points.

Binary search and invariants
Binary search needs sorted input. Keep a half open interval containing the candidate positions. Each comparison discards about half the remaining values, giving logarithmic search time.
from bisect import bisect_left§a = [1, 4, 4, 9]§i = bisect_left(a, 4)§print(i, a[i])
1 4
The left insertion position is the first four. A missing target also has an insertion position, possibly at the end. Check the index before reading a value. Inserting in a list can still take linear time.
What is bisect_left([2, 5, 9], 10)?|3
What is the worst case search time on a sorted list?|O(log n)|O(n squared)|O(1)
Input is a pair containing a sorted list and a target. Return the first matching index or minus one if absent.
Move the high bound left on equality.|After bisect_left check both the bound and the value.
[[[[],1],-1],[[[1,2,2],2],1],[[[1,3],2],-1],[[[1,3],5],-1]]
Implement the lower bound without bisect. Record low, high and midpoint at each step. Explain why setting low to midpoint plus one prevents a stalled loop.

Caching and memory
Memoization stores the result of a previous call under its arguments. It helps when smaller problems repeat. Bound the cache size when many different inputs could keep memory alive.
from functools import lru_cache§@lru_cache(maxsize=32)§def fib(n):§    if n < 2: return n§    return fib(n-1) + fib(n-2)§print(fib(7))
13
The subproblem for five appears more than once. A cache hit reuses its answer. The cache keeps references until eviction or clearing, and deep recursion still needs stack space.
What is fib(6)?|8
Which input works directly as a cache key?|a tuple of integers|a list of integers|a dictionary
Count ways to climb a nonnegative number of stairs using steps of one or two. There is one way to climb zero stairs.
The last step came from one or two stairs below.|Start with one way for zero and one way for one. Keep the last two counts.
[[0,1],[1,1],[4,5],[10,89]]
Measure cache_info before and after a repeated call. Compare a rolling pair of integers with a full cache. Clear the cache between timing runs.

Threads and shared state
Threads can overlap waiting for independent input or output. A shared read followed by a write can lose an update. One solution is to let workers return results and combine them in the caller.
from concurrent.futures import ThreadPoolExecutor§def size(s):§    return len(s)§with ThreadPoolExecutor(2) as pool:§    sizes = list(pool.map(size, ["hi", "sky"]))§print(sizes)
[2, 3]
The map method yields results in input order even if the second job finishes first. The context manager waits for shutdown. This example demonstrates ordering, without promising a speedup for small calculations.
What is the maximum worker count configured here?|2
Which tool can guard a shared update?|Lock|sleep|enumerate
Simulate collecting worker output without threads. Given completion pairs of unique job index and result, return the results in ascending job index order.
The finish order may differ from the input order.|Sort pairs by their first element before extracting results.
[[[],[]],[[[2,"a"],[0,"b"]],["b","a"]],[[[1,7]],[7]],[[[5,0],[3,1],[4,2]],[1,2,0]]]
Run the example in a local Python file. Simulate waiting with time.sleep and compare one worker with two. Keep the browser solution deterministic and single threaded.

Async tasks and deadlines
An async function returns a coroutine when called. Await hands control back to the event loop while work is pending. Independent waits can overlap if they are scheduled together.
import asyncio§async def job(n):§    await asyncio.sleep(0)§    return n + 1§async def main():§    print(await asyncio.gather(job(2), job(5)))§asyncio.run(main())
[3, 6]
Gather schedules both jobs and returns results in argument order. A blocking call in either job would stall the loop. Use a timeout around slow work and let cancellation reach cleanup code.
Which keyword suspends a coroutine at a wait point?|await
Which operation can block the whole event loop?|time.sleep(1)|await asyncio.sleep(1)|await asyncio.sleep(0)
Given a list of nonnegative job durations, return a pair as a list containing total serial time and ideal simultaneous time. Assume enough workers and no overhead.
Sequential jobs add their durations.|Simultaneous jobs finish with the slowest. Handle no jobs with zero.
[[[],[0,0]],[[4],[4,4]],[[2,3,7],[12,7]],[[0,0],[0,0]]]
In a local Python 3.11 or newer script, wrap gather in `async with asyncio.timeout(1)`. Make one job wait two seconds and handle TimeoutError outside the block.

SQLite and parameter binding
A database query should keep values separate from the statement. Pass parameters to the driver. This handles quotes in names and avoids treating input as part of the SQL grammar.
import sqlite3§db = sqlite3.connect(":memory:")§q = "SELECT ? + ?"§row = db.execute(q, (7, 5)).fetchone()§print(row[0])§db.close()
12
There are two placeholders and two parameters. Fetching one row gives a tuple, so index zero selects the result. A connection context manages transactions but still needs to be closed.
How many placeholders are in the example?|2
Which clause filters groups after aggregation?|HAVING|WHERE|ORDER BY
Model a grouped query in Python. From pairs of category and integer amount, return sorted names whose totals are strictly positive.
Group first and filter second.|Accumulate a dictionary then sort keys with positive totals.
[[[],[]],[[["b",2],["a",3]],["a","b"]],[[["x",4],["x",-4]],[]],[[["c",-1],["b",2]],["b"]]]
Create a local sales table and use executemany with placeholders. Compare your function with `SELECT name FROM sales GROUP BY name HAVING SUM(amount)>0 ORDER BY name`. Test rollback after an invalid row.

Arrays and vector operations
A Python list repeated with multiplication repeats its items. A numeric array multiplies each element instead. A dot product multiplies corresponding entries and then adds the products.
a = [2, 3, 5]§b = [4, 1, 2]§pairs = zip(a, b, strict=True)§print(sum(x*y for x, y in pairs))
21
The products are eight, three and ten. Strict pairing detects mismatched lengths instead of silently dropping data. A numerical library can perform this operation directly on arrays of matching shape.
What is the dot product of [1, 2] and [3, 4]?|11
Which attribute gives a NumPy array's dimensions as a tuple?|shape|size|dtype
Return the dot product of two equal length integer lists supplied together. The empty product sum is zero.
Unpack the two lists first.|Zip the vectors and sum the pairwise products.
[[[[],[]],0],[[[2],[3]],6],[[[1,-1],[4,4]],0],[[[2,3],[5,1]],13]]
In a local environment install numpy, pandas and matplotlib. Compare the trace with `import numpy as np` and `print(np.array(a) @ np.array(b))`. Inspect shape and dtype. Try a two by three matrix times a length three vector.

Tables and missing observations
A missing observation is different from a measured zero. Define the denominator before reporting an average. Keep the count of valid observations next to the result so readers can judge coverage.
data = [0, None, 6, 9]§ok = [x for x in data if x is not None]§print(len(ok), sum(ok) / len(ok))
3 5.0
Zero is a real measurement. The missing value is excluded. We divide fifteen by three, giving five. Filtering by truth alone would discard the zero and give a different answer.
How many measurements remain in [None, 0, None] after removing missing values?|1
Which pandas operation removes missing entries from a Series?|dropna()|fillna(0)|sort_values()
Given integers and nulls, return a list of valid count, valid sum and missing count. Keep measured zeros.
Check identity with None.|Subtract the valid count from the original length.
[[[],[0,0,0]],[[null,0],[1,0,1]],[[null,null],[0,0,2]],[[2,-3,null],[2,-1,1]]]
Locally run `import pandas as pd` then `s = pd.Series(data, dtype="Float64")` and `print(s.count(), s.mean())`. Repeat for a series with every value missing. Record which result you would show on a dashboard.

Charts and rolling windows
Choose a line chart for ordered time points and a bar chart for separate categories. A trailing average can smooth a noisy series. Name the window and align each result with its final observation.
y = [2, 4, 9, 5]§means = []§for i in range(2, len(y)):§    means.append(sum(y[i-2:i+1]) / 3)§print(means)
[5.0, 6.0]
The first window covers two, four and nine. It belongs at the third observation. The next window moves right one place. A centered window would use future information for earlier points.
How many complete windows of length three fit in six observations?|4
Which plot shows a distribution of numeric observations in bins?|histogram|pie chart|map
Return all consecutive three item sums from a list of integers. Leave out incomplete windows.
The first full window ends at index two.|Remove the oldest value and add the newest to update a running sum.
[[[],[]],[[1,2],[]],[[1,2,3],[6]],[[3,-1,4,2],[6,5]]]
Locally run `import matplotlib.pyplot as plt`, then `plt.plot([3,4], means, marker="o")`, `plt.ylabel("Three day mean")` and `plt.savefig("trend.png")`. Add the raw observations with a legend.

Project 1: Streaming incident monitor
Build a monitor that detects a run of failures without keeping the whole history. Decide what resets the run. A single running counter and a maximum are enough to summarize a very long stream.
run = best = 0§for event in "FFSFFF":§    run = run + 1 if event == "F" else 0§    best = max(best, run)§print(best)
3
Two failures come before a success and three follow it. The reset changes the current count but preserves the previous maximum. A stream ending in a failure still contributes to the result.
How many full passes does this algorithm make?|1
How many counters does the example keep?|two|one per event|one per failure
The input is a list of text chunks containing F for failure or S for success. Return the longest run of failures across chunk boundaries, without joining the chunks.
Nest a character loop inside a chunk loop.|Initialize the run once outside both loops and reset only at S.
[[[],0],[["FF","F"],3],[["FS","SF","F"],2],[["SS","","S"],0]]
Accept a stream of log lines through a generator. Validate events, print the first position of a run of three and the maximum run, and test that changing the chunk size never changes the result. Explain the time cost in terms of total events and chunks.

Project 2: Data report capstone
A reliable report explains its source, its missing data policy and the question it answers. Build the transformation first. Then compare a simple Python version with an independent database or table calculation.
rows = [("A", 0), ("A", 8), ("B", None)]§ok = [v for k, v in rows if v is not None]§print(len(ok), sum(ok))
2 8
The overall total is eight from two observations. Group B has no measurement. A useful report still shows that group and gives its count, so nobody mistakes missing data for a measured zero.
What is the mean of the two measured values?|4
What should a mean with no valid observations show?|missing|zero|the previous mean
Given pairs of group name and integer or null, return rows of name, valid count and sum sorted by name. Include all missing groups with count and sum zero.
Create a group before testing for a missing value.|Update both count and sum only for a measured value.
[[[],[]],[[["B",null]],[["B",0,0]]],[[["X",0],["X",2]],[["X",2,2]]],[[["b",-2],["a",null],["a",3]],[["a",1,3],["b",1,-2]]]]
Import a CSV of weekly study minutes by group. Store it in SQLite, compare grouped results with pandas, plot a labelled bar chart and export a PDF with Matplotlib savefig. Include a data dictionary, six tests, a reproducible command and a paragraph on missing data. Explain the choices in a two minute interview.

Final exam: Engineering and data
Trace a small data pipeline from input to output. Decide when data is consumed and how missing values affect each step. For each design question, explain one limitation of your answer.
data = [0, 4, None, 8]§g = (x for x in data if x is not None)§first = next(g)§print(first, sum(g))
0 12
Zero passes the filter and is consumed first. The sum uses four and eight. The generator is exhausted after the reduction. A second calculation would need a new stream or saved results.
What is sum(x*x for x in range(5) if x % 2)?|10
Which operation produces one item from an iterator?|next|len|hash
Finish both projects and the earlier lessons. Pass the written trace and at least eight of ten questions about protocols, performance and data quality.
-
-
Review your pipeline and describe its memory cost, failure handling and coverage in your project README.
What does a closure retain access to?|enclosing bindings|every local in the program|only imported modules
Which construct reliably schedules cleanup during normal exception unwinding?|finally|continue|pass
What does a type annotation alone guarantee at runtime?|no automatic type enforcement|automatic conversion|immutable values
Which condition is required for ordinary binary search?|sorted input|unique values|odd length
What is a risk of an unbounded cache?|retained objects|automatic sorting|fewer function definitions
Which task typically benefits from combining independent async operations?|waiting on several streams|one arithmetic addition|sorting three integers
How should a name be passed to a SQLite query?|as a bound value|concatenated into SQL|inserted by an f string
What is the shape of a matrix with two rows and three columns?|(2, 3)|(3, 2)|(6,)
What is the mean of 0, missing and 10 when missing observations are excluded?|5|10|0"""

for number, source in enumerate([FOUNDATIONS, APPLICATIONS, ADVANCED], 1):
    for block in source.split("\n\n"):
        parse(number, block)

CLIP_NAMES = {row["slug"]: row["title"] for rows in TRACK.values() for row in rows}

# These mini-workshops use a local environment. The browser labs above stay
# usable without third party libraries or a desktop display.
WORKSHOPS = {
    "py1-03": """### Operator workshop

Python integers can also represent flags. Give reading permission the value 1, writing 2 and sharing 4. Set `mask = 5`. Check `bool(mask & 4)` and `bool(mask & 2)`. The first is true because 5 in binary is 101. Flip the second bit with `mask ^ 2` and predict which checks change. Compare this with logical `and`, which can return an operand.""",
    "py1-08": """### Grid workshop

A game board is a list of rows. The first index selects a row and the second selects a column.

```python
board = [[0 for col in range(3)] for row in range(2)]
board[1][2] = 9
print(board)
```

Only the bottom right cell changes. Write a function that finds the first empty cell. Return None if every cell is filled.""",
    "py2-03": """### Interview problem

Can you find the greatest common divisor without a library? For positive a and b, replacing them with b and the remainder of a divided by b preserves their common divisors. Stop when b becomes zero and return a. Trace (48, 18), then (18, 12), then (12, 6), then (6, 0). Implement the recursive and iterative forms. Compare your results with math.gcd.""",
    "py2-14": """### Optional desktop interface

Here is a local Tkinter starting point. The button callback reads the current title each time. Passing the function itself delays that read until the click.

```python
import tkinter as tk
root = tk.Tk()
title = tk.Entry(root)
title.pack()
titles = tk.Listbox(root)
titles.pack()

def add_title():
    name = title.get().strip()
    if name:
        titles.insert(tk.END, name)
        title.delete(0, tk.END)

tk.Button(root, text="Add", command=add_title).pack()
root.mainloop()
```

Connect the callback to your catalog so duplicate titles cannot appear. Keep file operations out of the drawing code.""",
    "py3-04": """### Optional game loop

Install pygame in your local virtual environment. Start with a moving dot and model position separately from screen updates.

```python
import pygame
pygame.init()
screen = pygame.display.set_mode((480, 240))
clock = pygame.time.Clock()
x = 0.0
running = True
while running:
    dt = clock.tick(60) / 1000
    for event in pygame.event.get():
        if event.type == pygame.QUIT:
            running = False
    x = (x + 90 * dt) % 480
    screen.fill("black")
    pygame.draw.circle(screen, "green", (int(x), 120), 10)
    pygame.display.flip()
pygame.quit()
```

The position advances by 90 pixels per second. Change the frame limit to 30. Explain why the speed stays similar and move the position into a data class.""",
    "py3-09": """### Optional web interface

Use a fresh virtual environment. Install Django, then run `python -m django startproject reports` and enter the reports directory. In reports/urls.py add a small view and register it after urlpatterns is defined.

```python
from django.http import JsonResponse
from django.urls import path

def summary(request):
    return JsonResponse({"groups": 2, "measured": 4})

urlpatterns.append(path("summary/", summary))
```

Run `python manage.py runserver` locally. Visit /summary/ on the development server and inspect the JSON. Replace the sample numbers with aggregate counts from a test database. Use invented data and keep individual records private.""",
    "py3-10": """### Sampling experiment

Set up a NumPy random generator with a fixed seed so you can reproduce a run. Simulate 500 groups of 30 measurements.

```python
import numpy as np
rng = np.random.default_rng(42)
samples = rng.normal(100, 15, size=(500, 30))
means = samples.mean(axis=1)
print(means.shape, means.std())
```

There should be 500 means. Increase the group size to 120 and compare the spread. Explain why another seed changes the sample but leaves the general pattern.""",
    "py3-11": """### Time series workshop

Use fictional closing prices. The first day has no prior close, so its return is missing.

```python
import pandas as pd
prices = pd.Series([100, 105, 105, 84])
returns = prices.pct_change(fill_method=None)
print(returns.round(2).tolist())
```

After the missing entry you should see 0.05, 0.0 and -0.2. Compare the sum of daily returns with the total change from 100 to 84. Explain why changing denominators matter.""",
}
for rows in TRACK.values():
    for lesson in rows:
        if lesson["slug"] in WORKSHOPS:
            lesson["notes"] += "\n\n" + WORKSHOPS[lesson["slug"]]
