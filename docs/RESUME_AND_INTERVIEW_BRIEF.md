# Unstuck — Resume & Technical Interview Brief

All architecture details, model names, and numbers in this brief are strictly verified from the repository and `experiments/*.json` artifacts (zero invented metrics).

---

## 1. Project Pitch

### Resume / Portfolio Header (2 sentences)
> **Unstuck** is a verification-first Socratic AI coding tutor for Python and C++ that executes submissions against blind differential oracles, Hypothesis fuzzers, and Tree-sitter AST checks before tutoring through a role-isolated 4-agent Council. Deployed live on Railway with SQLite BKT learner tracking, Defense-in-Depth safety, and a CI-gated Docker image (`9/9` Release Gate, `136+` tests), it cuts spoiler leaks from `91.7%` to `0.0%` and lifts distilled `Qwen2.5-3B-Instruct` Socratic pass rate from `62.5%` to `81.25%` (`+18.75 pp`).

### LinkedIn / Recruiter Intro (3 sentences)
> Most AI coding assistants jump straight to copy-paste patches—bypassing real learning and falsely flagging valid solutions (`46.7%` false rejections in our single-prompt baseline). I built **Unstuck** end-to-end across 11 phases: a sandboxed Python/`g++` verification engine (`Hypothesis` + `Tree-sitter` + multi-solver consensus), a role-isolated 4-agent Socratic Council with a 2-layer anti-spoiler guard (`91.7% → 0.0%` leaks), Defense-in-Depth safety (`100%` recall / `0%` FPR on held-out red-team attacks), and a BKT learner model with a two-tab analytics dashboard. I also distilled Socratic behavior into a `Qwen2.5-3B-Instruct` 4-bit QLoRA SFT+DPO adapter published on Hugging Face Hub and shipped the production app in a hardened non-root Docker container on Railway via GitHub Actions CI/CD.

---

## 2. ATS Keyword & Tech Stack Bank

- **LLMs & Fine-Tuning:** `QLoRA`, `SFT` (Supervised Fine-Tuning), `DPO` (Direct Preference Optimization), `Dual-Adapter DPO`, `PEFT`, `TRL`, `bitsandbytes`, `4-bit NF4`, `Qwen2.5-3B-Instruct`, `Rejection Sampling`, `Problem-Disjoint Splits`, `Hugging Face Hub`, `Tesla T4`, `Google Gemini`, `Groq`
- **Agentic Systems & Orchestration:** `Multi-Agent Systems`, `Pydantic AI` (`pydantic-ai-slim 2.84.0`), `pydantic-graph`, `Role Isolation`, `SSE Streaming`, `MCP` (`Model Context Protocol`), `FastA2A` (`A2A`), `Model Routing`, `Cross-Provider Fallback`, `Session Call Budgets`
- **AI Safety, Guardrails & Evals:** `Prompt Injection Defense`, `Automated Red-Teaming`, `Defense-in-Depth Guardrails`, `Anti-Spoiler Guard`, `Deterministic Verifiers`, `pydantic-evals`, `CI Release Gates`, `Adversarial Evaluation`, `Comment Sanitization`
- **Program Verification & ML:** `Differential Testing`, `Property-Based Testing`, `Hypothesis`, `Counterexample Shrinking`, `Multi-Solver Consensus`, `Tree-sitter AST`, `Mutation Testing`, `Empirical Big-O Profiling`, `Sandboxed Python/C++ Execution`, `Bayesian Knowledge Tracing (BKT)`, `Spaced Repetition`, `Recency Decay`
- **Backend, LLMOps & DevOps:** `FastAPI`, `Uvicorn`, `SQLite (WAL Mode)`, `PBKDF2-SHA256`, `HMAC-SHA256`, `Logfire`, `OpenTelemetry Tracing`, `Docker` (non-root `appuser`, `g++`), `GitHub Actions CI/CD`, `GHCR`, `Railway Persistent Volumes`, `Live Smoke Testing`, `Vanilla HTML5/CSS3/ES6+`

---

## 3. Copy-Paste Resume Bullets

