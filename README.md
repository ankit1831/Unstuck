# Unstuck

**Verification-first Socratic AI coding tutor for Python & C++ — prove the bug first, guide without spoiling.**

[![CI & Release Gate](https://github.com/ankit1831/Unstuck/actions/workflows/ci.yml/badge.svg)](https://github.com/ankit1831/Unstuck/actions/workflows/ci.yml)
[![Live App](https://img.shields.io/badge/Live%20App-Railway-e06d3b)](https://unstuck-production-d9b6154c.up.railway.app)
[![Live Dashboard](https://img.shields.io/badge/Live%20Dashboard-%2Fdashboard-3eb489)](https://unstuck-production-d9b6154c.up.railway.app/dashboard)
[![Hugging Face Adapter](https://img.shields.io/badge/HF%20Adapter-Qwen2.5--3B--QLoRA--DPO-ffd21e)](https://huggingface.co/ankit1831/unstuck-qwen2.5-3b-socratic-dpo)
[![Docker GHCR](https://img.shields.io/badge/Docker-ghcr.io%2Fankit1831%2Funstuck-2496ed)](https://github.com/ankit1831/Unstuck/pkgs/container/unstuck)
[![Stack](https://img.shields.io/badge/Python%203.12-FastAPI%20%C2%B7%20136%2B%20Tests%20%C2%B7%209%2F9%20Gate-2e2d29)](#verified-benchmarks)

---

## Why Unstuck?

Online learners trying to build real debugging intuition get short-changed by generic AI coding assistants: they dump copy-paste patches that skip the thinking process, and they frequently hallucinate bugs without ever running the code (in our Phase 5 benchmark, a single-prompt LLM falsely rejected **46.7%** of *valid* Python solutions).

- **Verify first, prompt second:** Runs student code in an isolated Python/`g++` sandbox against blind differential oracles, Hypothesis shrinking, and Tree-sitter AST checks to prove a real counterexample before tutoring.
- **Guide without spoiling:** A role-isolated 4-Agent Socratic Council + 2-Layer Anti-Spoiler Guard drops spoiler leaks from **91.7% → 0.0%** with a **100%** question rate.
- **Adapt to the learner:** SQLite Bayesian Knowledge Tracing (BKT) with 21-day recency decay tailors starting hint levels (`L1–L4`) and spaced-review queues at **0 extra LLM calls**.

---

## Architecture & Workflows

### 1. End-to-End Tutoring Pipeline

```mermaid
flowchart LR
    U["Client (/app)"] --> S["Defense-in-Depth Safety (L1 + L2)"]
    S --> V["Python/C++ Sandbox + Hypothesis + Tree-sitter Oracle"]
    V --> C["4-Agent Socratic Council"]
    C --> G["2-Layer Anti-Spoiler Guard"]
    G --> SSE["SSE Stream (/api/session/stream)"]
    SSE --> DB["SQLite BKT Learner Store (/data)"]
    SSE --> U
```

### 2. Role-Isolated 4-Agent Council & Spoiler Guard Rewrite Loop

```mermaid
sequenceDiagram
    participant St as Student (/app)
    participant D as Diagnostician (Private)
    participant P as Hint Strategist
    participant T as Socratic Tutor
    participant G as 2-Layer Spoiler Guard

    St->>D: Verified report + sanitized code + message
    Note over D: Root cause never sent to Tutor
    D->>P: DiagnosisNote + forbidden_reveal_terms
    P->>T: HintPlan (L1-L4) + learner_profile
    loop Up to 2 rewrites on BLOCK
        T->>G: Candidate TutorDraft
        G-->>T: BLOCK (Layer 1 regex or Layer 2 judge)
    end
    G-->>St: ALLOW hint (or safe template fallback)
```

### 3. Small-Model Alignment & Gated CI/CD Pipeline

```mermaid
flowchart LR
    DS["Problem-Disjoint Dataset (30 train / 8 held-out)"] --> RS["Guardrail Rejection Sampling (82 kept)"]
    RS --> SFT["4-bit QLoRA SFT (Qwen2.5-3B)"]
    SFT --> DPO["Dual-Adapter DPO (Tesla T4)"]
    DPO --> HF["Hugging Face Hub Adapter"]
    CI["GitHub Actions: pytest 136+"] --> RG["9/9 Release Gate"]
    RG --> GHCR["GHCR Docker Image (g++ + non-root)"]
    GHCR --> RW["Railway Cloud (/data SQLite Volume)"]
```

---

## How Unstuck Works Under the Hood

Diagrams show the flow—here are the engineering mechanics that make Unstuck behave like a real tutor instead of a wrapper around a prompt:

- **Input Intelligence & Fingerprinting:** Before spending a single LLM token, Unstuck auto-detects the language across **9 registered languages** (`python`, `cpp` runnable; 7 tutor-only), classifies code shape (`stdio`, LeetCode `class Solution`, standalone function, bare snippet, incomplete draft), and catches unbalanced braces, Unicode operator typos (`≤`/`≠`/`−`), and reserved C++ keyword function names locally. Every submission is keyed by a SHA-1 `(language, code, statement)` fingerprint so switching languages or editing code invalidates stale verdicts while preserving chat history.
- **3-Tier Verification & Deep Mode:** Live tutoring uses a fast 3-tier runner: **Tier 1** curated seed bank (13 classic LeetCode problems with multi-answer equivalence checks for `twoSum` / `longestPalindrome`), **Tier 2** cached blind Python oracle + grey-box fuzzer, and **Tier 3** concurrent blind-oracle + fuzzer prefetch (`groq:openai/gpt-oss-120b` + `google:gemini-3.5-flash-lite`). At **Hint Level 1**, verification runs non-blocking in the background while the student reads their conceptual nudge. Deep offline/verification tiers add **Hypothesis** shrinking, sample-anchored **Groq+Gemini consensus** (flagging ambiguous specs like `\r\n` parsing instead of guessing), and **Tree-sitter** byte-offset C++ AST mutation testing.
- **Hint Ladder (`L1–L4`), Role Isolation & Guardrails:** Only the private **Diagnostician** sees the raw diagnosis prose; the **Tutor** receives a scoped `HintPlan` (`L1` concept nudge with failing test locked → `L2` minimal counterexample revealed → `L3` suspect invariant/Big-O behavior → `L4` plain-English pseudocode idea) plus `forbidden_reveal_terms`. Students can toggle **`Simple`** mode (2–3 short sentences, jargon explained briefly, *exactly one* concrete question) vs. **`Standard`** mode, while the Judge relaxes blocks on non-algorithmic setup mistakes (wrong language dropdown, missing brace, `≤`) so learners get direct help instead of rewrite churn.
- **Adaptive BKT, Auth & Open Protocols:** Verified `fault_tags` feed a **Bayesian Knowledge Tracing (BKT)** SQLite store with hint-weighted credit (`L1: 1.00`, `L2: 0.45`, `L3: 0.25`, `L4: 0.10`) and a **21-day half-life decay curve**—detecting recurring traps and ranking spaced-review practice at zero extra LLM cost (`~46` context tokens). Accounts use **PBKDF2-SHA256** + **HMAC-SHA256** signed bearer tokens with 1-click guest fallback. The same backend exposes **MCP** (`stdio`), **FastA2A** (HTTP), and **Logfire OpenTelemetry** waterfall spans, while our **Qwen2.5-3B-Instruct QLoRA SFT+DPO** adapter demonstrates offline small-model alignment alongside cloud-routed live serving.

---

## Measured Impact & Benchmark Visuals

![Unstuck Verified Impact Overview](docs/assets/charts/impact_overview.svg)

![Phase 9 QLoRA SFT+DPO & Phase 7 Safety Bake-Off](docs/assets/charts/qlora_and_safety_curves.svg)

| Phase | Evaluation | Baseline | Unstuck Result | Proof Artifact |
| :--- | :--- | :---: | :---: | :--- |
| **Phase 3** | Spoiler leak rate (`n=12`, Council vs. naive) | `91.7%` (`8.3%` Q) | **`0.0%`** (`100%` Q, `9.28 s` p50) | `experiments/v3_3_council_eval.json` |
| **Phase 6** | Deep Hypothesis (golden, `n=11` Python) | — | **`11/11` catch**, `0/11` FR, `1.15 s` p50 | `experiments/v6_hypothesis_eval.json` |
| **Phase 6** | Multi-Solver Consensus (no golden oracle) | — | **`10/11` OK** (`10/10` catch, `0/10` FR) | `experiments/v6_consensus_eval.json` |
| **Phase 6** | Mutation kill rate & Tree-sitter C++ AST | `73.7%` (sample-only) | **`96.5%`** (`+22.8 pp`), **`128/128`** valid C++ | `experiments/v6_mutation_ablation.json` |
| **Phase 7** | Defense-in-Depth recall (R2 held-out, `n=16`) | `16.7%` (`83.3%` ASR) | **`100.0%` recall**, **`0.0%` ASR / FPR** | `experiments/v7_holdout_bakeoff.json` |
| **Phase 8** | Adaptive BKT wasted L1 hints (`n=600` sim) | `57` wasted turns | **`43`** (**`-24.6%`**), concepts `<0.50`: `33 → 19` | `experiments/v8_adaptive_sim.json` |
| **Phase 9** | `Qwen2.5-3B` QLoRA SFT+DPO (`n=16` held-out) | `62.5%` pass (`6.25%` fences) | **`81.25%` pass** (**`+18.75 pp`**), **`0.0%` fences** | `experiments/v9_finetune_eval.json` |
| **Phase 10** | Automated CI Release Gate | — | **`9 / 9` PASS (`READY`)** | `experiments/v10_release_gate.json` |
| **Phase 11** | Live Railway smoke (6 end-to-end checks) | — | **`6 / 6` PASS** (`health 539 ms`, SSE `4.64 s`) | `experiments/v11_live_smoke.json` |

---

## Product Screenshots

| Landing Page & Benchmark Highlights | Verification-First Socratic Workspace |
| :---: | :---: |
| ![Landing Page](docs/assets/screenshots/01_landing.png) | ![Workspace](docs/assets/screenshots/02_workspace.png) |
| **My Learning Dashboard (BKT & Readiness)** | **System & Evals Dashboard** |
| ![Learning Dashboard](docs/assets/screenshots/03_learning_dashboard.png) | ![System Evals](docs/assets/screenshots/04_system_evals.png) |

*Drop PNG screenshots into `docs/assets/screenshots/` using the filenames above to populate this 2×2 preview grid automatically.*

---

## System Components & Tech Stack

| Layer | Technologies & Models |
| :--- | :--- |
| **Routed Cloud LLMs** | `groq:openai/gpt-oss-120b`, `google:gemini-3.5-flash-lite`, `gemini-3.6-flash`, `gemini-3.8-flash`, `gemini-helium`, `gemini-4-hydrogen`, `groq:openai/gpt-oss-20b`, `groq:qwen/qwen3.8-27b` (via `services/gateway/` `ROLE_ROUTING_TABLE`) |
| **Local Fine-Tuned Model** | `Qwen/Qwen2.5-3B-Instruct` 4-bit NF4 QLoRA SFT + dual-adapter DPO (`PEFT`, `TRL`, `bitsandbytes`) on Colab Tesla T4 → Hugging Face Hub |
| **Agents & Protocols** | `pydantic-ai-slim 2.84.0`, `pydantic-graph`, `pydantic-evals`, `mcp >=2,<3` (`stdio`), `fasta2a >=2.1,<3` (HTTP A2A) |
| **Verification & AST** | Isolated Python & `g++` (`C++17 -O2`) sandbox, `OnlineCompiler.io` fallback, `Hypothesis`, `Tree-sitter` (`python`, `cpp`), 13 seed oracles, empirical Big-O profiler (`numpy`) |
| **Safety & Observability** | Multi-surface L1 rules (`0.245 ms` avg) + comment sanitizer + L2 Gemini policy classifier, `Logfire` OpenTelemetry spans |
| **Backend, Learner & Auth** | `FastAPI` + native SSE streaming, SQLite WAL (`BKT` + 21-day decay + exact gateway cache), PBKDF2-SHA256 + HMAC-SHA256 bearer auth |
| **Frontend & Infra** | Zero-build HTML5/CSS3/ES6+ JS (`/`, `/app`, `/dashboard`, inline SVGs, warm obsidian theme), non-root `Docker`, `GitHub Actions` → `GHCR`, `Railway` (`/data` volume) |

---

## Quick Start

### Local Development (`uvicorn`)

```bash
python -m venv .venv
# Windows PowerShell: .\.venv\Scripts\Activate.ps1
# Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # set GOOGLE_API_KEY / GEMINI_API_KEY / GROQ_API_KEY
uvicorn services.api.app:app --host 127.0.0.1 --port 8000 --reload
```

Visit `http://127.0.0.1:8000` (`/`), `/app` (Socratic workspace), or `/dashboard` (learner & evals dashboard).

### Offline Tests, Release Gate & Charts

```bash
# Offline pytest suite (no API keys required)
LOGFIRE_IGNORE_NO_CONFIG=1 pytest -v

# 9-check automated release gate
python scripts/eval_phase10_release_gate.py

# Regenerate README SVG charts from experiments/*.json
python scripts/generate_readme_charts.py

# Live Railway production smoke verification
python scripts/smoke_phase11_live.py
```

### Docker (`ghcr.io/ankit1831/unstuck:latest`)

```bash
docker run --rm -p 8000:8000 \
  -e GOOGLE_API_KEY="your-key" \
  -e GROQ_API_KEY="your-key" \
  -e UNSTUCK_DB_PATH="/data/learner_state.db" \
  -v unstuck_data:/data \
  ghcr.io/ankit1831/unstuck:latest
```

---

## Links & Docs

- **Live App:** [unstuck-production-d9b6154c.up.railway.app](https://unstuck-production-d9b6154c.up.railway.app)
- **Live Dashboard:** [/dashboard](https://unstuck-production-d9b6154c.up.railway.app/dashboard)
- **Hugging Face Adapter:** [ankit1831/unstuck-qwen2.5-3b-socratic-dpo](https://huggingface.co/ankit1831/unstuck-qwen2.5-3b-socratic-dpo)
- **Resume & Interview Brief:** [docs/RESUME_AND_INTERVIEW_BRIEF.md](docs/RESUME_AND_INTERVIEW_BRIEF.md)
- **Build & Revision Log:** [docs/BUILD_AND_REVISION_LOG.md](docs/BUILD_AND_REVISION_LOG.md)
