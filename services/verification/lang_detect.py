from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, Field

RUNNABLE_LANGUAGES = frozenset({"c", "cpp", "java", "javascript", "python"})

LANGUAGE_REGISTRY: dict[str, dict[str, Any]] = {
    "python": {"display_name": "Python", "runnable": True, "compiler_id": "python-3.12"},
    "cpp": {"display_name": "C++", "runnable": True, "compiler_id": "g++-17"},
    "java": {"display_name": "Java", "runnable": True, "compiler_id": "openjdk-17"},
    "javascript": {"display_name": "JavaScript", "runnable": True, "compiler_id": "node-20"},
    "typescript": {"display_name": "TypeScript", "runnable": False, "compiler_id": "tsc-node"},
    "c": {"display_name": "C", "runnable": True, "compiler_id": "gcc-c17"},
    "go": {"display_name": "Go", "runnable": False, "compiler_id": "go-1.22"},
    "rust": {"display_name": "Rust", "runnable": False, "compiler_id": "rustc-1.78"},
    "sql": {"display_name": "SQL", "runnable": False, "compiler_id": "sqlite-3"},
}

_ALIASES: dict[str, str] = {
    "": "auto",
    "auto": "auto",
    "auto-detect": "auto",
    "autodetect": "auto",
    "py": "python",
    "python3": "python",
    "python2": "python",
    "c++": "cpp",
    "cc": "cpp",
    "cxx": "cpp",
    "hpp": "cpp",
    "js": "javascript",
    "node": "javascript",
    "mjs": "javascript",
    "ts": "typescript",
    "tsx": "typescript",
    "golang": "go",
    "rs": "rust",
    "sqlite": "sql",
    "mysql": "sql",
    "postgres": "sql",
    "postgresql": "sql",
}

_MIN_SCORE_THRESHOLD = 2.0


class LanguageDetection(BaseModel):
    language: str
    display_name: str
    confidence: Literal["high", "medium", "low"]
    score: float
    runnable: bool
    reason: str
    scores: dict[str, float] = Field(default_factory=dict)


def normalize_language_hint(raw: str | None) -> str:
    key = (raw or "").strip().lower()
    return _ALIASES.get(key, key)


def _strip_comments_and_strings(code: str) -> str:
    """Light comment/string stripper keeping preprocessor lines and structural tokens intact."""
    # Remove C/JS block comments /* ... */
    text = re.sub(r"/\*.*?\*/", " ", code, flags=re.DOTALL)
    out_lines: list[str] = []
    for line in text.splitlines():
        s = line.lstrip()
        if s.startswith("//") or s.startswith("--"):
            continue
        if s.startswith("#") and not re.match(r"#\s*(?:include|define|ifdef|ifndef|pragma)\b", s):
            # Likely a Python/shell comment rather than a C/C++ preprocessor directive.
            continue
        # Strip inline // and -- comments outside simple quotes
        line = re.sub(r"(?<!:)//.*$", "", line)
        line = re.sub(r"--.*$", "", line)
        # Replace string literal contents with empty quotes so SQL/code words inside strings don't skew scoring
        line = re.sub(r'"(?:\\.|[^"\\])*"', '""', line)
        line = re.sub(r"'(?:\\.|[^'\\])*'", "''", line)
        out_lines.append(line)
    return "\n".join(out_lines)


def _add(scores: dict[str, float], reasons: dict[str, list[str]], lang: str, weight: float, label: str) -> None:
    scores[lang] = scores.get(lang, 0.0) + weight
    reasons.setdefault(lang, []).append(label)


def _check_patterns(
    text: str,
    scores: dict[str, float],
    reasons: dict[str, list[str]],
    lang: str,
    rules: tuple[tuple[str, float, str, int], ...],
) -> None:
    for pattern, weight, label, flags in rules:
        if re.search(pattern, text, flags):
            _add(scores, reasons, lang, weight, label)