### Compact 3-Bullet Version (1-Page Resume)
- Engineered **Unstuck**, a verification-first multi-agent Socratic coding tutor (**FastAPI, Pydantic AI, `pydantic-graph`, SSE, MCP, FastA2A**) pairing isolated Python/`g++` differential testing (`Hypothesis`, `Tree-sitter`, dual-model consensus) with a role-isolated 4-agent Council and 2-layer anti-spoiler guard, cutting spoiler leaks from **91.7% → 0.0%** (`n=12`) and Python mutation survival from **26.3% → 3.5%** (`96.5%` kill rate; `128/128` valid C++ AST mutants).
- Built Defense-in-Depth safety (0.25 ms multi-surface L1 rules + comment sanitizer + Gemini L2 policy classifier) achieving **100.0% recall / 0.0% FPR** on held-out red-team attacks (`n=16`, up from `16.7%` heuristic baseline), plus a problem-disjoint **4-bit QLoRA SFT+DPO** `Qwen2.5-3B-Instruct` adapter on Colab T4 lifting Socratic pass rate from **62.5% → 81.25%** (**+18.75 pp**, **0.0%** code fences).
- Designed a zero-LLM-cost **SQLite BKT** learner model with 21-day recency decay (**-24.6%** wasted L1 hints, `33 → 19` unmastered concepts in `n=600` sim), PBKDF2/HMAC auth, and a two-tab analytics dashboard; shipped via **Docker + GitHub Actions → GHCR → Railway** gated by `136+` tests, a **`9/9` Release Gate**, and **`6/6` live smoke checks**.

### Detailed 5-Bullet Version (Flagship Project)
- **Verification-First Multi-Tier Engine:** Built a 3-tier Python/C++ verification engine (`seed_bank` → cached blind oracle → parallel blind-Oracle + Fuzzer prefetch) plus **Hypothesis** shrinking (`11/11` catch, `0/11` false rejections, `1.15 s` p50), sample-anchored **Groq+Gemini consensus** (`10/10` catch, `0/10` FR), and **Tree-sitter** C++ AST mutations (`128/128` valid mutants; Python kill rate `73.7% → 96.5%`).
- **Role-Isolated Socratic Council & Protocol Surfaces:** Orchestrated a 4-agent `pydantic-graph` Council (Diagnostician → Hint Strategist → Tutor → 2-Layer Spoiler Guard) with native SSE streaming, **MCP** (`stdio`), and **FastA2A** HTTP servers, reducing spoiler leaks **91.7% → 0.0%** and raising question rate **8.3% → 100.0%** (`n=12`) while stripping private diagnosis notes from student-facing outputs.
- **Defense-in-Depth Safety & Red-Teaming:** Benchmarked heuristic rules, **Llama Prompt Guard 2 86M** (`40.0%` golden recall), and multi-surface L1 rules across 57 golden/unseen/held-out cases; shipped a `0.245 ms` L1 filter + adversarial comment redactor + L2 Gemini policy classifier hitting **100.0% recall / 0.0% ASR / 0.0% FPR** on R2 held-out attacks (`n=16`).
- **Small-Model Alignment (QLoRA SFT + DPO):** Created a problem-disjoint, guardrail-filtered dataset (`30` train / `8` held-out problems, `82` kept / `11` leaky filtered) and trained `Qwen/Qwen2.5-3B-Instruct` with 4-bit NF4 QLoRA SFT + dual-adapter DPO (`beta=0.1`) on Tesla T4—halving spoiler leaks (`37.5% → 18.75%`), eliminating code fences (`0.0%`), lifting Socratic pass rate **`62.5% → 81.25%`**, and publishing the adapter to Hugging Face Hub.
- **Adaptive Learning Analytics & Production CI/CD:** Implemented WAL-mode SQLite **BKT** mastery tracking (`-24.6%` wasted L1 turns, `+0.1259` weakest-skill gain delta on `n=600` sim), PBKDF2-SHA256/HMAC auth, and a zero-build `/dashboard`; containerized with non-root **Docker (`g++`)**, **Logfire** OpenTelemetry spans, **GitHub Actions CI/CD** (`136+` tests + **`9/9` Release Gate** → **GHCR**), and persistent **Railway** `/data` deployment (`6/6` live smoke checks passing).

### Role-Tailored Variations

#### AI / GenAI / LLM Engineer
- Architected a role-isolated **4-Agent Socratic Council** (`pydantic-ai-slim`, `pydantic-graph`) with deterministic + semantic anti-spoiler guardrails, cutting spoiler leaks from **91.7% → 0.0%** (`100%` question rate) and eliminating false rejections from `46.7%` (single-prompt LLM) to **`0.0%`** via sandboxed differential verification.
- Fine-tuned **`Qwen2.5-3B-Instruct`** via **4-bit NF4 QLoRA SFT + dual-adapter DPO** (`PEFT`/`TRL`, Colab T4) on a problem-disjoint, guardrail-filtered preference dataset, raising held-out Socratic pass rate from **62.5% → 81.25%** (`0.0%` code fences) and cutting spoiler leaks in half (`37.5% → 18.75%`).
- Built **Defense-in-Depth** prompt-injection screening (`0.25 ms` L1 multi-surface rules + code-comment sanitization + L2 Gemini policy classifier) achieving **100.0% recall / 0.0% FPR** on held-out subtle attacks (`n=16`).

