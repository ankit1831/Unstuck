(() => {
    const $ = (id) => document.getElementById(id);

    const LEVEL_CAPTIONS = {
        1: "Concept nudge (test case locked)",
        2: "Minimal counterexample revealed",
        3: "Suspect behavior or invariant",
        4: "Plain-English pseudocode idea",
    };

    const NODES = [
        { id: "verify", label: "Verify" },
        { id: "profile", label: "Big-O Profiler" },
        { id: "screen_injection", label: "Injection Screen" },
        { id: "diagnostician", label: "Diagnostician" },
        { id: "hint_strategist", label: "Hint Strategist" },
        { id: "socratic_tutor", label: "Socratic Tutor" },
        { id: "spoiler_guard", label: "Spoiler Guard" },
        { id: "finalize", label: "Finalize" },
    ];

    const HELPER_NAMES = new Set([
        "solve", "dfs", "bfs", "helper", "rec", "recurse",
        "backtrack", "dp", "util", "check", "memo", "go", "f", "fn",
    ]);
    const CONTROL_WORDS = new Set(["if", "for", "while", "switch", "catch", "return", "do", "else", "try"]);

    const state = {
        theme: localStorage.getItem("unstuck_theme") || "dark",
        mode: localStorage.getItem("unstuck_mode") || "fast",
        tutorTone: localStorage.getItem("unstuck_tutor_tone") || "simple",
        leftTab: "code",
        hintLevel: 1,
        activePresetId: null,
        activePresetStarter: "",
        activeEntryMethod: null,
        sessionId: null,
        hasVerifiedReport: false,
        verifiedFingerprint: null,
        effectiveLanguage: null,
        suggestedLanguage: null,
        codeDirty: false,
        presets: [],
        lastResult: null,
        timerId: null,
        pollTimerId: null,
        methodCheckTimerId: null,
        runStart: 0,
    };

    function getLearnerId() {
        let lid = localStorage.getItem("unstuck_learner_id");
        if (!lid) {
            lid = "guest_" + Math.random().toString(36).slice(2, 10);
            localStorage.setItem("unstuck_learner_id", lid);
        }
        return lid;
    }

    function normText(s) {
        return (s || "").replace(/\r\n/g, "\n").replace(/\r/g, "\n").trim();
    }

    function guessLanguageLocal(code) {
        const raw = (code || "").trim();
        if (!raw) return { language: "unknown", display_name: "Unknown", confidence: "low", runnable: false };
        const clean = raw
            .replace(/\/\*[\s\S]*?\*\//g, " ")
            .split("\n")
            .filter((ln) => {
                const s = ln.trimStart();
                if (s.startsWith("//") || s.startsWith("--")) return false;
                if (s.startsWith("#") && !/^#\s*(?:include|define|ifdef|ifndef|pragma)\b/.test(s)) return false;
                return true;
            })
            .join("\n")
            .replace(/"(?:\\.|[^"\\])*"/g, '""')
            .replace(/'(?:\\.|[^'\\])*'/g, "''");
        if (!clean.trim()) return { language: "unknown", display_name: "Unknown", confidence: "low", runnable: false };

        const scores = { python: 0, cpp: 0, java: 0, javascript: 0, typescript: 0, c: 0, go: 0, rust: 0, sql: 0 };
        const add = (lang, w, re) => { if (re.test(clean)) scores[lang] += w; };

        // Python
        add("python", 4.0, /^\s*(?:async\s+)?def\s+[A-Za-z_]\w*\s*\([^)]*\)\s*(?:->[^:]+)?:/m);
        add("python", 3.5, /\bdef\s+[A-Za-z_]\w*\s*\(\s*self\b/);
        add("python", 4.0, /^\s*class\s+Solution\s*:/m);
        add("python", 3.0, /^\s*elif\b[^:]*:/m);
        add("python", 2.5, /^\s*(?:from\s+\w[\w.]*\s+import|import\s+\w[\w.]*)/m);
        add("python", 2.0, /\bprint\s*\(/);
        add("python", 2.5, /\binput\s*\(/);
        add("python", 2.5, /\b(?:List|Dict|Set|Tuple|Optional)\s*\[/);
        add("python", 1.5, /\b(?:None|True|False)\b/);

        // C++
        add("cpp", 5.5, /#\s*include\s*<\s*(?:iostream|vector|string|algorithm|bits\/stdc\+\+\.h|unordered_map|unordered_set|map|set|queue|stack|deque|cmath|climits|numeric|sstream)\s*>/);
        add("cpp", 5.0, /\busing\s+namespace\s+std\s*;/);
        add("cpp", 4.5, /\bstd::\w+/);
        add("cpp", 4.0, /\b(?:cout|cin|cerr)\s*(?:<<|>>)/);
        add("cpp", 4.0, /\b(?:vector|unordered_map|unordered_set|priority_queue|deque|pair)\s*</);
        add("cpp", 4.0, /\b(?:public|private|protected)\s*:/);
        add("cpp", 2.8, /\bstring\s+[A-Za-z_]\w*/);
        add("cpp", 3.0, /\blong\s+long\b/);
        add("cpp", 3.0, /\b(?:stoi|stoll|to_string|push_back|emplace_back)\b/);
        add("cpp", 2.0, /\b(?:int|signed)\s+main\s*\(/);

        // C
        add("c", 5.5, /#\s*include\s*<\s*(?:stdio|stdlib|string|ctype|math|stdbool|stdint)\.h\s*>/);
        add("c", 4.0, /\b(?:printf|scanf|fprintf|fscanf|fgets|puts)\s*\(/);
        add("c", 3.0, /\b(?:malloc|calloc|realloc|free|sizeof)\s*\(/);
        add("c", 2.0, /\b(?:int|void)\s+main\s*\(/);

        // Java
        add("java", 5.5, /^\s*import\s+java\./m);
        add("java", 6.0, /\bpublic\s+static\s+void\s+main\s*\(\s*String\b/);
        add("java", 5.5, /\bSystem\.out\.(?:print|println|printf)\s*\(/);
        add("java", 4.5, /\b(?:ArrayList|HashMap|HashSet|LinkedList|PriorityQueue|StringBuilder|Arrays)\s*(?:<|\.)/);
        add("java", 4.0, /\bpublic\s+class\s+[A-Za-z_]\w*/);
        add("java", 4.0, /\bpublic\s+(?!:)(?:static\s+)?(?:int|long|double|boolean|String|void|char|List|Map|Set)\b/);
        add("java", 3.0, /\b(?:boolean|String)\s+[A-Za-z_]\w*/);
        add("java", 3.5, /\bint\s*\[\s*\]|\bString\s*\[\s*\]|\bchar\s*\[\s*\]/);

        // JS / TS
        add("javascript", 5.0, /\bconsole\.(?:log|error|warn)\s*\(/);
        add("javascript", 5.0, /\bprocess\.stdin\b|\brequire\s*\(\s*['"]fs['"]\s*\)/);
        add("javascript", 3.5, /===|!==/);
        add("javascript", 3.0, /=>/);
        add("javascript", 2.8, /\b(?:const|let|var)\s+[A-Za-z_$][\w$]*\s*=/);
        add("javascript", 3.0, /\bfunction\s+[A-Za-z_$][\w$]*\s*\(/);
        add("typescript", 5.5, /\binterface\s+[A-Za-z_]\w*\s*\{/);
        add("typescript", 4.0, /\btype\s+[A-Za-z_]\w*\s*=/);
        add("typescript", 5.5, /:\s*(?:number|string|boolean|any|unknown|never|void)(?:\s*\[\s*\])?(?:\s*[=;,)=|\n]|$)/);
        add("typescript", 4.0, /\b(?:const|let|var)\s+[A-Za-z_$][\w$]*\s*:\s*[A-Za-z_]\w*/);
        if (scores.typescript >= 4.0 && scores.javascript > 0) {
            scores.typescript += Math.min(scores.javascript * 0.5, 2.5);
        }

        // SQL, Go, Rust
        add("sql", 6.0, /\bSELECT\b[\s\S]+\bFROM\b/i);
        add("sql", 6.0, /\bDELETE\s+FROM\b/i);
        add("sql", 6.0, /\bINSERT\s+INTO\b/i);
        add("sql", 6.0, /\bUPDATE\s+[A-Za-z_]\w*\s+SET\b/i);
        add("sql", 5.5, /\bCREATE\s+(?:TABLE|VIEW|INDEX)\b/i);
        add("sql", 3.5, /\b(?:GROUP\s+BY|ORDER\s+BY|INNER\s+JOIN|LEFT\s+JOIN|RIGHT\s+JOIN|HAVING)\b/i);
        add("go", 6.0, /^\s*package\s+[a-z_]\w*\b/m);
        add("go", 5.5, /\bfmt\.(?:Print|Println|Printf|Scan|Sprintf)\s*\(/);
        add("go", 4.5, /^\s*func\s+[A-Za-z_]\w*\s*\(/m);
        add("rust", 5.5, /\bfn\s+main\s*\(\s*\)/);
        add("rust", 5.5, /\bprintln!\s*\(|\beprintln!\s*\(|\bvec!\s*\[/);
        add("rust", 5.0, /\blet\s+mut\s+[A-Za-z_]\w*/);
        add("rust", 4.0, /\bimpl\s+[A-Za-z_]\w*/);

        if (clean.includes("{") && clean.includes("}") && clean.includes(";") && scores.python > 0) {
            scores.python = Math.max(0, scores.python - 2.0);
        }
        if (/^\s*import\s+java\./m.test(clean) && scores.python > 0) {
            scores.python = Math.max(0, scores.python - 2.5);
        }
        const cppExclusive = /\b(?:class|namespace|std::|cout|cin|vector|unordered_map|unordered_set|string|public\s*:|private\s*:|template|nullptr)\b/.test(clean);
        if (cppExclusive && scores.c > 0) scores.cpp += 2.0;
        else if (scores.c >= 4.0 && !cppExclusive) scores.cpp = Math.max(0, scores.cpp - 2.0);
        if (/\bclass\s+Solution\b/.test(clean)) {
            if (/\bpublic\s*:/.test(clean) || /\b(?:vector|unordered_map|string)\s*[<\s]/.test(clean)) scores.cpp += 3.0;
            if (/\bpublic\s+(?!:)/.test(clean) || /\bint\s*\[\s*\]|\bString\s+/.test(clean)) scores.java += 3.0;
        }

        const labels = { python: "Python", cpp: "C++", java: "Java", javascript: "JavaScript", typescript: "TypeScript", c: "C", go: "Go", rust: "Rust", sql: "SQL" };
        const runnableSet = new Set(["c", "cpp", "java", "javascript", "python"]);
        const ranked = Object.entries(scores).sort((a, b) => b[1] - a[1]);
        const [topLang, topScore] = ranked[0];
        const margin = topScore - (ranked[1]?.[1] || 0);
        if (topScore < 2.0) return { language: "unknown", display_name: "Unknown", confidence: "low", runnable: false };
        const confidence = (topScore >= 5.0 && margin >= 2.0) ? "high" : ((topScore >= 3.0 && margin >= 1.0) ? "medium" : "low");
        return { language: topLang, display_name: labels[topLang] || topLang, confidence, runnable: runnableSet.has(topLang) };
    }

    function currentFingerprint() {
        const sel = $("input-lang").value;
        const code = $("input-code").value;
        const stmt = $("input-statement").value;
        const langKey = sel === "auto" ? guessLanguageLocal(code).language : sel;
        return `${langKey}\n---\n${normText(code)}\n---\n${normText(stmt)}`;
    }

    function setDetectedPill(langKey, labelOverride = "") {
        const pill = $("lang-detected-pill");
        const labels = { python: "Python", cpp: "C++", java: "Java", javascript: "JavaScript", typescript: "TypeScript", c: "C", go: "Go", rust: "Rust", sql: "SQL" };
        if (!langKey || langKey === "unknown") {
            pill.classList.add("hidden");
            return;
        }
        const runnable = langKey === "c" || langKey === "cpp" || langKey === "java" || langKey === "javascript" || langKey === "python";
        pill.className = runnable ? "pill" : "pill warn";
        pill.textContent = labelOverride || (runnable ? (labels[langKey] || langKey) : `${labels[langKey] || langKey} · tutor only`);
    }

    function updateLanguageStatus() {
        const sel = $("input-lang").value;
        const code = $("input-code").value;
        const det = guessLanguageLocal(code);
        const banner = $("lang-mismatch-banner");

        if (sel === "auto") {
            banner.classList.add("hidden");
            state.suggestedLanguage = null;
            if (code.trim() && det.language !== "unknown") setDetectedPill(det.language);
            else $("lang-detected-pill").classList.add("hidden");
            return det;
        }

        $("lang-detected-pill").classList.add("hidden");
        if (code.trim() && det.language !== "unknown" && det.language !== sel && (det.confidence === "high" || det.confidence === "medium")) {
            const labels = { python: "Python", cpp: "C++", c: "C", java: "Java", javascript: "JavaScript" };
            state.suggestedLanguage = det.runnable ? det.language : "auto";
            $("lang-mismatch-text").textContent = `Selected ${labels[sel] || sel}, looks like ${det.display_name}.`;
            $("btn-switch-lang").textContent = det.runnable ? `Switch to ${det.display_name}` : "Use Auto-detect";
            banner.classList.remove("hidden");
        } else {
            state.suggestedLanguage = null;
            banner.classList.add("hidden");
        }
        return det;
    }

    function markFingerprintState() {
        if (!state.hasVerifiedReport || state.verifiedFingerprint === null) return;
        if (currentFingerprint() !== state.verifiedFingerprint) {
            state.codeDirty = true;
            $("tc-verdict-badge").className = "pill warn";
            $("tc-verdict-badge").textContent = "Needs re-run";
        }
    }

    function applyTutorTone(tone) {
        state.tutorTone = tone === "standard" ? "standard" : "simple";
        localStorage.setItem("unstuck_tutor_tone", state.tutorTone);
        $("tone-simple").classList.toggle("active", state.tutorTone === "simple");
        $("tone-standard").classList.toggle("active", state.tutorTone === "standard");
    }

    function escapeHtml(s) {
        return String(s).replace(/[&<>"']/g, (m) => ({
            "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
        }[m]));
    }

    function renderInlineMd(text) {
        let out = escapeHtml(text || "");
        out = out.replace(/`([^`\n]+)`/g, "<code>$1</code>");
        out = out.replace(/\*\*([^*\n]+)\*\*/g, "<strong>$1</strong>");
        return out.replace(/\n/g, "<br>");
    }

    function tokenOverlapRatio(a, b) {
        const ta = new Set((a || "").toLowerCase().match(/[a-z_]\w*/g) || []);
        const tb = new Set((b || "").toLowerCase().match(/[a-z_]\w*/g) || []);
        if (!ta.size || !tb.size) return 0;
        let inter = 0;
        ta.forEach((t) => { if (tb.has(t)) inter++; });
        return inter / Math.max(ta.size, tb.size);
    }

    function extractEntryMethodName(lang, code) {
        if (!code || !code.includes("class Solution")) return null;
        if (lang === "python") {
            const re = /def\s+([A-Za-z_]\w*)\s*\(\s*self\b/g;
            const found = [];
            let m;
            while ((m = re.exec(code)) !== null) {
                if (!m[1].startsWith("_")) found.push(m[1]);
            }
            const nonHelpers = found.filter((n) => !HELPER_NAMES.has(n.toLowerCase()));
            return (nonHelpers.length ? nonHelpers : found).slice(-1)[0] || null;
        }
        const re = /(?:^|[\n;{}])\s*(?:public\s*:\s*)?(?:[\w:<>,*&\[\]\s]+?)\b([A-Za-z_]\w*)\s*\([^;{}]*\)\s*(?:const\s*)?\{/g;
        const found = [];
        let m;
        while ((m = re.exec(code)) !== null) {
            const name = m[1];
            if (!CONTROL_WORDS.has(name) && name !== "Solution" && !name.startsWith("_")) {
                found.push(name);
            }
        }
        const nonHelpers = found.filter((n) => !HELPER_NAMES.has(n.toLowerCase()));
        return (nonHelpers.length ? nonHelpers : found).slice(-1)[0] || null;
    }

    function applyTheme(theme) {
        state.theme = theme;
        document.documentElement.setAttribute("data-theme", theme);
        $("icon-sun").classList.toggle("hidden", theme !== "dark");
        $("icon-moon").classList.toggle("hidden", theme === "dark");
        localStorage.setItem("unstuck_theme", theme);
    }

    function setLeftTab(tab) {
        state.leftTab = tab;
        $("tab-code").classList.toggle("active", tab === "code");
        $("tab-problem").classList.toggle("active", tab === "problem");
        $("view-code").classList.toggle("hidden", tab !== "code");
        $("view-problem").classList.toggle("hidden", tab !== "problem");
        $("drop-kind-label").textContent = tab === "problem" ? "problem statement" : "code";
    }

    function setDockTab(tab) {
        $("tc-tab-case").classList.toggle("active", tab === "case");
        $("tc-tab-details").classList.toggle("active", tab === "details");
        $("tc-view-case").classList.toggle("hidden", tab !== "case");
        $("tc-view-details").classList.toggle("hidden", tab !== "details");
    }

    function openDrawer(tabName = "pipeline") {
        $("inspector-drawer").classList.add("open");
        $("inspector-drawer").setAttribute("aria-hidden", "false");
        $("drawer-backdrop").classList.remove("hidden");
        setDrawerTab(tabName);
    }

    function closeDrawer() {
        $("inspector-drawer").classList.remove("open");
        $("inspector-drawer").setAttribute("aria-hidden", "true");
        $("drawer-backdrop").classList.add("hidden");
    }

    function setDrawerTab(tabName) {
        document.querySelectorAll(".dtab").forEach((b) => b.classList.toggle("active", b.dataset.dtab === tabName));
        document.querySelectorAll(".dview").forEach((v) => v.classList.add("hidden"));
        $(`dview-${tabName}`).classList.remove("hidden");
    }

    function updateGutter() {
        const count = Math.max(1, ($("input-code").value || "").split("\n").length);
        $("line-numbers").textContent = Array.from({ length: count }, (_, i) => i + 1).join("\n");
    }

    function setHintLevel(lvl) {
        state.hintLevel = Number(lvl);
        document.querySelectorAll(".lvl-btn").forEach((b) => b.classList.toggle("active", Number(b.dataset.level) === state.hintLevel));
        $("level-caption").textContent = LEVEL_CAPTIONS[state.hintLevel] || "";
    }

    function showOcrBanner(text, warn = false) {
        const b = $("ocr-banner");
        b.classList.remove("hidden");
        b.classList.toggle("warn", warn);
        $("ocr-banner-text").textContent = text;
    }

    function resetTrace() {
        $("stepper").innerHTML = NODES.map(
            (n) => `<div class="trace-row" id="step-${n.id}"><span>${n.label}</span><span class="t-sub">waiting</span></div>`
        ).join("");
    }

    function updateTrace(nodeId, status, text) {
        const el = $(`step-${nodeId}`);
        if (!el) return;
        el.className = `trace-row ${status}`;
        el.querySelector(".t-sub").textContent = text;
    }

    function resetEvidencePanel() {
        $("tc-verdict-badge").className = "pill muted";
        $("tc-verdict-badge").textContent = "Not run";
        $("tc-empty").classList.remove("hidden");
        $("tc-empty").innerHTML = `Run <strong>Check & Get Hint</strong> to verify your submission and inspect the minimal failing test case here.`;
        $("tc-case-wrap").classList.add("hidden");
        $("tc-case-wrap").classList.remove("locked");
        $("tc-shield").classList.add("hidden");
        $("btn-ask-about-tc").classList.add("hidden");
        $("tc-summary").textContent = "No verification report yet.";
        $("tc-fault-tags").innerHTML = "";
        $("tc-source-note").textContent = "";
        $("bigo-section").classList.add("hidden");
        $("verdict-summary").textContent = "Run a check to view verified details.";
    }

    function stopPolling() {
        if (state.pollTimerId) {
            clearInterval(state.pollTimerId);
            state.pollTimerId = null;
        }
    }

    function clearMethodTimer() {
        if (state.methodCheckTimerId) {
            clearTimeout(state.methodCheckTimerId);
            state.methodCheckTimerId = null;
        }
    }

    function resetChat() {
        stopPolling();
        clearMethodTimer();
        state.sessionId = null;
        state.hasVerifiedReport = false;
        state.codeDirty = false;
        state.lastResult = null;
        $("chat-stream").innerHTML = `
      <div class="empty-state" id="empty-state">
        <div class="empty-title">Work through the bug, not around it</div>
        <p class="empty-desc">
          Paste any Python / C++ code (or a LeetCode <code>class Solution</code>) on the left and click
          <strong>Check & Get Hint</strong> — or choose a built-in preset from the top bar.
          If a concept is unfamiliar, just say <em>“I don’t know”</em>.
        </p>
      </div>`;
        $("verdict-pill").classList.add("hidden");
        $("btn-next-level").disabled = true;
        $("btn-postmortem").disabled = true;
        $("btn-export").disabled = true;
        $("postmortem-box").classList.add("hidden");
        resetEvidencePanel();
        resetTrace();
    }

    function resetForNewProblem({ clearCode = true, bannerText = "" } = {}) {
        stopPolling();
        clearMethodTimer();
        state.activePresetId = null;
        state.activePresetStarter = "";
        state.activeEntryMethod = null;
        state.verifiedFingerprint = null;
        state.effectiveLanguage = null;
        state.suggestedLanguage = null;
        $("preset-select").value = "__custom__";
        $("input-lang").value = "auto";
        $("lang-mismatch-banner").classList.add("hidden");
        $("lang-detected-pill").classList.add("hidden");
        $("toggle-replay").checked = false;
        $("input-problem").value = "";
        $("input-statement").value = "";
        if (clearCode) {
            $("input-code").value = "";
            $("input-message").value = "";
            updateGutter();
        }
        setHintLevel(1);
        resetChat();
        if (bannerText) showOcrBanner(bannerText, false);
        else $("ocr-banner").classList.add("hidden");
    }

    function appendMsg(role, text, metaHtml = "") {
        const empty = $("empty-state");
        if (empty) empty.remove();
        const wrap = document.createElement("div");
        wrap.className = `msg ${role}`;
        const bodyHtml = role === "tutor" ? renderInlineMd(text) : escapeHtml(text);
        wrap.innerHTML = `<div class="msg-bubble">${bodyHtml}</div>${metaHtml ? `<div class="msg-meta">${metaHtml}</div>` : ""}`;
        $("chat-stream").appendChild(wrap);
        $("chat-stream").scrollTop = $("chat-stream").scrollHeight;
    }

    function appendEventChip(label) {
        const empty = $("empty-state");
        if (empty) empty.remove();
        const el = document.createElement("div");
        el.className = "event-chip";
        el.textContent = label;
        $("chat-stream").appendChild(el);
        $("chat-stream").scrollTop = $("chat-stream").scrollHeight;
    }

    function setLiveStatus(text) {
        let el = $("live-status");
        if (!text) {
            if (el) el.remove();
            return;
        }
        const empty = $("empty-state");
        if (empty) empty.remove();
        if (!el) {
            el = document.createElement("div");
            el.id = "live-status";
            el.className = "live-status";
            el.innerHTML = `<span class="pulse-dot"></span><span id="live-status-text"></span>`;
            $("chat-stream").appendChild(el);
        }
        $("live-status-text").textContent = text;
        $("chat-stream").scrollTop = $("chat-stream").scrollHeight;
    }

    function applyPreset(p) {
        clearMethodTimer();
        state.activePresetId = p.id;
        state.activePresetStarter = p.student_code || "";
        state.activeEntryMethod = null;
        $("preset-select").value = p.id;
        $("input-problem").value = p.problem;
        $("input-lang").value = p.language;
        $("input-statement").value = p.statement;
        $("input-code").value = p.student_code;
        $("toggle-replay").checked = true;
        $("ocr-banner").classList.add("hidden");
        state.verifiedFingerprint = null;
        setHintLevel(p.default_hint_level || 1);
        updateGutter();
        resetChat();
        updateLanguageStatus();
    }

    async function loadPresets() {
        const res = await fetch("/api/presets");
        const data = await res.json();
        state.presets = data.presets || [];
        const sel = $("preset-select");
        const opts = [`<option value="__custom__">Custom / Uploaded</option>`];
        state.presets.forEach((p) => {
            opts.push(`<option value="${escapeHtml(p.id)}">${escapeHtml(p.title)} (${escapeHtml(p.badge)})</option>`);
        });
        sel.innerHTML = opts.join("");
        const requestedPreset = new URLSearchParams(window.location.search).get("preset");
        const match = requestedPreset ? state.presets.find((p) => p.id === requestedPreset) : null;
        if (match) {
            applyPreset(match);
            return;
        }
        // Start cleanly on Custom / Uploaded with blank Problem tab so stale presets never bleed into pasted code.
        resetForNewProblem({ clearCode: true });
    }

    function handleCodeChanged() {
        const code = $("input-code").value;
        const rawLang = $("input-lang").value;
        const effectiveLang = rawLang === "auto" ? guessLanguageLocal(code).language : rawLang;
        const detected = extractEntryMethodName(effectiveLang, code);

        // Case 1: Switching away from a loaded preset with drastically different code -> clear stale preset context.
        if (state.activePresetId !== null) {
            const overlap = tokenOverlapRatio(code, state.activePresetStarter);
            const replacedPreset = code.includes("class Solution") || (code.trim().length > 0 && overlap < 0.45);
            if (replacedPreset) {
                resetForNewProblem({
                    clearCode: false,
                    bannerText: "New problem pasted — cleared previous preset statement.",
                });
                state.activeEntryMethod = detected;
                state.codeDirty = true;
                updateLanguageStatus();
                return;
            }
            state.activePresetId = null;
            state.activePresetStarter = "";
            $("preset-select").value = "__custom__";
            $("toggle-replay").checked = false;
        }

        // Non-preset edits update language status and dirty state immediately without clearing Problem tab mid-typing.
        state.codeDirty = true;
        updateLanguageStatus();
        markFingerprintState();

        // Case 2: Debounced entry-method rename detection (avoid false resets while typing).
        clearMethodTimer();
        if (!detected || detected.length < 3) return;
        state.methodCheckTimerId = setTimeout(() => {
            state.methodCheckTimerId = null;
            if (!state.activeEntryMethod) {
                state.activeEntryMethod = detected;
                return;
            }
            if (detected === state.activeEntryMethod) return;
            const prev = state.activeEntryMethod;
            const dLow = detected.toLowerCase();
            const pLow = prev.toLowerCase();
            if (dLow.startsWith(pLow) || pLow.startsWith(dLow)) {
                state.activeEntryMethod = detected;
                return;
            }
            resetForNewProblem({
                clearCode: false,
                bannerText: `Switched from ${prev}() to ${detected}() — cleared previous problem context.`,
            });
            state.activeEntryMethod = detected;
            state.codeDirty = true;
            updateLanguageStatus();
        }, 1500);
    }

    function verdictTone(v) {
        if (v === "passed") return "pass";
        if (v === "tle_risk") return "warn";
        if (v && v !== "unknown") return "bug";
        return "muted";
    }

    function renderChart(cx) {
        const sec = $("bigo-section");
        if (!cx || !Array.isArray(cx.sizes) || !cx.sizes.length) {
            sec.classList.add("hidden");
            return;
        }
        sec.classList.remove("hidden");
        $("bigo-badge").className = `pill ${cx.tle_risk ? "warn" : "pass"}`;
        $("bigo-badge").textContent = `${cx.predicted_big_o}${cx.tle_risk ? " · TLE Risk" : ""}`;

        const w = 340, h = 150, padL = 44, padR = 14, padT = 14, padB = 24;
        const xs = cx.sizes, ys = cx.ops;
        const minX = Math.min(...xs), maxX = Math.max(...xs), maxY = Math.max(...ys) * 1.1 || 1;
        const sx = (x) => padL + ((x - minX) / Math.max(1, maxX - minX)) * (w - padL - padR);
        const sy = (y) => h - padB - (y / maxY) * (h - padT - padB);
        const d = xs.map((x, i) => `${i === 0 ? "M" : "L"}${sx(x).toFixed(1)},${sy(ys[i]).toFixed(1)}`).join(" ");
        const col = cx.tle_risk ? "var(--warn)" : "var(--pass)";

        $("bigo-chart").innerHTML = `
      <svg viewBox="0 0 ${w} ${h}">
        <line x1="${padL}" y1="${h - padB}" x2="${w - padR}" y2="${h - padB}" stroke="var(--border)"/>
        <line x1="${padL}" y1="${padT}" x2="${padL}" y2="${h - padB}" stroke="var(--border)"/>
        <path d="${d}" fill="none" stroke="${col}" stroke-width="2.2"/>
        ${xs.map((x, i) => `<circle cx="${sx(x).toFixed(1)}" cy="${sy(ys[i]).toFixed(1)}" r="3.5" fill="${col}"><title>n=${x}, ops=${ys[i]}</title></circle>`).join("")}
        <text x="${padL}" y="${h - 6}" fill="var(--muted)" font-size="10">n=${minX}</text>
        <text x="${w - padR}" y="${h - 6}" fill="var(--muted)" font-size="10" text-anchor="end">n=${maxX}</text>
      </svg>`;

        $("bigo-meta").innerHTML = [
            cx.empirical_slope != null ? `<span class="pill">slope ${cx.empirical_slope.toFixed(2)}</span>` : "",
            cx.r2_score != null ? `<span class="pill">R² ${cx.r2_score.toFixed(3)}</span>` : "",
        ].join("");
    }

    function applyReportPanel(rep, verifySource, ceLocked) {
        const safeRep = rep || {};
        if (safeRep.verdict === "pending") {
            $("verdict-pill").className = "pill warn";
            $("verdict-pill").textContent = "verifying…";
            $("tc-verdict-badge").className = "pill warn";
            $("tc-verdict-badge").textContent = "verifying…";
            const summary = safeRep.summary || "Live verification is running in the background while you read this Level 1 nudge.";
            $("tc-summary").textContent = summary;
            $("verdict-summary").textContent = summary;
            $("tc-fault-tags").innerHTML = "";
            $("tc-source-note").textContent = `Source: ${verifySource || "background_pending"}`;
            $("tc-case-wrap").classList.add("hidden");
            $("tc-empty").classList.remove("hidden");
            $("tc-empty").textContent = "Verifying your submission in the background while you read this Level 1 nudge…";
            renderChart(safeRep.complexity);
            return;
        }

        const tone = verdictTone(safeRep.verdict);
        $("verdict-pill").className = `pill ${tone}`;
        $("verdict-pill").textContent = safeRep.verdict || "unknown";
        $("tc-verdict-badge").className = `pill ${tone}`;
        $("tc-verdict-badge").textContent = safeRep.verdict || "unknown";

        $("tc-summary").textContent = safeRep.summary || "Verification complete.";
        $("verdict-summary").textContent = safeRep.summary || "Verification complete.";
        $("tc-fault-tags").innerHTML = (safeRep.fault_tags || []).map((t) => `<span class="pill ${tone}">${escapeHtml(t)}</span>`).join("");
        $("tc-source-note").textContent = `Source: ${verifySource || "unknown"}${safeRep.entry_method ? ` · ${safeRep.entry_method}` : ""}`;

        if (ceLocked) {
            $("tc-empty").classList.add("hidden");
            $("tc-case-wrap").classList.remove("hidden");
            $("tc-case-wrap").classList.add("locked");
            $("tc-shield").classList.remove("hidden");
            $("btn-ask-about-tc").classList.add("hidden");
            $("tc-stdin").textContent = "hidden";
            $("tc-expected").textContent = "hidden";
            $("tc-actual").textContent = "hidden";
        } else if (safeRep.counterexample) {
            $("tc-empty").classList.add("hidden");
            $("tc-case-wrap").classList.remove("hidden", "locked");
            $("tc-shield").classList.add("hidden");
            $("btn-ask-about-tc").classList.remove("hidden");
            $("tc-stdin").textContent = safeRep.counterexample.stdin ?? "";
            $("tc-expected").textContent = safeRep.counterexample.oracle_expected ?? "";
            $("tc-actual").textContent = safeRep.counterexample.student_actual ?? "";
        } else {
            $("tc-case-wrap").classList.add("hidden");
            $("tc-empty").classList.remove("hidden");
            $("tc-empty").textContent = safeRep.verdict === "passed"
                ? "All generated tests passed with no counterexample found."
                : (safeRep.complexity ? `No stdout mismatch — see Empirical Big-O (${safeRep.complexity.predicted_big_o}) in Inspector.` : (safeRep.summary || "No counterexample recorded."));
        }

        renderChart(safeRep.complexity);
    }

    function pollBackgroundVerification(sid) {
        if (state.pollTimerId) {
            clearInterval(state.pollTimerId);
            state.pollTimerId = null;
        }
        let attempts = 0;
        const maxAttempts = 28;
        state.pollTimerId = setInterval(async () => {
            attempts += 1;
            if (state.sessionId !== sid || attempts > maxAttempts) {
                clearInterval(state.pollTimerId);
                state.pollTimerId = null;
                return;
            }
            try {
                const resp = await fetch(`/api/session/${encodeURIComponent(sid)}/verification`);
                if (!resp.ok) {
                    if (resp.status === 404) {
                        clearInterval(state.pollTimerId);
                        state.pollTimerId = null;
                    }
                    return;
                }
                const data = await resp.json();
                if (data.status === "ready") {
                    clearInterval(state.pollTimerId);
                    state.pollTimerId = null;
                    const rep = data.public_report || {};
                    const locked = Boolean(data.counterexample_locked);
                    applyReportPanel(rep, data.verify_source, locked);
                    updateTrace("verify", "done", rep.verdict || "done");
                    if (state.lastResult && state.lastResult.session_id === sid) {
                        state.lastResult.public_report = rep;
                        state.lastResult.verify_source = data.verify_source;
                        state.lastResult.counterexample_locked = locked;
                        state.lastResult.verification_pending = false;
                    }
                    if (rep.verdict === "passed" && !window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
                        launchConfetti();
                    }
                } else if (data.status === "none") {
                    clearInterval(state.pollTimerId);
                    state.pollTimerId = null;
                }
            } catch (_err) {
                // Keep polling briefly on transient hiccups up to maxAttempts.
            }
        }, 2000);
    }

    function renderFinal(data) {
        setLiveStatus(null);
        state.lastResult = data;
        state.sessionId = data.session_id;
        state.hasVerifiedReport = true;
        state.codeDirty = false;
        state.effectiveLanguage = data.effective_language || state.effectiveLanguage;
        state.verifiedFingerprint = currentFingerprint();
        if ($("input-lang").value === "auto" && data.detected_language) {
            setDetectedPill(data.detected_language);
        }

        const hint = data.hint;
        const rep = data.public_report || {};
        const ctxTag = hint.history_turns > 0 ? ` · ${hint.history_turns} prior turns` : "";

        appendMsg(
            "tutor",
            hint.student_message,
            `<span class="pill">L${hint.hint_level}</span>
       <span class="pill ${hint.guard_decision === "ALLOW" ? "pass" : "warn"}">Guard: ${hint.guard_decision}</span>
       <span>${hint.attempts_used} attempt${hint.attempts_used === 1 ? "" : "s"} · ${(hint.latency_ms / 1000).toFixed(1)}s${ctxTag}</span>`
        );

        applyReportPanel(rep, data.verify_source, Boolean(data.counterexample_locked));
        $("btn-next-level").disabled = state.hintLevel >= 4;
        $("btn-postmortem").disabled = false;
        $("btn-export").disabled = false;

        if (data.verification_pending) {
            pollBackgroundVerification(data.session_id);
        } else if (rep.verdict === "passed" && !window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
            launchConfetti();
        }
    }

    async function runTestsOnly() {
        const code = $("input-code").value;
        if (!code.trim()) return;

        $("btn-run-tests").disabled = true;
        $("btn-run").disabled = true;
        $("btn-run-tests-spinner").classList.remove("hidden");
        $("btn-run-tests-label").textContent = "Running…";

        const t0 = performance.now();
        try {
            const resp = await fetch("/api/verify", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({
                    session_id: state.sessionId,
                    preset_id: state.activePresetId,
                    language: $("input-lang").value,
                    problem: $("input-problem").value.trim() || "custom_problem",
                    statement: $("input-statement").value.trim(),
                    student_code: code,
                    hint_level: state.hintLevel,
                    demo_replay: $("toggle-replay").checked,
                }),
            });
            const data = await resp.json();
            if (!resp.ok) throw new Error(data.detail || `HTTP ${resp.status}`);

            state.sessionId = data.session_id;
            state.hasVerifiedReport = true;
            state.codeDirty = false;
            state.effectiveLanguage = data.effective_language || state.effectiveLanguage;
            state.verifiedFingerprint = currentFingerprint();
            if ($("input-lang").value === "auto" && data.detected_language) {
                setDetectedPill(data.detected_language);
            }
            const rep = data.public_report || {};
            applyReportPanel(rep, data.source, Boolean(data.counterexample_locked));
            updateTrace("verify", "done", rep.verdict || "done");
            appendEventChip(`Ran tests: ${rep.verdict || "done"} (${((performance.now() - t0) / 1000).toFixed(1)}s)`);
            if (rep.verdict === "passed" && !window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
                launchConfetti();
            }
        } catch (err) {
            appendEventChip(`Run tests failed: ${err.message}`);
        } finally {
            $("btn-run-tests").disabled = false;
            $("btn-run").disabled = false;
            $("btn-run-tests-spinner").classList.add("hidden");
            $("btn-run-tests-label").textContent = "Run Tests";
        }
    }

    async function runStream({ source = "check", skipVerification = false, overrideLevel = null } = {}) {
        if (overrideLevel !== null) setHintLevel(overrideLevel);

        let msgToSend = "";
        if (source === "chat") {
            msgToSend = $("input-message").value.trim();
            if (!msgToSend) return;
            $("input-message").value = "";
            appendMsg("user", msgToSend, `<span>L${state.hintLevel}</span>`);
        } else if (source === "level") {
            msgToSend = `Please give me a Level ${state.hintLevel} hint without repeating earlier questions.`;
            appendEventChip(`Requested Level ${state.hintLevel} hint`);
        } else {
            msgToSend = state.codeDirty
                ? `I updated my code. Verify it and give me a Level ${state.hintLevel} hint.`
                : `Verify this submission and give me a Level ${state.hintLevel} hint.`;
            appendEventChip(`Checked submission · L${state.hintLevel}`);
        }

        const fpDirty = state.verifiedFingerprint !== null && currentFingerprint() !== state.verifiedFingerprint;
        const effectiveSkip = skipVerification && state.hasVerifiedReport && !state.codeDirty && !fpDirty;

        $("btn-run").disabled = true;
        $("btn-run-tests").disabled = true;
        $("btn-send").disabled = true;
        $("btn-next-level").disabled = true;
        $("btn-run").querySelector(".btn-spinner").classList.remove("hidden");
        $("btn-run-label").textContent = effectiveSkip ? "Thinking…" : "Checking…";
        resetTrace();
        setLiveStatus(effectiveSkip ? "Consulting Socratic Council…" : "Starting verification…");

        state.runStart = performance.now();
        state.timerId = setInterval(() => {
            $("timer-label").textContent = `${((performance.now() - state.runStart) / 1000).toFixed(1)}s`;
        }, 100);

        try {
            const resp = await fetch("/api/session/stream", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({
                    session_id: state.sessionId,
                    preset_id: state.activePresetId,
                    language: $("input-lang").value,
                    problem: $("input-problem").value.trim() || "custom_problem",
                    statement: $("input-statement").value.trim(),
                    student_code: $("input-code").value,
                    student_message: msgToSend,
                    requested_hint_level: state.hintLevel,
                    learner_id: getLearnerId(),
                    adaptive_hinting: true,
                    mode: state.mode,
                    tutor_tone: state.tutorTone,
                    demo_replay: $("toggle-replay").checked,
                    skip_verification: effectiveSkip,
                    non_blocking_l1: state.hintLevel === 1,
                    use_spoiler_guard: $("toggle-guard").checked,
                }),
            });
            if (!resp.ok || !resp.body) throw new Error(`HTTP ${resp.status}`);

            const reader = resp.body.getReader();
            const decoder = new TextDecoder();
            let buf = "";
            let eventName = "message";

            while (true) {
                const { done, value } = await reader.read();
                if (done) break;
                buf += decoder.decode(value, { stream: true });
                const lines = buf.replace(/\r\n/g, "\n").split("\n");
                buf = lines.pop() || "";

                for (const line of lines) {
                    if (line.startsWith(":")) continue;
                    if (line.startsWith("event:")) {
                        eventName = line.slice(6).trim();
                    } else if (line.startsWith("data:")) {
                        const raw = line.slice(5).trim();
                        if (!raw) continue;
                        const payload = JSON.parse(raw);
                        if (eventName === "session_init") {
                            state.sessionId = payload.session_id;
                            state.effectiveLanguage = payload.effective_language || state.effectiveLanguage;
                            if ($("input-lang").value === "auto" && payload.detected_language) {
                                setDetectedPill(payload.detected_language);
                            }
                        } else if (eventName === "problem_inferred") {
                            $("input-problem").value = payload.problem || "custom_problem";
                            $("input-statement").value = payload.statement || "";
                            showOcrBanner(`Inferred problem: "${payload.title}" — check the Problem tab to confirm or edit.`, false);
                            appendEventChip(`Auto-detected problem: ${payload.title}`);
                        } else if (eventName === "stage_start") {
                            updateTrace(payload.node, "running", "running");
                            setLiveStatus(payload.label || "Working…");
                        } else if (eventName === "stage_done") {
                            const cls = payload.decision === "BLOCK" ? "blocked" : "done";
                            const txt = payload.model || payload.decision || payload.verdict || payload.predicted_big_o || "done";
                            updateTrace(payload.node, cls, txt);
                        } else if (eventName === "final_result") {
                            renderFinal(payload);
                        } else if (eventName === "error") {
                            setLiveStatus(null);
                            appendMsg("tutor", `Error: ${payload.message}`);
                        }
                    } else if (line === "") {
                        eventName = "message";
                    }
                }
            }
        } catch (err) {
            setLiveStatus(null);
            appendMsg("tutor", `Stream error: ${err.message}`);
        } finally {
            clearInterval(state.timerId);
            $("btn-run").disabled = false;
            $("btn-run-tests").disabled = false;
            $("btn-send").disabled = false;
            $("btn-next-level").disabled = !state.hasVerifiedReport || state.hintLevel >= 4;
            $("btn-run").querySelector(".btn-spinner").classList.add("hidden");
            $("btn-run-label").textContent = "Check & Get Hint";
        }
    }

    async function handleOCRFile(file) {
        if (!file) return;
        const kind = state.leftTab === "problem" ? "problem" : "code";
        showOcrBanner(`Extracting ${kind} from ${file.name || "clipboard image"}…`, false);

        const fd = new FormData();
        fd.append("file", file);
        fd.append("kind", kind);
        try {
            const resp = await fetch("/api/ocr", { method: "POST", body: fd });
            const data = await resp.json();
            if (!resp.ok) throw new Error(data.detail || `HTTP ${resp.status}`);

            if (data.code_extraction) {
                const ext = data.code_extraction;
                const supportedLangs = new Set(["c", "cpp", "java", "javascript", "python"]);
                const lang = supportedLangs.has(ext.language) ? ext.language : $("input-lang").value;
                const detected = extractEntryMethodName(lang, ext.code);
                const sameProblem = Boolean(
                    state.activePresetId === null &&
                    detected &&
                    state.activeEntryMethod &&
                    detected === state.activeEntryMethod &&
                    $("input-statement").value.trim()
                );

                if (!sameProblem) {
                    resetForNewProblem({ clearCode: false });
                } else {
                    state.codeDirty = true;
                }

                $("input-code").value = ext.code;
                state.activeEntryMethod = detected;
                state.codeDirty = true;
                updateGutter();
                updateLanguageStatus();

                if (supportedLangs.has(ext.language)) {
                    showOcrBanner(
                        sameProblem
                            ? `Updated ${detected}() code (${(data.latency_ms / 1000).toFixed(1)}s) — kept current problem context & chat.`
                            : `Code extracted (${ext.language}, ${(data.latency_ms / 1000).toFixed(1)}s). Click Check & Get Hint to infer the problem or paste it in the Problem tab.`,
                        false
                    );
                } else {
                    showOcrBanner(
                        `Code extracted (${(data.latency_ms / 1000).toFixed(1)}s), but detected language isn't supported for sandbox runs. Live verifier supports Python, C++, C, Java, and JavaScript.`,
                        true
                    );
                }
            } else if (data.problem_extraction) {
                const p = data.problem_extraction;
                resetForNewProblem({ clearCode: false });
                $("input-problem").value = (p.title || "ocr_problem").toLowerCase().replace(/[^a-z0-9]+/g, "_").slice(0, 40);
                const parts = [p.statement];
                if (p.input_format) parts.push(`Input: ${p.input_format}`);
                if (p.output_format) parts.push(`Output: ${p.output_format}`);
                if (p.constraints) parts.push(`Constraints: ${p.constraints}`);
                if (Array.isArray(p.samples) && p.samples.length) {
                    parts.push(`Sample stdin:\n${p.samples[0].stdin}\nSample stdout:\n${p.samples[0].expected_stdout}`);
                }
                $("input-statement").value = parts.filter(Boolean).join("\n\n");
                showOcrBanner(`Extracted problem "${p.title}" (${(data.latency_ms / 1000).toFixed(1)}s). Previous context cleared.`, false);
            }
        } catch (err) {
            showOcrBanner(`OCR failed: ${err.message}`, true);
        }
    }

    async function loadMutants() {
        const resp = await fetch("/api/mutants", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                language: $("input-lang").value,
                code: $("input-code").value,
                base_id: $("input-problem").value || "sub",
                max_mutants: 6,
            }),
        });
        const data = await resp.json();
        const list = $("mutants-list");
        if (!data.mutants || !data.mutants.length) {
            list.innerHTML = `<p class="d-note">No first-order mutants generated for this snippet.</p>`;
            return;
        }
        list.innerHTML = data.mutants.map(
            (m) => `<div class="mutant-item"><strong>${escapeHtml(m.operator)}</strong> · line ${m.line}<pre>${escapeHtml(m.code)}</pre></div>`
        ).join("");
    }

    async function revealPostmortem() {
        if (!state.sessionId) return;
        if (!window.confirm("Reveal the private root-cause diagnosis for this unsolved submission?")) return;
        const resp = await fetch(`/api/session/${state.sessionId}/postmortem`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ confirm_reveal: true }),
        });
        const data = await resp.json();
        const box = $("postmortem-box");
        box.classList.remove("hidden");
        if (!resp.ok) {
            box.textContent = data.detail || "Unable to reveal.";
            return;
        }
        const diag = data.diagnosis_private || {};
        box.innerHTML = `<strong>Root cause:</strong> ${escapeHtml(diag.root_cause_summary || "n/a")}<br><strong>Misconception:</strong> ${escapeHtml(diag.misconception || "n/a")}`;
    }

    function exportReport() {
        if (!state.lastResult) return;
        const blob = new Blob([JSON.stringify(state.lastResult, null, 2)], { type: "application/json" });
        const a = document.createElement("a");
        a.href = URL.createObjectURL(blob);
        a.download = `unstuck_${$("input-problem").value || "session"}.json`;
        a.click();
        URL.revokeObjectURL(a.href);
    }

    function launchConfetti() {
        const canvas = $("confetti-canvas");
        const ctx = canvas.getContext("2d");
        canvas.width = window.innerWidth;
        canvas.height = window.innerHeight;
        const colors = ["#e06d3b", "#3eb489", "#f2efe9", "#dca036"];
        const pieces = Array.from({ length: 48 }, () => ({
            x: Math.random() * canvas.width, y: -10,
            vx: (Math.random() - 0.5) * 3.5, vy: 2.5 + Math.random() * 3.5,
            r: 4 + Math.random() * 3, c: colors[Math.floor(Math.random() * colors.length)],
        }));
        let f = 0;
        (function tick() {
            ctx.clearRect(0, 0, canvas.width, canvas.height);
            pieces.forEach((p) => { p.x += p.vx; p.y += p.vy; ctx.fillStyle = p.c; ctx.fillRect(p.x, p.y, p.r, p.r); });
            if (++f < 95) requestAnimationFrame(tick);
            else ctx.clearRect(0, 0, canvas.width, canvas.height);
        })();
    }

    // Event bindings
    $("btn-theme").addEventListener("click", () => applyTheme(state.theme === "dark" ? "light" : "dark"));
    $("mode-fast").addEventListener("click", () => { state.mode = "fast"; localStorage.setItem("unstuck_mode", "fast"); $("mode-fast").classList.add("active"); $("mode-deep").classList.remove("active"); });
    $("mode-deep").addEventListener("click", () => { state.mode = "deep"; localStorage.setItem("unstuck_mode", "deep"); $("mode-deep").classList.add("active"); $("mode-fast").classList.remove("active"); });

    $("preset-select").addEventListener("change", (e) => {
        if (e.target.value === "__custom__") {
            resetForNewProblem({ clearCode: true });
            return;
        }
        const p = state.presets.find((x) => x.id === e.target.value);
        if (p) applyPreset(p);
    });

    $("tab-code").addEventListener("click", () => setLeftTab("code"));
    $("tab-problem").addEventListener("click", () => setLeftTab("problem"));
    $("tc-tab-case").addEventListener("click", () => setDockTab("case"));
    $("tc-tab-details").addEventListener("click", () => setDockTab("details"));

    $("input-code").addEventListener("input", () => { updateGutter(); handleCodeChanged(); });
    $("input-code").addEventListener("scroll", () => { $("line-numbers").scrollTop = $("input-code").scrollTop; });
    $("input-code").addEventListener("keydown", (e) => {
        if (e.key === "Tab") {
            e.preventDefault();
            const el = e.target;
            const start = el.selectionStart, end = el.selectionEnd;
            el.value = el.value.slice(0, start) + "    " + el.value.slice(end);
            el.selectionStart = el.selectionEnd = start + 4;
            updateGutter();
            handleCodeChanged();
        }
    });

    $("btn-new-problem").addEventListener("click", () => resetForNewProblem({ clearCode: true }));
    $("btn-run-tests").addEventListener("click", runTestsOnly);
    $("btn-run").addEventListener("click", () => runStream({ source: "check", skipVerification: false }));
    $("input-lang").addEventListener("change", () => {
        updateLanguageStatus();
        markFingerprintState();
    });
    $("input-statement").addEventListener("input", () => markFingerprintState());
    $("btn-switch-lang").addEventListener("click", () => {
        if (!state.suggestedLanguage) return;
        $("input-lang").value = state.suggestedLanguage;
        $("lang-mismatch-banner").classList.add("hidden");
        state.suggestedLanguage = null;
        updateLanguageStatus();
        markFingerprintState();
    });
    $("lang-mismatch-close").addEventListener("click", () => $("lang-mismatch-banner").classList.add("hidden"));
    $("tone-simple").addEventListener("click", () => applyTutorTone("simple"));
    $("tone-standard").addEventListener("click", () => applyTutorTone("standard"));
    $("btn-send").addEventListener("click", () => runStream({ source: "chat", skipVerification: true }));
    $("input-message").addEventListener("keydown", (e) => {
        if (e.key === "Enter" && !e.shiftKey) {
            e.preventDefault();
            runStream({ source: "chat", skipVerification: true });
        }
    });
    $("btn-next-level").addEventListener("click", () => {
        if (state.hintLevel < 4) runStream({ source: "level", skipVerification: true, overrideLevel: state.hintLevel + 1 });
    });
    $("btn-tc-unlock").addEventListener("click", () => runStream({ source: "level", skipVerification: true, overrideLevel: 2 }));
    $("btn-ask-about-tc").addEventListener("click", () => {
        $("input-message").value = "Can you walk me through why my code produces the wrong output on this failing test case?";
        $("input-message").focus();
    });

    $("btn-clear-chat").addEventListener("click", resetChat);
    $("btn-inspector").addEventListener("click", () => openDrawer("pipeline"));
    $("btn-close-drawer").addEventListener("click", closeDrawer);
    $("drawer-backdrop").addEventListener("click", closeDrawer);
    document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeDrawer(); });
    document.querySelectorAll(".dtab").forEach((b) => b.addEventListener("click", () => setDrawerTab(b.dataset.dtab)));
    document.querySelectorAll(".lvl-btn").forEach((b) => b.addEventListener("click", () => setHintLevel(b.dataset.level)));

    $("btn-mutants").addEventListener("click", loadMutants);
    $("btn-postmortem").addEventListener("click", revealPostmortem);
    $("btn-export").addEventListener("click", exportReport);

    $("btn-ocr").addEventListener("click", () => $("ocr-file").click());
    $("ocr-file").addEventListener("change", (e) => handleOCRFile(e.target.files[0]));
    $("ocr-banner-close").addEventListener("click", () => $("ocr-banner").classList.add("hidden"));
    window.addEventListener("paste", (e) => {
        const item = Array.from(e.clipboardData?.items || []).find((i) => i.type.startsWith("image/"));
        if (item) handleOCRFile(item.getAsFile());
    });

    const dropTarget = $("drop-target");
    dropTarget.addEventListener("dragover", (e) => { e.preventDefault(); $("drop-overlay").classList.remove("hidden"); });
    dropTarget.addEventListener("dragleave", (e) => {
        if (e.target === dropTarget || e.target === $("drop-overlay")) $("drop-overlay").classList.add("hidden");
    });
    dropTarget.addEventListener("drop", (e) => {
        e.preventDefault();
        $("drop-overlay").classList.add("hidden");
        const file = e.dataTransfer?.files?.[0];
        if (file && file.type.startsWith("image/")) handleOCRFile(file);
    });

    applyTheme(state.theme);
    applyTutorTone(state.tutorTone);
    $(state.mode === "deep" ? "mode-deep" : "mode-fast").classList.add("active");
    $(state.mode === "deep" ? "mode-fast" : "mode-deep").classList.remove("active");
    setHintLevel(1);
    resetTrace();
    updateGutter();
    loadPresets();
})();