def detect_language(code: str) -> LanguageDetection:
    raw = (code or "").strip()
    if not raw:
        return LanguageDetection(
            language="unknown",
            display_name="Unknown",
            confidence="low",
            score=0.0,
            runnable=False,
            reason="Empty code.",
            scores={},
        )

    clean = _strip_comments_and_strings(raw)
    if not clean.strip():
        return LanguageDetection(
            language="unknown",
            display_name="Unknown",
            confidence="low",
            score=0.0,
            runnable=False,
            reason="Only comments or whitespace found.",
            scores={},
        )

    scores: dict[str, float] = {k: 0.0 for k in LANGUAGE_REGISTRY}
    reasons: dict[str, list[str]] = {}

    # Python signals
    _check_patterns(clean, scores, reasons, "python", (
        (r"(?m)^\s*(?:async\s+)?def\s+[A-Za-z_]\w*\s*\([^)]*\)\s*(?:->[^:]+)?:", 4.0, "def():", 0),
        (r"\bdef\s+[A-Za-z_]\w*\s*\(\s*self\b", 3.5, "def(self)", 0),
        (r"(?m)^\s*class\s+Solution\s*:", 4.0, "class Solution:", 0),
        (r"(?m)^\s*elif\b[^:]*:", 3.0, "elif", 0),
        (r"(?m)^\s*(?:from\s+\w[\w.]*\s+import|import\s+\w[\w.]*)", 2.5, "import", 0),
        (r"\bprint\s*\(", 2.0, "print()", 0),
        (r"\binput\s*\(", 2.5, "input()", 0),
        (r"\b(?:List|Dict|Set|Tuple|Optional)\s*\[", 2.5, "typing[]", 0),
        (r"\b(?:None|True|False)\b", 1.5, "None/True/False", 0),
        (r"\brange\s*\(|\blen\s*\(", 1.0, "range/len", 0),
        (r"(?m)^\s*(?:if|for|while|else)\b[^;{}]*:\s*$", 1.5, "colon-block", 0),
    ))

    # C++ signals
    _check_patterns(clean, scores, reasons, "cpp", (
        (r"#\s*include\s*<\s*(?:iostream|vector|string|algorithm|bits/stdc\+\+\.h|unordered_map|unordered_set|map|set|queue|stack|deque|cmath|climits|numeric|sstream)\s*>", 5.5, "C++ header", 0),
        (r"\busing\s+namespace\s+std\s*;", 5.0, "using namespace std", 0),
        (r"\bstd::\w+", 4.5, "std::", 0),
        (r"\b(?:cout|cin|cerr)\s*(?:<<|>>)", 4.0, "cin/cout", 0),
        (r"\b(?:vector|unordered_map|unordered_set|priority_queue|deque|pair)\s*<", 4.0, "STL template", 0),
        (r"\b(?:public|private|protected)\s*:", 4.0, "access label:", 0),
        (r"\bstring\s+[A-Za-z_]\w*", 2.8, "string var", 0),
        (r"\blong\s+long\b", 3.0, "long long", 0),
        (r"\b(?:stoi|stoll|to_string|push_back|emplace_back)\b", 3.0, "STL method", 0),
        (r"\b(?:int|signed)\s+main\s*\(", 2.0, "int main()", 0),
        (r"\bnullptr\b|->", 1.5, "nullptr/->", 0),
        (r"\bvector\s*<[^>]+>\s*&|\bstring\s*&", 3.0, "C++ ref param", 0),
    ))

    # C signals
    _check_patterns(clean, scores, reasons, "c", (
        (r"#\s*include\s*<\s*(?:stdio|stdlib|string|ctype|math|stdbool|stdint)\.h\s*>", 5.5, "C header", 0),
        (r"\b(?:printf|scanf|fprintf|fscanf|fgets|puts)\s*\(", 4.0, "printf/scanf", 0),
        (r"\b(?:malloc|calloc|realloc|free|sizeof)\s*\(", 3.0, "C mem", 0),
        (r"\b(?:int|void)\s+main\s*\(", 2.0, "main()", 0),
    ))

    # Java signals
    _check_patterns(clean, scores, reasons, "java", (
        (r"\bpublic\s+static\s+void\s+main\s*\(\s*String\b", 6.0, "Java main", 0),
        (r"\bSystem\.out\.(?:print|println|printf)\s*\(", 5.5, "System.out", 0),
        (r"(?m)^\s*import\s+java\.", 5.5, "import java.", 0),
        (r"\b(?:ArrayList|HashMap|HashSet|LinkedList|PriorityQueue|StringBuilder|Arrays)\s*(?:<|\.)", 4.5, "Java stdlib", 0),
        (r"\bpublic\s+class\s+[A-Za-z_]\w*", 4.0, "public class", 0),
        (r"\bpublic\s+(?!:)(?:static\s+)?(?:int|long|double|boolean|String|void|char|List|Map|Set)\b", 4.0, "Java public modifier", 0),
        (r"\b(?:boolean|String)\s+[A-Za-z_]\w*", 3.0, "Java type", 0),
        (r"\bint\s*\[\s*\]|\bString\s*\[\s*\]|\bchar\s*\[\s*\]", 3.5, "Java array[]", 0),
        (r"\b(?:extends|implements)\s+[A-Za-z_]\w*", 3.0, "extends/implements", 0),
        (r"\bnew\s+[A-Z]\w*\s*(?:<|\(|\[)", 2.5, "new Obj", 0),
        (r"\.(?:length|charAt|substring|equals)\b", 1.8, "Java member", 0),
    ))

    # JavaScript signals
    _check_patterns(clean, scores, reasons, "javascript", (
        (r"\bconsole\.(?:log|error|warn)\s*\(", 5.0, "console.log", 0),
        (r"\bprocess\.stdin\b|\brequire\s*\(\s*['\"]fs['\"]\s*\)", 5.5, "process.stdin", 0),
        (r"(?:===|!==)", 3.5, "===/!==", 0),
        (r"=>", 3.0, "arrow =>", 0),
        (r"\b(?:const|let|var)\s+[A-Za-z_$][\w$]*\s*=", 2.8, "const/let/var", 0),
        (r"\bfunction\s+[A-Za-z_$][\w$]*\s*\(", 3.0, "function", 0),
        (r"\b(?:module\.exports|require\s*\(|export\s+default)\b", 4.0, "JS module", 0),
        (r"\.push\s*\(|\.map\s*\(|\.filter\s*\(|\.forEach\s*\(", 1.5, "JS array method", 0),
    ))

    # TypeScript signals (builds on JS syntax + TS type annotations)
    _check_patterns(clean, scores, reasons, "typescript", (
        (r"\binterface\s+[A-Za-z_]\w*\s*\{", 5.5, "interface", 0),
        (r"\btype\s+[A-Za-z_]\w*\s*=", 4.0, "type alias", 0),
        (r":\s*(?:number|string|boolean|any|unknown|never|void)(?:\s*\[\s*\])?(?:\s*[=;,)=|\n]|$)", 5.5, "TS type annotation", 0),
        (r"\b(?:const|let|var)\s+[A-Za-z_$][\w$]*\s*:\s*[A-Za-z_]\w*", 4.0, "typed var", 0),
        (r"\bas\s+(?:const|number|string|boolean|any)\b", 3.0, "TS cast", 0),
    ))
    if scores["typescript"] >= 4.0 and scores["javascript"] > 0:
        scores["typescript"] += min(scores["javascript"] * 0.5, 2.5)

    # SQL signals
    _check_patterns(clean, scores, reasons, "sql", (
        (r"\bSELECT\b.+\bFROM\b", 6.0, "SELECT..FROM", re.IGNORECASE | re.DOTALL),
        (r"\bDELETE\s+FROM\b", 6.0, "DELETE FROM", re.IGNORECASE),
        (r"\bINSERT\s+INTO\b", 6.0, "INSERT INTO", re.IGNORECASE),
        (r"\bUPDATE\s+[A-Za-z_]\w*\s+SET\b", 6.0, "UPDATE..SET", re.IGNORECASE),
        (r"\bCREATE\s+(?:TABLE|VIEW|INDEX)\b", 5.5, "CREATE TABLE", re.IGNORECASE),
        (r"\b(?:GROUP\s+BY|ORDER\s+BY|INNER\s+JOIN|LEFT\s+JOIN|RIGHT\s+JOIN|HAVING)\b", 3.5, "SQL clause", re.IGNORECASE),
        (r"\bWHERE\b", 2.0, "WHERE", re.IGNORECASE),
        (r"\b(?:COUNT|SUM|AVG|MIN|MAX)\s*\(", 1.0, "SQL agg", re.IGNORECASE),
    ))

    # Go signals
    _check_patterns(clean, scores, reasons, "go", (
        (r"(?m)^\s*package\s+[a-z_]\w*\b", 6.0, "package", 0),
        (r"\bfmt\.(?:Print|Println|Printf|Scan|Sprintf)\s*\(", 5.5, "fmt.Print", 0),
        (r"(?m)^\s*func\s+[A-Za-z_]\w*\s*\(", 4.5, "func", 0),
        (r":=", 3.0, ":=", 0),
    ))

    # Rust signals
    _check_patterns(clean, scores, reasons, "rust", (
        (r"\bfn\s+main\s*\(\s*\)", 5.5, "fn main()", 0),
        (r"\bprintln!\s*\(|\beprintln!\s*\(|\bvec!\s*\[", 5.5, "Rust macro!", 0),
        (r"\blet\s+mut\s+[A-Za-z_]\w*", 5.0, "let mut", 0),
        (r"\bimpl\s+[A-Za-z_]\w*", 4.0, "impl", 0),
        (r"\bVec\s*<|\bHashMap\s*<|\bi32\b|\bi64\b|\busize\b", 3.5, "Rust type", 0),
        (r"\bfn\s+[A-Za-z_]\w*\s*\([^)]*\)\s*(?:->\s*[^\{]+)?\{", 3.5, "fn .. {}", 0),
    ))

    # Disambiguate Java `import java.*` vs Python `import`
    if re.search(r"(?m)^\s*import\s+java\.", clean) and scores["python"] > 0:
        scores["python"] = max(0.0, scores["python"] - 2.5)

    # Structural tie-breakers for brace/semicolon languages vs Python
    has_braces_semi = "{" in clean and "}" in clean and ";" in clean
    if has_braces_semi and scores["python"] > 0:
        scores["python"] = max(0.0, scores["python"] - 2.0)

    # Disambiguate C++ vs C: any clear C++ feature pushes C++ ahead of C
    cpp_exclusive = bool(
        re.search(
            r"\b(?:class|namespace|std::|cout|cin|vector|unordered_map|unordered_set|string|public\s*:|private\s*:|template|nullptr)\b",
            clean,
        )
    )
    if cpp_exclusive and scores["c"] > 0:
        scores["cpp"] += 2.0
    elif scores["c"] >= 4.0 and not cpp_exclusive:
        scores["cpp"] = max(0.0, scores["cpp"] - 2.0)

    # Disambiguate C++ vs Java `class Solution`
    if re.search(r"\bclass\s+Solution\b", clean):
        if re.search(r"\bpublic\s*:", clean) or re.search(r"\b(?:vector|unordered_map|string)\s*[<\s]", clean):
            scores["cpp"] += 3.0
        if re.search(r"\bpublic\s+(?!:)", clean) or re.search(r"\bint\s*\[\s*\]|\bString\s+", clean):
            scores["java"] += 3.0

    ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
    top_lang, top_score = ranked[0]
    second_score = ranked[1][1] if len(ranked) > 1 else 0.0
    margin = top_score - second_score

    if top_score < _MIN_SCORE_THRESHOLD:
        return LanguageDetection(
            language="unknown",
            display_name="Unknown",
            confidence="low",
            score=round(top_score, 2),
            runnable=False,
            reason="No strong language signature matched.",
            scores={k: round(v, 2) for k, v in scores.items() if v > 0},
        )

    if top_score >= 5.0 and margin >= 2.0:
        conf: Literal["high", "medium", "low"] = "high"
    elif top_score >= 3.0 and margin >= 1.0:
        conf = "medium"
    else:
        conf = "low"

    meta = LANGUAGE_REGISTRY[top_lang]
    top_reasons = ", ".join(reasons.get(top_lang, [])[:4]) or "structural cues"
    return LanguageDetection(
        language=top_lang,
        display_name=str(meta["display_name"]),
        confidence=conf,
        score=round(top_score, 2),
        runnable=bool(meta["runnable"]),
        reason=f"Matched {top_reasons}.",
        scores={k: round(v, 2) for k, v in scores.items() if v > 0},
    )


def resolve_submission_language(
    requested_language: str,
    code: str,
) -> tuple[str, LanguageDetection, bool]:
    """Return (effective_language, detection, mismatch_warning)."""
    req = normalize_language_hint(requested_language)
    det = detect_language(code)
    if req == "auto":
        return det.language, det, False

    mismatch = (
        det.language != "unknown"
        and det.language != req
        and det.confidence in ("high", "medium")
    )
    return req, det, mismatch
