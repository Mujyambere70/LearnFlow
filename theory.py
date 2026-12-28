"""Lesson-specific question banks. Each row pairs three labels with three prompts.
Interleave topics so neighboring items exercise different skills.
"""
from db import now
from python_track import TRACK, identity

BANK = r"""py1-01
script|shell|notebook|What saves a sequence of instructions in a .py file?|Where can you try an expression at an interactive prompt?|Which tool groups code and output into cells?
print|assignment|comment|What displays a value on the console?|What binds a name to a value?|What can explain a line without running as code?
"city"|city|city = "Kigali"|Which is a string literal?|Which expression looks up a variable?|Which statement creates a binding?

py1-02
str|int|float|Which type preserves leading zeros in a postal code?|Which type represents a whole count directly?|Which type represents a fractional measurement in binary?
"23"|5|TypeError|What does "2" + "3" produce?|What does int("2") + 3 produce?|What happens with "2" + 3?
input()|int("9")|str(9)|Which call reads a line from the user?|Which call converts digit text to a number?|Which converts a number into text?

py1-03
/|//|**|Which operator performs true division?|Which rounds a quotient down to an integer value?|Which raises a base to a power?
2|3|5|What is 17 % 5?|What is 17 // 5?|What is 1 + 2 * 2?
ZeroDivisionError|TypeError|SyntaxError|What does 7 % 0 raise?|What does 7 - "2" raise?|What error comes from a missing closing parenthesis?

py1-04
if|elif|else|Which keyword starts a conditional chain?|Which adds another condition to a chain?|Which introduces the fallback branch?
and|or|not|Which requires both Boolean inputs to be true?|Which accepts either true input?|Which reverses a Boolean?
x > 5|x >= 5|x == 5|Which accepts only values strictly above five?|Which accepts five and every larger number?|Which tests equality with five?

py1-05
start|stop|step|Which range argument sets the first candidate?|Which marks the excluded boundary?|Which sets the gap between consecutive values?
0|1|3|What is the first value in range(4)?|How many values are in range(3, 4)?|How many values are in range(0, 6, 2)?
before the loop|inside the loop|after the loop|When should a running total be initialized once?|Where do you add each item to the total?|Where can you print just the final total?

py1-06
while|break|continue|Which keyword starts a condition-controlled loop?|Which instruction skips the loop's else block on an early match?|Which instruction skips the rest of the current iteration?
zero times|once|twice|How often does the body run if the first test is false?|Starting at 1, how often does a loop subtracting 1 while positive run?|Starting at 4, how often can a loop subtract 2 while at least 2 remains?
sentinel|counter|condition|What term describes a special input that signals the end?|What variable records the number of iterations?|What expression decides whether the loop repeats?

py1-07
s[0]|s[-1]|s[1:]|Which selects the first character of nonempty text?|Which selects the final character?|Which returns all text after the first character?
strip|upper|split|Which method trims surrounding whitespace?|Which method converts letters to capitals?|Which method can produce a list of words?
"07"|"7"|"007"|What does format(7, "02d") return?|What does str(7) return?|What does format(7, "03d") return?

py1-08
append|extend|pop|Which adds a whole list as one new item?|Which adds every item from another iterable?|Which removes and returns the last item by default?
alias|shallow copy|deep copy|What relationship follows b = a for a list?|What does a.copy() create?|What copies nested lists recursively?
list|tuple|index|Which sequence supports item replacement?|Which sequence is immutable and written with comma-separated values in parentheses?|What term describes an item's numerical position?

py1-09
intersection|union|difference|Which operation keeps items common to both sets?|Which collects items present in either set or both?|Which keeps the left set's items missing from the right?
set()|{}|[]|Which creates an empty set?|Which creates an empty dictionary?|Which creates an empty list?
add|discard|remove|Which set method inserts an element?|Which deletion method ignores an absent element?|Which deletion method raises KeyError for a missing element?

py1-10
keys()|values()|items()|Which dictionary method returns a view of lookup labels?|Which returns a view of stored values?|Which returns a view of key and value pairs?
KeyError|None|0|For an empty dictionary d, what happens with d["x"]?|What does d.get("x") return when x is absent?|What does d.get("x", 0) return when x is absent?
1|2|3|How many distinct keys result from counting "aaa"?|What count does b receive in "abba"?|How many distinct keys result from counting "cab"?

py1-11
parameter|argument|return value|What is a name in a function definition's input list?|What is a value supplied by the caller?|What is the result sent back to the calling expression?
def|return|print|Which keyword introduces a function definition?|Which statement exits a function with a result?|Which built-in writes a result to the screen?
default value|keyword argument|positional argument|What supplies an omitted optional input?|What is price=5 in a function call?|What is 2 in cost(2)?

py1-12
SyntaxError|NameError|TypeError|What error occurs when Python cannot parse a statement?|Which error indicates a variable was never defined in the accessible scopes?|What does len(3) raise?
traceback|breakpoint|regression test|What shows the chain of calls leading to an exception?|What pauses execution at a chosen line in a debugger?|What checks that a fixed bug stays fixed?
0|2|3|What is the first valid index of a three-item list?|What is the last nonnegative valid index of that list?|Which index equals its length and falls outside it?

py1-13
subtotal|saving|amount due|Which value sums prices before discounts?|What amount is subtracted at checkout?|What does the customer pay after the discount?
999|1000|1001|Which whole cent total is immediately below the threshold?|What is the smallest eligible subtotal in cents?|Which total is one cent above the threshold?
integer cents|formatted string|list of prices|What representation allows exact whole-cent arithmetic?|What representation is suitable for the final currency display?|What collection is passed to the checkout function?

py1-14
sum|len|average|Which built-in adds the marks?|Which built-in counts all marks including zero?|Which statistic divides the total by the number of marks?
0|1|2|How many pass in [0, 59]?|How many pass in [59, 60]?|How many pass in [60, 61]?
empty list|list containing zero|negative mark|What represents a subject with no observations?|What represents one genuine score at the minimum?|What input violates the lower bound of the grading scale?

py2-01
expression|iteration clause|filter clause|Which part of a comprehension creates each result?|Which part starts with for and visits the source?|Which optional part starts with if and rejects items?
sorted|len|lambda|Which built-in creates an ordered list from an iterable?|Which built-in can order strings by length when used as a key?|Which keyword creates an anonymous function?
first key|second key|original order|For a key of (length, word), what decides between different lengths?|What decides between different words of equal length?|What breaks a tie between identical keys in a stable sort?

py2-02
local|enclosing|global|Which scope belongs to the current function call?|Which scope may hold a variable captured from an outer function?|Which scope contains module-level names?
tuple|dictionary|None|What collects extra positional arguments in *args?|What collects named arguments in **kwargs?|Which sentinel is commonly used to create a fresh list when input is omitted?
global|nonlocal|return|Which declaration permits rebinding a module variable?|Which declaration lets a nested counter update its enclosing count?|Which statement passes a computed result back without changing an outer variable?

py2-03
base case|recursive step|call stack|What supplies an answer without another call?|What reduces the problem and calls the function again?|What tracks calls still waiting for a result?
1|6|24|What is zero factorial?|What is three factorial?|What is four factorial?
n % 10|n // 10|n * 10|Which extracts the last decimal digit of a positive integer?|Which removes its last digit?|Which shifts its digits left by one decimal place?

py2-04
import|__main__|sys.argv|Which keyword loads a module by name?|What is the value of __name__ in a directly executed script?|Which list contains command line arguments?
stem|suffix|parent|Which Path property gives report.v2 for logs/report.v2.csv?|Which gives .csv for that path?|Which gives the logs directory?
virtual environment|module|main guard|What isolates project packages?|What is a single importable Python source file called?|What prevents command line prompts during ordinary imports?

py2-05
try|except|else|Which block holds a conversion that could fail?|Which block handles a matching error?|Which optional block runs when the try body finishes without an exception?
ValueError|TypeError|ZeroDivisionError|What does int("no") raise?|What does int(None) raise?|What does 5 / 0 raise?
accept|skip invalid text|skip out-of-range value|How should the marks importer handle "0"?|How should it handle "ten"?|How should it handle "101"?

py2-06
r|w|x|Which mode reads an existing text file without writing?|Which replaces existing contents when opened successfully?|Which creates a file only if it does not exist?
read|readlines|write|Which method reads the remaining text as one string by default?|Which collects the remaining lines into a list?|Which method sends text to a writable stream?
encoding|context manager|StringIO|What determines how bytes map to characters?|What handles closing a file at the end of a with block?|What provides an in-memory text stream?

py2-07
delimiter|quote character|header|What separates unquoted fields?|What surrounds a field containing a comma in standard CSV?|Which row commonly gives column names?
csv.reader|csv.DictReader|csv.DictWriter|Which reader normally produces lists?|Which reader normally produces dictionaries?|Which writer accepts rows as dictionaries?
int|io.StringIO|sum|What converts a quantity field into a whole number?|What lets the parser read a string like a file?|What aggregates numeric quantities across rows?

py2-08
list|dict|str|What does a JSON array decode to?|What does a JSON object decode to?|What type does a quoted JSON value decode to?
json.load|json.loads|json.dump|Which reads from an open file?|Which parses JSON text in memory?|Which writes JSON to an open file?
is True|== 1|is None|Which test accepts only the True singleton?|Which test accepts integer one as well as True?|Which test recognizes decoded null?

py2-09
pattern|calendar validation|date subtraction|What checks the position of digits and hyphens?|What rejects a nonexistent leap day despite a valid shape?|What produces a time difference between two dates?
re.search|re.fullmatch|re.findall|Which finds the first matching substring anywhere?|Which requires a match covering the complete input?|Which returns a list of all non-overlapping matches?
2024-02-29|2023-02-29|2024-2-29|Which example satisfies both strict format and calendar rules?|Which has the right shape but an impossible date?|Which represents a real day but lacks month padding?

py2-10
instance|class|method|What is one object created by calling Counter()?|What definition describes the behavior shared by these objects?|What is a function accessed through an instance called?
self|cls|__init__|What conventional name refers to the current instance?|What conventional name represents the class in a class method?|Which method sets initial instance attributes?
instance attribute|class attribute|local variable|What is self.n when assigned in the initializer?|What is a value defined directly in the class body outside its methods?|What is a temporary name assigned only inside a method without self?

py2-11
inheritance|composition|overriding|What lets Junior derive behavior from Pass?|What lets a basket hold separate pass objects?|What is defining a new fee method in the subclass called?
super()|isinstance()|type()|Which call supports delegation to the next implementation?|Which built-in checks membership in a class or its subclasses?|Which single-argument call returns the exact class of an object?
adult|junior|guest|Which project pass pays full price?|Which pass pays half price?|Which pass enters for free?

py2-12
assertEqual|assertIsNone|assertTrue|Which assertion checks two values for equality?|Which specifically checks for None?|Which checks truthiness?
test discovery|test fixture|test suite|What finds tests using naming conventions?|What prepares the environment needed by a test?|What groups tests to run together?
normal case|boundary case|invalid input|For a mark from 0 to 100, what kind of test uses 52?|Which kind uses exactly 100?|Which kind uses a negative number?

py2-13
parsing|validation|aggregation|Which step turns CSV text into fields?|Which rejects negative prices?|Which combines amounts by product?
quantity times unit price|sum of line amounts|count of rows|What gives the value of one sales line?|What gives total revenue for a product across repeated lines?|What measures how many lines appeared independent of quantity?
product name|line number|unit cents|What key does this report group by?|What locates a bad row for the user?|Which field holds the price of one item?

py2-14
model|view|storage|Which component enforces checkout rules?|Which component displays available titles?|Which component keeps the catalog across restarts?
set|sorted list|JSON text|What collection naturally prevents duplicate titles?|What makes output order predictable before display?|What portable string representation can persist the list?
add|discard|membership test|Which set operation returns a book to availability?|Which operation removes a title safely even when absent?|What checks availability without changing the catalog?

py3-01
iterable|iterator|generator function|What is any object that can supply an iterator called?|What remembers the current traversal position and supports next?|What kind of function contains yield and creates a generator when called?
iter|yield|next|Which built-in requests an iterator from a list?|Which keyword suspends a generator with a value?|Which built-in requests the next item?
lazy evaluation|materialization|exhaustion|What delays computation until a result is requested?|What happens when list collects every generated result?|What state has a generator reached when it has no more values?

py3-02
closure|decorator|wrapper|What retains bindings from an enclosing call?|What callable transforms a function when applied with @?|What replacement function typically calls the original?
nonlocal|global|local parameter|What declaration allows a wrapper to update an enclosing call count?|What declaration targets a module-level counter?|What receives a fresh argument on each call?
fn(x) * 2|fn(x * 2)|fn(fn(x))|Which expression doubles the output?|Which doubles the input first?|Which applies the function twice in succession?

py3-03
__enter__|__exit__|as|Which method supplies the managed value on entry?|Which method can suppress an exception by returning True?|Which keyword binds the managed value to a name?
try|yield|finally|Which keyword starts a protected suite?|Where does a generator context manager pause while the body runs?|Which clause contains unconditional cleanup?
zero|one|two|How many yields occur before entry if setup raises immediately?|How many values must a generator manager yield in a successful use?|How many cleanup calls should occur for two successful independent uses?

py3-04
__init__|__eq__|__repr__|Which generated method assigns initial fields?|Which generated method compares records by value?|Which generated method provides a debugging representation?
identity|equality|hashability|What does is test?|What does == test?|Which property is required for a set member?
frozen=True|default_factory=list|x: int|What blocks ordinary field reassignment?|What creates a new list for each instance?|What declares an intended integer type without enforcing it?

py3-05
low|high|mid|Which variable marks the included lower boundary?|Which marks the excluded upper boundary?|Which identifies the element compared during each search step?
bisect_left|bisect_right|list.index|Which returns an insertion point before equal values?|Which returns a point after equal values?|Which search method raises ValueError when no match exists?
O(1)|O(log n)|O(n)|What is the usual time cost of indexing a Python list?|What is the worst-case cost of binary search on that list with constant-time comparisons?|What is the cost of shifting all elements for insertion at the front?

py3-06
cache hit|cache miss|eviction|What happens when a saved result is reused?|What happens when a requested result is absent?|What removes an old entry to make room?
maxsize|cache_info()|cache_clear()|What parameter controls the entry limit?|What reports reuse statistics?|What removes all stored results?
memoization|iteration|recursion|What avoids repeating equal calls by storing results?|What uses a loop to advance a rolling pair?|What describes a function calling itself?

py3-07
worker|executor|future|What thread performs a submitted job?|What object manages the pool and schedules jobs?|What object represents the eventual result of submit?
race condition|deadlock|timeout|What can make a result depend on uncontrolled update order?|What occurs when two workers wait forever for each other's locks?|What signals that a configured waiting limit has expired?
map|submit|shutdown|Which executor method yields results in the input order?|Which schedules a single call and returns a future?|Which releases the executor's resources after pending work finishes?

py3-08
coroutine object|event loop|task|What does calling an async function create before scheduling?|What coordinates ready work and suspended operations?|What wraps a coroutine for scheduled execution?
asyncio.gather|asyncio.sleep|asyncio.timeout|Which collects results of several awaitables?|Which can pause a coroutine without blocking the loop?|Which creates a time-limited context in Python 3.11?
sum of durations|maximum duration|zero|What is the serial time for positive job durations?|What is the ideal simultaneous time with unlimited workers?|What time does the lesson assign to an empty job list?

py3-09
SELECT|WHERE|GROUP BY|Which clause specifies result expressions?|Which filters rows before grouping?|Which collects rows by category for aggregation?
fetchone()|fetchall()|executemany()|Which method reads one result row?|Which collects all remaining result rows?|Which applies a statement to many parameter sets?
commit|rollback|close|Which operation saves a transaction's changes?|Which cancels pending changes?|Which releases a database connection?

py3-10
shape|dtype|size|Which array property might contain (3, 5)?|What describes the type of array elements?|What counts all elements of an array?
elementwise multiplication|dot product|concatenation|What multiplies matching entries without adding them?|What sums the products of corresponding vector elements?|What joins sequences end to end?
zip(a, b)|zip(a, b, strict=True)|sum(a)|Which pairing stops at the shorter input?|Which pairing rejects unequal lengths during full traversal?|Which expression totals one vector without pairing it?

py3-11
None|0|valid count|What represents missing input in the example list?|What represents a genuine measured absence of activity?|What denominator is used for the mean of observed values?
count()|mean()|isna()|Which pandas Series method counts nonmissing observations?|Which computes the arithmetic average by default?|Which identifies missing entries with a Boolean mask?
drop missing observations|fill with zero|filter by truthiness|What removes missing entries while retaining actual zeros?|What treats every absent measurement as a measured zero?|What incorrectly excludes both zero and None from a Python list?

py3-12
line chart|bar chart|histogram|What plot connects observations in time order?|What plot compares separate category totals?|What plot groups numerical observations into intervals?
trailing window|centered window|expanding window|What fixed window ends at the current observation?|What window uses neighbors on both sides?|What window starts at the first observation and grows with each step?
plot|ylabel|savefig|Which pyplot function draws a line by default?|Which names the vertical axis?|Which writes the chart to a file?

py3-13
current run|longest run|chunk|What resets to zero on success?|What preserves the largest failure count seen so far?|What is a block of incoming events called?
0|1|3|What is the longest failure run in SSS?|What is the longest failure run in FSF?|What is the longest run across chunks FF and FS?
constant counter count|single pass|chunk independence|What describes using the same two counters regardless of input length?|What describes reading each event once?|What property means splitting the same events differently preserves the answer?

py3-14
data dictionary|test suite|README|What defines the meaning and unit of each field?|What contains repeatable checks for expected results?|Which file usually explains how to rerun the project?
COUNT(value)|COUNT(*)|SUM(value)|Which SQL expression counts only observed values?|Which counts every row including those with missing values?|Which adds non-null amounts?
zero valid count|positive valid count with zero total|positive valid count with positive total|What describes a group containing only missing entries?|What describes a group with one measured zero?|What describes a group containing 4 and one missing entry?

variables
variable|literal|expression|What name refers to a stored value?|What is 25 written directly in a script?|What is sessions * minutes as a whole?
=|==|*|What assigns a value to a name?|What compares two values for equality?|What multiplies duration by session count?
minutes per session|session count|total minutes|What does 25 represent in the worked example?|What does 3 represent in the example?|What quantity does their product measure?

lists
square brackets|commas|index|Which symbols enclose a list literal?|What separates adjacent items in a list literal?|What identifies a position in the list?
sum|len|max|What adds all session lengths?|What counts the sessions?|What finds the longest duration?
minutes // 60|minutes % 60|minutes / 60|What gives whole hours for nonnegative integer minutes?|What gives leftover minutes?|What gives hours including a fractional part?

decisions
if|else|elif|What starts a decision?|What runs when all earlier conditions fail?|What can add another condition before the fallback?
>=|>|==|What comparison means at least the goal?|What comparison requires exceeding the goal?|What comparison tests an exact match?
convert hours to minutes|compare total with goal|subtract total from goal|What puts both quantities in matching units?|What decides whether the target was reached?|What computes remaining time when below target?

loops
initialize|iterate|increment|What sets a counter to its starting value?|What visits the sessions one by one?|What increases a count by one?
25|30|45|Which example duration falls below the threshold?|Which lies exactly on it?|Which exceeds it by fifteen minutes?
before the loop|inside the condition|after the loop|Where should the counter start at zero?|Where should a matching session add one?|Where should the final answer print just once?

functions
parameter|argument|return|What names an expected input in a function header?|What value is passed when the function is called?|What keyword sends a result to the caller?
sum|subtract|max|What operation totals session lengths?|What operation finds the gap between goal and total?|What function chooses the larger of zero and the gap?
positive|zero|negative|What sign does goal minus total have below the goal?|What is the gap at the exact goal?|What sign would the unadjusted gap have above the goal?

planner
input|calculation|output|Which stage collects a list of study times?|Which stage determines total minutes?|Which stage displays a summary to the learner?
sum(times)|divmod(total, 60)|max(0, goal-total)|Which expression aggregates sessions?|Which returns hours and remaining minutes together?|Which prevents negative time remaining?
empty week|exact match|above target|Which test uses no sessions?|Which test uses exactly the required minutes?|Which test checks that extra study produces no negative time?

median
mean|median|mode|Which statistic divides the sum by the count?|Which measures the middle of ordered data?|Which identifies the most frequent value?
sort the values|select the middle value|average the middle pair|What common first step prepares unsorted data for a manual median?|What comes next for an odd number of observations?|What comes next for an even number?
lower extreme|upper extreme|middle value|What is 2 in the ordered sample 2, 4, 90?|What is 90 in that sample?|What is 4 in that sample?

chart
line chart|bar chart|scatter plot|Which connects successive time points?|Which compares totals across named categories?|Which plots paired numeric observations to explore association?
title|axis label|legend|What states the chart's overall subject?|What explains the units along a scale?|What identifies multiple colored series?
histogram|table|pie chart|What groups measurements into numeric intervals?|What displays exact numbers in rows and columns?|What shows parts of a whole as circular slices?

research
population|exposure|outcome|Which term names the group being studied?|Which term describes a factor participants experience?|Which term describes the measured result?
aim|method|result|What states what the researchers wanted to learn?|What describes how evidence was gathered?|What reports the observations?
word count recalled|break schedule|fixed study time|What can measure memory performance?|What can researchers vary to test the effect of breaks?|What keeps learning duration comparable between groups?

change
increase|decrease|no change|What describes a rise from 40 to 50?|What describes a fall from 50 to 40?|What describes 40 in both periods?
increased by|increased to|increased from|Which phrase introduces the amount of growth?|Which introduces the final level?|Which introduces the original level?
на 20%|до 20%|с 20%|Which Russian phrase means by twenty percent after выросло?|Which means to twenty percent?|Which means from twenty percent?
"""

