from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Callable

EquivFn = Callable[[str, str, str], bool]


@dataclass(frozen=True)
class SeedOracle:
    problem_key: str
    match_names: tuple[str, ...]
    param_count: int
    python_code: str
    curated_tests: tuple[str, ...]
    type_hint_check: str = ""  # Optional guard to disambiguate e.g. isPalindrome(int) vs (str)
    equiv_fn: EquivFn | None = None


def _norm(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (name or "").lower())


def _equiv_longest_palindrome(stdin_line: str, expected_json: str, actual_json: str) -> bool:
    try:
        s = json.loads(stdin_line)[0]
        exp = json.loads(expected_json)
        act = json.loads(actual_json)
    except Exception:
        return False
    return (
        isinstance(act, str)
        and len(act) == len(exp)
        and act == act[::-1]
        and act in s
    )


def _equiv_two_sum(stdin_line: str, _expected_json: str, actual_json: str) -> bool:
    try:
        nums, target = json.loads(stdin_line)
        act = json.loads(actual_json)
    except Exception:
        return False
    if not isinstance(act, list) or len(act) != 2:
        return False
    i, j = act
    if not (isinstance(i, int) and isinstance(j, int) and not isinstance(i, bool) and not isinstance(j, bool)):
        return False
    return i != j and 0 <= i < len(nums) and 0 <= j < len(nums) and nums[i] + nums[j] == target


def _is_int_type(type_str: str) -> bool:
    t = (type_str or "").lower()
    return any(tok in t for tok in ("int", "long")) and "list" not in t and "vector" not in t


def _is_str_type(type_str: str) -> bool:
    t = (type_str or "").lower()
    return ("str" in t or "string" in t) and "list" not in t and "vector" not in t