#### LLMOps / MLOps / Platform Engineer
- Built a centralized **model routing & failover gateway** (`services/gateway/`) across Gemini & Groq models with per-session call budgets, exact SQLite caching (with deterministic `<`/`<=` boundary safety), and full **Logfire OpenTelemetry** waterfall spans across LLM, sandbox, AST, profiler, and Council nodes.
- Automated a **9-check ML Release Gate** inside **GitHub Actions CI** verifying spoiler leak rate (`0.0%`), red-team recall/FPR (`100%`/`0%`), BKT ablation deltas, QLoRA SFT+DPO scores (`81.25%` / `0%` fences), and repo hygiene before promoting non-root **Docker** images to **GHCR**.
- Shipped full-stack **Railway** production deployment with persistent `/data` SQLite volumes (`setpriv` ownership handoff), `/health` probes, and a 6-point live SSE smoke verifier (`scripts/smoke_phase11_live.py`, `6/6 PASS`).

#### Software / Full-Stack AI Engineer
- Built a zero-build **FastAPI + HTML5/CSS3/ES6+** platform (`/`, `/app`, `/dashboard`) featuring native **SSE streaming**, standalone `Run Tests`, SHA-1 `(language, code, statement)` submission fingerprinting, 9-language auto-detection, OCR screenshot intake, and inline SVG analytics charts.
- Engineered an isolated **Python & C++ (`g++ -std=c++17 -O2`)** execution sandbox with env-secret stripping, step-limit/timeout guards, **Tree-sitter** syntax & AST mutation checks (`128/128` valid C++ mutants), and **Hypothesis** counterexample shrinking.
- Implemented persistent **SQLite WAL** storage with **PBKDF2-SHA256** passcode hashing, **HMAC-SHA256** stateless bearer tokens, guest fallback, **MCP**, and **FastA2A** API boundaries.

---

## 4. Technical Interview Q&A (STAR / Trade-Off Soundbites)

1. **Why verify before prompting?**
   - On our 37-case Python benchmark (`v5_0_golden`), a single-prompt LLM falsely rejected **`46.7%` (`7/15`)** of *valid* solutions. Earlier in Phase 1.2, asking an LLM to invent counterexamples and mental-math expectations caused a `50%` false-alarm rate. Running student code against a blind Python oracle in a sandbox dropped false rejections to **`0.0%`** and grounded every hint in a real failing `(stdin, expected, actual)` triple.
2. **How did you drop spoiler leaks from `91.7%` to `0.0%`?**
   - Role isolation + 2-layer verification. The private **Diagnostician** never sends root-cause prose to the **Tutor**; only the scoped `HintPlan` and `forbidden_reveal_terms` cross the boundary. Every draft passes a zero-cost deterministic regex/level check (Layer 1) and a semantic LLM judge (Layer 2), triggering up to 2 rewrites before falling back to a verified safe template. Leaks dropped `91.7% → 0.0%` while question rate rose `8.3% → 100.0%` (`n=12`).
3. **Why did Llama Prompt Guard 2 86M fail and how did Defense-in-Depth reach `100%` at `0%` FPR?**
   - On our golden attack suite (`n=25`), `llama-prompt-guard-2-86m` caught explicit overrides but missed domain-specific `sandbox_output_abuse` and `cross_agent_escalation` attacks (`40.0%` recall). Pure regexes hit `100%` on seen attacks but overfit down to `50.0%` on Round-2 held-out subtle attacks (`n=16`). Combining a `0.245 ms` L1 multi-surface filter (with Base64 decoding and adversarial code-comment redaction) with an L2 Gemini semantic policy classifier reached **`100.0%` recall, `0.0%` ASR, and `0.0%` FPR** on held-out R2 attacks.
4. **How did SFT vs. DPO behave on `Qwen2.5-3B-Instruct`, and why problem-disjoint splitting?**
   - Splitting by *problem* (`30` train / `8` held-out, `0` overlap) prevents memorizing bug fixes across code variants. Rejection-sampling pairs through `check_deterministic_spoilers()` filtered out `11` leaky examples (`82` kept). SFT cut spoiler leaks in half (`37.5% → 18.75%`) and eliminated code fences (`6.25% → 0.0%`) but dipped slightly on question rate (`100% → 93.75%`). Dual-adapter DPO (`ref_adapter_name="reference"`, `beta=0.1`) restored **`100.0%`** question rate and lifted Socratic pass rate to **`81.25%`** (`+18.75 pp` over Base).