EXTRA = {
    "variables": "Which is a descriptive Python name for a duration?|session_minutes|session-minutes|2minutes",
    "lists": "Which index gives the last item in a nonempty list?|-1|0|len(items)",
    "decisions": "Which Python type represents a comparison result?|bool|str|list",
    "loops": "Which loop header visits each duration in times?|for t in times:|for times:|loop t in times:",
    "functions": "What is the normal scope of a name assigned inside a function?|local|global|shared across modules",
    "planner": "What should a weekly report show when the learner exceeds the goal?|zero remaining|negative remaining|the original goal remaining",
    "median": "Which is usually less sensitive to one extreme high value?|median|mean|range",
    "chart": "Where should a standard bar chart's value axis usually start?|zero|the smallest measured value|the group average",
    "research": "Which makes a comparison fairer?|same memory test|different scoring scales|unrecorded study time",
    "change": "What is the base for a percentage increase?|original value|final value|difference alone",
}


def banks():
    result = {}
    for block in BANK.strip().split("\n\n"):
        name, *groups = block.splitlines()
        rows = []
        for group in groups:
            a, b, c, *prompts = group.split("|")
            choices = [a, b, c]
            for i, prompt in enumerate(prompts):
                rows.append("|".join([prompt] + choices[i:] + choices[:i]))
        # Mix the three themes instead of showing the same options side by side.
        result[name] = "\n".join(rows[i] for i in [0, 4, 8, 3, 7, 2, 6, 1, 5])
    return result


