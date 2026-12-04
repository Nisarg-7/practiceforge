"""Sample problems for the local demo. Input is read from stdin, output goes to stdout.

Each test is (input_data, expected_output, is_hidden). Outputs have no trailing newline;
the grader compares outputs after trimming whitespace at the ends.
"""

from app.models.problem import Difficulty

E, M = Difficulty.EASY, Difficulty.MEDIUM

PROBLEMS: list[dict] = [
    {
        "title": "Add Two Numbers",
        "difficulty": E,
        "topics": ["math", "input"],
        "statement": (
            "## Task\nRead two integers on one line and print their **sum**.\n\n"
            "## Input\nTwo integers separated by a space.\n\n## Output\nOne integer.\n\n"
            "## Example\nInput: `1 2`  Output: `3`"
        ),
        "tests": [
            ("1 2", "3", False),
            ("10 20", "30", False),
            ("-5 5", "0", True),
            ("1000000 2000000", "3000000", True),
            ("-7 -8", "-15", True),
        ],
    },
    {
        "title": "Reverse a String",
        "difficulty": E,
        "topics": ["strings"],
        "statement": (
            "## Task\nRead one line and print it **reversed** (character by character).\n\n"
            "## Example\nInput: `hello`  Output: `olleh`"
        ),
        "tests": [
            ("hello", "olleh", False),
            ("Python", "nohtyP", False),
            ("a", "a", True),
            ("racecar level", "level racecar", True),
            ("ab cd", "dc ba", True),
        ],
    },
    {
        "title": "Even or Odd",
        "difficulty": E,
        "topics": ["math", "conditionals"],
        "statement": (
            "## Task\nRead one integer. Print `EVEN` if it is even, otherwise `ODD`.\n\n"
            "## Example\nInput: `7`  Output: `ODD`"
        ),
        "tests": [
            ("4", "EVEN", False),
            ("7", "ODD", False),
            ("0", "EVEN", True),
            ("-3", "ODD", True),
            ("1000001", "ODD", True),
            ("-10", "EVEN", True),
        ],
    },
    {
        "title": "Maximum of a List",
        "difficulty": E,
        "topics": ["arrays"],
        "statement": (
            "## Task\nThe first line is `n`, the second line has `n` integers. Print the largest.\n\n"
            "## Example\nInput:\n```\n5\n3 9 2 7 1\n```\nOutput: `9`"
        ),
        "tests": [
            ("5\n3 9 2 7 1", "9", False),
            ("3\n-5 -2 -9", "-2", False),
            ("1\n42", "42", True),
            ("4\n0 0 0 0", "0", True),
            ("6\n1 2 3 4 5 100", "100", True),
        ],
    },
    {
        "title": "Palindrome Check",
        "difficulty": E,
        "topics": ["strings"],
        "statement": (
            "## Task\nRead one lowercase word. Print `YES` if it reads the same backwards, else `NO`.\n\n"
            "## Example\nInput: `level`  Output: `YES`"
        ),
        "tests": [
            ("level", "YES", False),
            ("hello", "NO", False),
            ("a", "YES", True),
            ("abba", "YES", True),
            ("abca", "NO", True),
            ("madam", "YES", True),
        ],
    },
    {
        "title": "Two Sum (indices)",
        "difficulty": E,
        "topics": ["arrays", "hash-map"],
        "statement": (
            "## Task\nLine 1: `n`. Line 2: `n` integers. Line 3: a target.\n"
            "Exactly one pair of different positions adds up to the target. "
            "Print the two **0-based** indices `i j` with `i < j`.\n\n"
            "## Example\nInput:\n```\n4\n2 7 11 15\n9\n```\nOutput: `0 1`"
        ),
        "tests": [
            ("4\n2 7 11 15\n9", "0 1", False),
            ("3\n3 2 4\n6", "1 2", False),
            ("2\n3 3\n6", "0 1", True),
            ("5\n-1 -2 -3 -4 -5\n-8", "2 4", True),
            ("6\n1 5 9 14 20 3\n17", "3 5", True),
        ],
    },
    {
        "title": "FizzBuzz",
        "difficulty": E,
        "topics": ["math", "loops"],
        "statement": (
            "## Task\nRead `N`. For each number 1..N print on its own line: `FizzBuzz` if divisible by "
            "3 and 5, `Fizz` if divisible by 3, `Buzz` if divisible by 5, otherwise the number."
        ),
        "tests": [
            ("5", "1\n2\nFizz\n4\nBuzz", False),
            ("15", "1\n2\nFizz\n4\nBuzz\nFizz\n7\n8\nFizz\nBuzz\n11\nFizz\n13\n14\nFizzBuzz", False),
            ("1", "1", True),
            ("3", "1\n2\nFizz", True),
            (
                "20",
                "1\n2\nFizz\n4\nBuzz\nFizz\n7\n8\nFizz\nBuzz\n11\nFizz\n13\n14\nFizzBuzz\n16\n17\nFizz\n19\nBuzz",
                True,
            ),
        ],
    },
    {
        "title": "Valid Parentheses",
        "difficulty": M,
        "topics": ["stack", "strings"],
        "statement": (
            "## Task\nRead a string made only of `()[]{}`. Print `YES` if every bracket is closed in the "
            "correct order, else `NO`.\n\n## Example\nInput: `([)]`  Output: `NO`"
        ),
        "tests": [
            ("()[]{}", "YES", False),
            ("(]", "NO", False),
            ("{[()]}", "YES", True),
            ("(((", "NO", True),
            ("([)]", "NO", True),
            (")(", "NO", True),
            ("([]){}", "YES", True),
        ],
    },
    {
        "title": "Longest Substring Without Repeats",
        "difficulty": M,
        "topics": ["strings", "sliding-window"],
        "statement": (
            "## Task\nRead one string. Print the length of its longest substring with **no repeated "
            "character**.\n\n## Example\nInput: `abcabcbb`  Output: `3`"
        ),
        "tests": [
            ("abcabcbb", "3", False),
            ("bbbbb", "1", False),
            ("pwwkew", "3", True),
            ("a", "1", True),
            ("abcdef", "6", True),
            ("dvdf", "3", True),
            ("abba", "2", True),
        ],
    },
    {
        "title": "Climbing Stairs",
        "difficulty": M,
        "topics": ["dynamic-programming", "math"],
        "statement": (
            "## Task\nYou climb `n` stairs, taking 1 or 2 steps at a time. Read `n` (1 to 45) and print "
            "how many distinct ways there are.\n\n## Example\nInput: `3`  Output: `3`"
        ),
        "tests": [
            ("3", "3", False),
            ("5", "8", False),
            ("1", "1", True),
            ("10", "89", True),
            ("20", "10946", True),
            ("45", "1836311903", True),
        ],
    },
]