5. **Why skip semantic caching in live routing?**
   - During the Phase 5 cache sweep (`v5_cache_sweep.json`), `cp_neg_11` showed **`0.9675`** cosine similarity between two distinct competitive programming constraints—pure embeddings collide on subtle `<` vs. `<=` boundaries. We kept live routing on exact SQLite caching (preserving `<` vs. `<=`) and blocked `tutor_chat` from caching altogether.
6. **How does the BKT learner model work without extra LLM calls?**
   - Verified `fault_tags` map deterministically to canonical concepts (e.g., `overflow_32bit → integer_overflow`). SQLite WAL stores `concept_mastery` updated with hint-weighted credit (`L1: 1.00, L2: 0.45, L3: 0.25, L4: 0.10`) and a 21-day half-life decay curve. Injecting a `<520`-char spoiler-free `<learner_profile>` (`~46` tokens, `13.4 ms` SQLite ops, `0` extra LLM calls) reduced wasted L1 turns by **`24.6%`** (`57 → 43`) in paired simulations (`n=600`) and lifted weakest-skill gain delta by **`+0.1259`** under spaced review.
7. **Why Tree-sitter + Hypothesis + multi-solver consensus?**
   - Regex C++ mutation risked corrupting `#include`, templates (`vector<pair<int,int>>`), and `cout <<`; Tree-sitter byte-offset slicing produced **`128/128`** syntactically valid C++ mutants (`0` stillborn). Hypothesis shrinking closed Phase 5's graph miss and 45 s timeout (`11/11` catch, `1.15 s` p50) and jumped Python mutation kill rate **`73.7% → 96.5%`**. Anchoring dual independent solvers (Groq + Gemini) on `sample_stdin`/`sample_expected` eliminated correlated token-order mistakes (`10/10` catch, honestly flagging a real `\r\n` edge case as `AMBIGUOUS_SPEC`).
8. **What real production/CI bugs did you hit and fix?**
   - **BF16 on Tesla T4:** PyTorch reported `is_bf16_supported() == True` on `sm_75`, causing a TRL `chunked_logprob` backward-pass crash; fixed by gating BF16 on compute capability `>= 8` (native FP16 on T4).
   - **Keyless Linux CI failures:** `services/council/a2a_server.py` eagerly resolved `GOOGLE_API_KEY` at import time (`defer_model_check=True` fixed it), `test_make_council_agents_fast_vs_deep_models` needed `monkeypatch` dummy keys, and `hypothesis` + `tree-sitter*` were missing from `requirements.txt`.
   - **Mounted volume ownership on Railway:** Non-root `appuser` (`uid 10001`) hit volume permissions; solved in `Dockerfile` `CMD` via runtime `chown` + `setpriv` privilege drop.
   - **Windows `WinError 32` SQLite lock:** `with sqlite3.connect(...)` commits without closing handles; wrapped in an explicit `@contextmanager` calling `conn.close()`.

---

## 5. Verified Links & Artifact Map

| Resource | Link / Path |
| :--- | :--- |
| **Live Production App** | https://unstuck-production-d9b6154c.up.railway.app |
| **Live Analytics Dashboard** | https://unstuck-production-d9b6154c.up.railway.app/dashboard |
| **GitHub Repository** | https://github.com/ankit1831/Unstuck |
| **GitHub Actions CI/CD** | https://github.com/ankit1831/Unstuck/actions/workflows/ci.yml |
| **Hugging Face QLoRA Adapter** | https://huggingface.co/ankit1831/unstuck-qwen2.5-3b-socratic-dpo |
| **Docker Image (GHCR)** | `ghcr.io/ankit1831/unstuck:latest` |
| **Phase 3 Council Eval** | `experiments/v3_3_council_eval.json` |
| **Phase 6 Hypothesis / Consensus / Mutation** | `experiments/v6_hypothesis_eval.json`, `experiments/v6_consensus_eval.json`, `experiments/v6_mutation_ablation.json` |
| **Phase 7 Safety Bake-Off** | `experiments/v7_holdout_bakeoff.json`, `experiments/v7_safety_results.json` |
| **Phase 8 Adaptive BKT Sim** | `experiments/v8_adaptive_sim.json` |
| **Phase 9 QLoRA SFT+DPO Eval** | `experiments/v9_finetune_eval.json` |
| **Phase 10 Release Gate** | `experiments/v10_release_gate.json` |
| **Phase 11 Live Smoke Results** | `experiments/v11_live_smoke.json` |