SEED_ORACLES: tuple[SeedOracle, ...] = (
    SeedOracle(
        problem_key="lc_is_additive_number",
        match_names=("isadditivenumber", "additivenumber"),
        param_count=1,
        python_code=(
            "import json\n"
            "def validate(raw: str) -> bool:\n"
            "    try:\n"
            "        args = json.loads(raw)\n"
            "    except Exception:\n"
            "        return False\n"
            "    if not isinstance(args, list) or len(args) != 1:\n"
            "        return False\n"
            "    s = args[0]\n"
            "    return isinstance(s, str) and 1 <= len(s) <= 35 and s.isdigit()\n"
            "def solve(raw: str) -> str:\n"
            "    s = json.loads(raw)[0]\n"
            "    n = len(s)\n"
            "    def ok(a: int, b: int, pos: int) -> bool:\n"
            "        if pos == n:\n"
            "            return True\n"
            "        target = str(a + b)\n"
            "        if not s.startswith(target, pos):\n"
            "            return False\n"
            "        return ok(b, a + b, pos + len(target))\n"
            "    ans = False\n"
            "    for i in range(1, n):\n"
            "        if i > 1 and s[0] == '0':\n"
            "            break\n"
            "        a = int(s[:i])\n"
            "        for j in range(i + 1, n):\n"
            "            if j - i > 1 and s[i] == '0':\n"
            "                break\n"
            "            b = int(s[i:j])\n"
            "            if ok(a, b, j):\n"
            "                ans = True\n"
            "                break\n"
            "        if ans:\n"
            "            break\n"
            "    return json.dumps(ans, separators=(',', ':'))\n"
        ),
        curated_tests=(
            '["112358"]',
            '["199100199"]',
            '["1023"]',
            '["101"]',
            '["000"]',
            '["0235813"]',
            '["1203"]',
            '["12"]',
            '["12122436"]',
            '["199001200"]',
        ),
    ),
    SeedOracle(
        problem_key="lc_longest_palindrome",
        match_names=("longestpalindrome", "longestpalindromicsubstring"),
        param_count=1,
        python_code=(
            "import json\n"
            "def validate(raw: str) -> bool:\n"
            "    try:\n"
            "        args = json.loads(raw)\n"
            "    except Exception:\n"
            "        return False\n"
            "    return isinstance(args, list) and len(args) == 1 and isinstance(args[0], str) and 1 <= len(args[0]) <= 1000\n"
            "def solve(raw: str) -> str:\n"
            "    s = json.loads(raw)[0]\n"
            "    best_l, best_r = 0, 1\n"
            "    n = len(s)\n"
            "    for c in range(n):\n"
            "        for l, r in ((c, c), (c, c + 1)):\n"
            "            while l >= 0 and r < n and s[l] == s[r]:\n"
            "                if r - l + 1 > best_r - best_l:\n"
            "                    best_l, best_r = l, r + 1\n"
            "                l -= 1\n"
            "                r += 1\n"
            "    return json.dumps(s[best_l:best_r], separators=(',', ':'))\n"
        ),
        curated_tests=(
            '["cbbd"]',
            '["a"]',
            '["aa"]',
            '["ab"]',
            '["babad"]',
            '["racecar"]',
            '["forgeeksskeegfor"]',
            '["abbc"]',
            '["ccc"]',
            '["xyzzyx1"]',
        ),
        equiv_fn=_equiv_longest_palindrome,
    ),
    SeedOracle(
        problem_key="lc_two_sum",
        match_names=("twosum",),
        param_count=2,
        python_code=(
            "import json\n"
            "def validate(raw: str) -> bool:\n"
            "    try:\n"
            "        args = json.loads(raw)\n"
            "    except Exception:\n"
            "        return False\n"
            "    return isinstance(args, list) and len(args) == 2 and isinstance(args[0], list) and isinstance(args[1], int)\n"
            "def solve(raw: str) -> str:\n"
            "    nums, target = json.loads(raw)\n"
            "    seen = {}\n"
            "    for i, x in enumerate(nums):\n"
            "        need = target - x\n"
            "        if need in seen:\n"
            "            return json.dumps([seen[need], i], separators=(',', ':'))\n"
            "        seen[x] = i\n"
            "    return json.dumps([], separators=(',', ':'))\n"
        ),
        curated_tests=(
            '[[2,7,11,15],9]',
            '[[3,2,4],6]',
            '[[3,3],6]',
            '[[-3,4,3,90],0]',
            '[[0,4,3,0],0]',
            '[[-1,-2,-3,-4,-5],-8]',
        ),
        equiv_fn=_equiv_two_sum,
    ),
    SeedOracle(
        problem_key="lc_valid_parentheses",
        match_names=("isvalid", "validparentheses"),
        param_count=1,
        python_code=(
            "import json\n"
            "def validate(raw: str) -> bool:\n"
            "    try:\n"
            "        args = json.loads(raw)\n"
            "    except Exception:\n"
            "        return False\n"
            "    return isinstance(args, list) and len(args) == 1 and isinstance(args[0], str) and all(c in '()[]{}' for c in args[0])\n"
            "def solve(raw: str) -> str:\n"
            "    s = json.loads(raw)[0]\n"
            "    st = []\n"
            "    pair = {')': '(', ']': '[', '}': '{'}\n"
            "    for c in s:\n"
            "        if c in pair:\n"
            "            if not st or st[-1] != pair[c]:\n"
            "                return 'false'\n"
            "            st.pop()\n"
            "        else:\n"
            "            st.append(c)\n"
            "    return json.dumps(not st, separators=(',', ':'))\n"
        ),
        curated_tests=('["()"]', '["()[]{}"]', '["(]"]', '["([)]"]', '["{[]}"]', '["("]', '[")"]', '["((("]', '[""]'),
    ),
    SeedOracle(
        problem_key="lc_max_subarray",
        match_names=("maxsubarray",),
        param_count=1,
        python_code=(
            "import json\n"
            "def validate(raw: str) -> bool:\n"
            "    try:\n"
            "        args = json.loads(raw)\n"
            "    except Exception:\n"
            "        return False\n"
            "    return isinstance(args, list) and len(args) == 1 and isinstance(args[0], list) and len(args[0]) >= 1\n"
            "def solve(raw: str) -> str:\n"
            "    nums = json.loads(raw)[0]\n"
            "    cur = best = nums[0]\n"
            "    for x in nums[1:]:\n"
            "        cur = max(x, cur + x)\n"
            "        best = max(best, cur)\n"
            "    return json.dumps(best, separators=(',', ':'))\n"
        ),
        curated_tests=(
            '[[-2,1,-3,4,-1,2,1,-5,4]]',
            '[[1]]',
            '[[5,4,-1,7,8]]',
            '[[-5,-2,-9,-1]]',
            '[[-1]]',
            '[[0,0,0]]',
        ),
    ),
    SeedOracle(
        problem_key="lc_climb_stairs",
        match_names=("climbstairs",),
        param_count=1,
        python_code=(
            "import json\n"
            "def validate(raw: str) -> bool:\n"
            "    try:\n"
            "        args = json.loads(raw)\n"
            "    except Exception:\n"
            "        return False\n"
            "    return isinstance(args, list) and len(args) == 1 and isinstance(args[0], int) and 1 <= args[0] <= 45\n"
            "def solve(raw: str) -> str:\n"
            "    n = json.loads(raw)[0]\n"
            "    a, b = 1, 1\n"
            "    for _ in range(n - 1):\n"
            "        a, b = b, a + b\n"
            "    return json.dumps(b, separators=(',', ':'))\n"
        ),
        curated_tests=('[1]', '[2]', '[3]', '[4]', '[5]', '[10]', '[45]'),
    ),
    SeedOracle(
        problem_key="lc_longest_unique_substring",
        match_names=("lengthoflongestsubstring",),
        param_count=1,
        python_code=(
            "import json\n"
            "def validate(raw: str) -> bool:\n"
            "    try:\n"
            "        args = json.loads(raw)\n"
            "    except Exception:\n"
            "        return False\n"
            "    return isinstance(args, list) and len(args) == 1 and isinstance(args[0], str)\n"
            "def solve(raw: str) -> str:\n"
            "    s = json.loads(raw)[0]\n"
            "    last = {}\n"
            "    left = best = 0\n"
            "    for r, ch in enumerate(s):\n"
            "        if ch in last and last[ch] >= left:\n"
            "            left = last[ch] + 1\n"
            "        last[ch] = r\n"
            "        best = max(best, r - left + 1)\n"
            "    return json.dumps(best, separators=(',', ':'))\n"
        ),
        curated_tests=('["abcabcbb"]', '["bbbbb"]', '["pwwkew"]', '[""]', '[" "]', '["abba"]', '["dvdf"]'),
    ),
    SeedOracle(
        problem_key="lc_palindrome_number",
        match_names=("ispalindrome", "palindromenumber"),
        param_count=1,
        type_hint_check="int",
        python_code=(
            "import json\n"
            "def validate(raw: str) -> bool:\n"
            "    try:\n"
            "        args = json.loads(raw)\n"
            "    except Exception:\n"
            "        return False\n"
            "    return isinstance(args, list) and len(args) == 1 and isinstance(args[0], int) and not isinstance(args[0], bool)\n"
            "def solve(raw: str) -> str:\n"
            "    x = json.loads(raw)[0]\n"
            "    ans = x >= 0 and str(x) == str(x)[::-1]\n"
            "    return json.dumps(ans, separators=(',', ':'))\n"
        ),
        curated_tests=('[121]', '[-121]', '[10]', '[0]', '[1]', '[1221]', '[12321]', '[1000021]'),
    ),
    SeedOracle(
        problem_key="lc_valid_palindrome_str",
        match_names=("ispalindrome", "validpalindrome"),
        param_count=1,
        type_hint_check="str",
        python_code=(
            "import json\n"
            "def validate(raw: str) -> bool:\n"
            "    try:\n"
            "        args = json.loads(raw)\n"
            "    except Exception:\n"
            "        return False\n"
            "    return isinstance(args, list) and len(args) == 1 and isinstance(args[0], str)\n"
            "def solve(raw: str) -> str:\n"
            "    s = ''.join(c.lower() for c in json.loads(raw)[0] if c.isalnum())\n"
            "    return json.dumps(s == s[::-1], separators=(',', ':'))\n"
        ),
        curated_tests=('["A man, a plan, a canal: Panama"]', '["race a car"]', '[" "]', '["0P"]', '["ab_a"]', '["a."]'),
    ),
    SeedOracle(
        problem_key="lc_coin_change",
        match_names=("coinchange",),
        param_count=2,
        python_code=(
            "import json\n"
            "def validate(raw: str) -> bool:\n"
            "    try:\n"
            "        args = json.loads(raw)\n"
            "    except Exception:\n"
            "        return False\n"
            "    return isinstance(args, list) and len(args) == 2 and isinstance(args[0], list) and isinstance(args[1], int) and args[1] >= 0\n"
            "def solve(raw: str) -> str:\n"
            "    coins, amount = json.loads(raw)\n"
            "    inf = amount + 1\n"
            "    dp = [inf] * (amount + 1)\n"
            "    dp[0] = 0\n"
            "    for a in range(1, amount + 1):\n"
            "        for c in coins:\n"
            "            if 0 < c <= a and dp[a - c] + 1 < dp[a]:\n"
            "                dp[a] = dp[a - c] + 1\n"
            "    ans = -1 if dp[amount] == inf else dp[amount]\n"
            "    return json.dumps(ans, separators=(',', ':'))\n"
        ),
        curated_tests=(
            '[[1,2,5],11]',
            '[[2],3]',
            '[[1],0]',
            '[[186,419,83,408],6249]',
            '[[2,5,10,1],27]',
            '[[3,5],1]',
        ),
    ),
    SeedOracle(
        problem_key="lc_max_profit",
        match_names=("maxprofit",),
        param_count=1,
        python_code=(
            "import json\n"
            "def validate(raw: str) -> bool:\n"
            "    try:\n"
            "        args = json.loads(raw)\n"
            "    except Exception:\n"
            "        return False\n"
            "    return isinstance(args, list) and len(args) == 1 and isinstance(args[0], list) and len(args[0]) >= 1\n"
            "def solve(raw: str) -> str:\n"
            "    prices = json.loads(raw)[0]\n"
            "    mn = prices[0]\n"
            "    best = 0\n"
            "    for p in prices[1:]:\n"
            "        if p < mn:\n"
            "            mn = p\n"
            "        elif p - mn > best:\n"
            "            best = p - mn\n"
            "    return json.dumps(best, separators=(',', ':'))\n"
        ),
        curated_tests=('[[7,1,5,3,6,4]]', '[[7,6,4,3,1]]', '[[1]]', '[[2,4,1]]', '[[3,3,3]]'),
    ),
    SeedOracle(
        problem_key="lc_contains_duplicate",
        match_names=("containsduplicate",),
        param_count=1,
        python_code=(
            "import json\n"
            "def validate(raw: str) -> bool:\n"
            "    try:\n"
            "        args = json.loads(raw)\n"
            "    except Exception:\n"
            "        return False\n"
            "    return isinstance(args, list) and len(args) == 1 and isinstance(args[0], list)\n"
            "def solve(raw: str) -> str:\n"
            "    nums = json.loads(raw)[0]\n"
            "    return json.dumps(len(set(nums)) != len(nums), separators=(',', ':'))\n"
        ),
        curated_tests=('[[1,2,3,1]]', '[[1,2,3,4]]', '[[]]', '[[0]]', '[[-1,-1]]'),
    ),
    SeedOracle(
        problem_key="lc_valid_anagram",
        match_names=("isanagram", "validanagram"),
        param_count=2,
        python_code=(
            "import json\n"
            "def validate(raw: str) -> bool:\n"
            "    try:\n"
            "        args = json.loads(raw)\n"
            "    except Exception:\n"
            "        return False\n"
            "    return isinstance(args, list) and len(args) == 2 and isinstance(args[0], str) and isinstance(args[1], str)\n"
            "def solve(raw: str) -> str:\n"
            "    s, t = json.loads(raw)\n"
            "    return json.dumps(sorted(s) == sorted(t), separators=(',', ':'))\n"
        ),
        curated_tests=('["anagram","nagaram"]', '["rat","car"]', '["a","ab"]', '["",""]', '["aab","aba"]'),
    ),
)


def match_seed_oracle(
    method_name: str,
    param_types: list[str],
    problem_id: str = "",
) -> SeedOracle | None:
    """Match a classic LeetCode problem by method/problem name, arity, and optional type check."""
    candidates = {_norm(method_name), _norm(problem_id)} - {""}
    if not candidates:
        return None
    for seed in SEED_ORACLES:
        if not any(c in seed.match_names for c in candidates):
            continue
        if len(param_types) != seed.param_count:
            continue
        if seed.type_hint_check == "int" and param_types and not _is_int_type(param_types[0]):
            continue
        if seed.type_hint_check == "str" and param_types and not _is_str_type(param_types[0]):
            continue
        return seed
    return None