QUESTIONS = banks()

ORIGINAL = {
    "75aeac43766a749cf33a7e290981417a": {"variables","lists","decisions","loops","functions","planner"},
    "98d2838a94524bd8085f87532fc79df0": {"median","chart"},
    "18e6cbc6ff106a178ac66c8201ec542e": {"research","change"},
}


def full_quiz(row):
    slug = row["slug"]
    if slug not in QUESTIONS:
        return row["quiz"]
    return row["quiz"] + "\n" + QUESTIONS[slug]


def upgrade(t):
    """Expand only known stock lessons. Leave custom quizzes and progress alone."""
    from contextlib import closing
    from sql_params import postgres_sql
    from course_quiz import parse

    receipt = identity("theory-1")
    if t.one("SELECT 1 FROM audit WHERE id=?", (receipt,)):
        return False
    stock = {identity(row["slug"]): row for rows in TRACK.values() for row in rows}
    updates, inserts = [], []
    for lesson in t.all("""SELECT l.id, m.cid, l.video, f.content FROM lessons l
            JOIN modules m ON m.id=l.mid LEFT JOIN files f ON f.lid=l.id AND f.kind='assessment'
            WHERE l.video LIKE 'clip:%' AND l.question<>''"""):
        lid = lesson["id"]
        slug = lesson["video"][5:]
        row = stock.get(lid)
        if row and row["slug"] == slug and row["quiz"] == lesson["content"] and slug in QUESTIONS:
            text = full_quiz(row)
            parse(text)
            updates.append((text, lid, row["quiz"]))
        elif slug in ORIGINAL.get(lesson["cid"], ()) and lesson["content"] is None:
            text = EXTRA[slug] + "\n" + QUESTIONS[slug]
            parse(text)
            inserts.append((lid, text))
    with closing(t.conn.cursor()) as cur:
        for sql, rows in [
            ("UPDATE files SET content=? WHERE lid=? AND kind='assessment' AND content=?", updates),
            ("INSERT INTO files VALUES(?,'assessment','text/plain',?) ON CONFLICT DO NOTHING", inserts),
        ]:
            if rows:
                cur.executemany(postgres_sql(sql)[0] if t.pg else sql, rows)
    t.run("INSERT INTO audit VALUES(?,?,?,?,?)",
          (receipt, "system", "install theory quizzes", f"{len(updates)} expanded, {len(inserts)} new", now()))
    return True
