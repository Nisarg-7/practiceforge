"""Correct Python solutions, one per seeded problem. Used only by tests, never shipped to users."""

SOLUTIONS: dict[str, str] = {
    "Add Two Numbers": (
        "a, b = map(int, input().split())\n"
        "print(a + b)\n"
    ),
    "Reverse a String": "print(input()[::-1])\n",
    "Even or Odd": 'print("EVEN" if int(input()) % 2 == 0 else "ODD")\n',
    "Maximum of a List": (
        "input()\n"
        "print(max(map(int, input().split())))\n"
    ),
    "Palindrome Check": (
        "s = input()\n"
        'print("YES" if s == s[::-1] else "NO")\n'
    ),
    "Two Sum (indices)": (
        "input()\n"
        "nums = list(map(int, input().split()))\n"
        "target = int(input())\n"
        "seen = {}\n"
        "for i, x in enumerate(nums):\n"
        "    if target - x in seen:\n"
        "        print(seen[target - x], i)\n"
        "        break\n"
        "    seen[x] = i\n"
    ),
    "FizzBuzz": (
        "n = int(input())\n"
        "for i in range(1, n + 1):\n"
        '    print("FizzBuzz" if i % 15 == 0 else "Fizz" if i % 3 == 0 else "Buzz" if i % 5 == 0 else i)\n'
    ),
    "Valid Parentheses": (
        "s = input()\n"
        'pairs = {")": "(", "]": "[", "}": "{"}\n'
        "stack = []\n"
        "ok = True\n"
        "for ch in s:\n"
        "    if ch in pairs:\n"
        "        if not stack or stack.pop() != pairs[ch]:\n"
        "            ok = False\n"
        "            break\n"
        "    else:\n"
        "        stack.append(ch)\n"
        'print("YES" if ok and not stack else "NO")\n'
    ),
    "Longest Substring Without Repeats": (
        "s = input()\n"
        "best = start = 0\n"
        "last = {}\n"
        "for i, ch in enumerate(s):\n"
        "    if ch in last and last[ch] >= start:\n"
        "        start = last[ch] + 1\n"
        "    last[ch] = i\n"
        "    best = max(best, i - start + 1)\n"
        "print(best)\n"
    ),
    "Climbing Stairs": (
        "n = int(input())\n"
        "a, b = 1, 1\n"
        "for _ in range(n):\n"
        "    a, b = b, a + b\n"
        "print(a)\n"
    ),
}