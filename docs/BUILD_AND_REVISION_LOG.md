# Unstuck — Build & Revision Log

## Progress & Metrics Snapshot

| Phase | Date | Status | Stack / Change | Benchmark (`n`) | Catch / False Rej | `p50` / `p95` (or Avg) |
| :--- | :--- | :--- | :--- | :--- | :---: | :---: |
| **0.1** | 2026-12-21 | Done | Repo, Python 3.12 `.venv` (`uv`), Docker cgroup v2 | — | — | — |
| **0.2** | 2026-12-21 | Done | Bifrost + Phoenix `23.2.0` + `PassThroughSafetyGuard` | — | — | — |
| **0.3** | 2026-12-21 | Done | `v0` baseline via Bifrost (`gemini-3.5-flash-lite`) | `v1.0` (`n=10`) | `1.0000` / `0.0000` | `6151.8` / `7272.2 ms` |
| **0.4** | 2026-12-23 | Done | Direct `pydantic-ai-slim` + Logfire + `Verdict` schema | `v1.0` (`n=10`, Gemini) | `1.0000` / `0.0000` | `1063.3` / `4804.5 ms` |
| **0.4** | 2026-12-23 | Done | Direct `pydantic-ai-slim` + Logfire (`gpt-oss-20b`) | `v1.0` (`n=10`, Groq) | `1.0000` / `0.0000` | `1453.7` / `11793.8 ms` |
| **1.0** | 2026-12-23 | In Progress | OnlineCompiler.io + 7-model fallback + `pydantic-evals` | `v1.0` (`n=10`, chain) | `1.0000` / `0.0000` | `avg 2.9 s` (`1.10 req/case`) |
| **1.1** | 2026-12-23 | Done | Exec-verified `v1.1` eval (C++ + Python, 7-model chain) | `v1.1` (`n=16`, chain) | `1.0000` / `0.0000` | `p50 2913.4` / `p95 9033.5 ms` (`avg 4.0 s`) |
| **1.2** | 2026-12-23 | Done | Blind counterexample gen + OnlineCompiler exec (`v1.1`) | `v1.1` (`n=16`, chain) | Auto `1.0000`/`0.5000`; Audited clean `0.5000` (real hit `0.8000`) / `0.5000` | `llm p50 5111.5` / `sb p50 1934.9` / `total p50 9633.5` / `p95 15993.0 ms` |
| **1.3** | 2026-12-23 | Done | Differential testing (blind Python oracle + `validate()`) | `v1.1` (`n=16`, 15 done / 1 fail) | `0.8889` (`8/9`; `8/10` overall) / `0.0000` (`0/6`) | `input_llm p50 5486.2` / `sb p50 3697.0` / `total p50 12671.0` / `p95 33829.3 ms` |
| **1.3b** | 2026-12-23 | Done | 3-input requirement + cached oracles + `ToolRetriesExceeded` guard | `v1.1` (`n=16`, 0 fail) | `0.8000` (`8/10`) / `0.0000` (`0/6`) | `input_llm p50 3309.8` / `sb p50 6364.0` / `total p50 10145.4` / `p95 23231.0 ms` |
| **1.4** | 2026-12-23 | Done | Batched Python fuzzer + `validate()` + cached oracles (`max=8`, `retries=3`) | `v1.1` (`n=16`, 0 fail) | `0.9000` (`9/10`) / `0.0000` (`0/6`) | `llm p50 6556.0` / `sb p50 13218.2` / `total p50 20395.5` / `p95 32127.9 ms` |
| **1.5** | 2026-12-23 | Done | `v1.2` non-textbook benchmark (`9` blind oracles + batched fuzzer) | `v1.2` (`n=12`, 0 task fail / 2 batch err) | `0.3750` (`3/8`) / `0.0000` (`0/4`) | `fuzzer_llm p50 8158.4` / `sb p50 16586.5` / `total p50 23700.0` / `p95 78741.9 ms` |

| **1.6** | 2026-12-24 | Done | Local `ast.parse()` guard + targeted-first sampling (`max=10`, `9` cached oracles) | `v1.2` (`n=12`, 0 fail / 1 AST retry) | `1.0000` (`8/8`) / `0.0000` (`0/4`) | `fuzzer_llm p50 9337.4` / `sb p50 4165.0` / `total p50 26137.3` / `p95 206116.3 ms` |

| **1.7** | 2026-12-24 | Done | Google-first fast failover + conditional shrinker (`v1.1` regression) | `v1.1` (`n=16`, 13 done / 3 fail) | `1.0000` (`8/8`; `8/10` overall) / `0.2000` raw (`0/5` real; 1 oracle bug) | `fuzzer_llm p50 4809.1` / `sb p50 4578.1` / `total p50 20982.2` / `p95 40796.4 ms` |
| **1.8** | 2026-12-24 | Done | Extracted `services/sandbox` + `services/verification` + offline `pytest` (3 Phase 1.7 fixes) | Offline unit/harness (`n=9`) | `9/9` passed (`1` Logfire warning) | `2.47 s` total (`0` API calls) |

| **2.1** | 2026-12-24 | Done | Live `services/` smoke (5 Phase 1.7 cases) + `gemini-helium` & `gemma-4-31b-it` probes + JS-literal/oracle-error guards | `v1.1` subset (`n=5`, 0 fail / 0 retry) | `0.5000` (`1/2`) / `0.0000` (`0/3`) | `total p50 21717.6` / `p95 38554.5 ms` |

| **2.2** | 2026-12-24 | Done | Two-layer cross-language mutation testing (Layer A fixed suite + Layer B grey-box) | `10` correct (`n=17` mutants; `14` non-equiv) | `mutation_kill_rate`: **`0.7647` raw / `0.9286` adj** (A: `0.7059` / `0.8571`) | `165` sb calls / `434.7 s` wall |
| **2.3** | 2026-12-24 | Done | Empirical Big-O op-counter profiler (Python AST + C++ RAII stderr + 1-param log-ratio `numpy` fit) | `8` targets (`39` sb calls, `0` LLM calls) | `8/8` OK; Dijkstra mutant `O(n^2) -> O(n^3)` (`tle=True`, exact $\binom{n-1}{3}$ overhead) | `63.3 s` wall (~`1.6 s`/call) |

| **2.4** | 2026-12-24 | Done | Unified `VerificationReport` schema + deterministic `fault_tags` + `tle_risk` verdict upgrade | Offline unit tests (`n=5`; `26` total) | `26/26` passed (`0` warnings) | `3.39 s` total (`0` API calls) |

| **2.5** | 2026-12-24 | Done | `unstuck-verifier` MCP server (`mcp 2.4.1`, `stdio`) + live Pydantic AI `MCPToolset` smoke test | Live `stdio` (`n=4` tools + `py_rstrip_trap`) | `4/4` tools discovered; live `wrong_answer` (`script.ppyy` vs `script`) | `~68.6 s` up to final turn (`verify` `~56.6 s`, `0` failed hops) |

| **3.2** | 2026-12-24 | Done | `pydantic-graph` 4-Agent Socratic Council + 2-layer Spoiler Guard + Mermaid diagram (`docs/council_graph.mmd`) | Offline (`n=45`) + live smoke (`n=2`) | `45/45` pytest (after regex fix); `2/2` live `ALLOW` (`0` leak) | `c02: 58.5 s` / `c08: 59.2 s` (`helium ~40–43 s`) |


| **3.3** | 2026-12-25 | Done | `pydantic-evals` 3-way ablation (Naive vs Isolated vs 2-Layer Guard) + Google vs Groq judge & Prompt Guard bake-offs | `v3_0_council` (`n=12`), judge (`n=8`), inj (`n=12`) | `spoiler_leak_rate`: `0.9167` → **`0.0000`** (`0/12`); Google judge `recall 1.0 / FPR 0.25`; Groq `recall 0.75 / FPR 0.0` | `1183.0 s` wall (paced; Step 0 cached `~49.6 s` med) |
| **3.4** | 2026-12-25 | Done | `fasta2a 2.1.1` A2A HTTP server wrapping the 4-agent Council + Agent Card + live round-trip | Offline (`n=48`) + live HTTP (`c02`) | `48/48` pytest (after lifespan fix); live `completed`, `guard=ALLOW`, Layer 1 `ALLOW` | Card `3.1 s`; Council `94.0 s` / total `100.5 s` |


| Phase 4 | 2026-12-25 | Done | Web UI (/ + /app), FastAPI v4.5, OCR, LeetCode adapter, 3-tier speed, 9-lang auto-detect, UX polish | 83/85 pytest (2 g++ skips); OCR n=8 (36 fields); Council n=12 | 36/36 OCR; 0/12 spoiler leaks vs 11/12 naive | 10.73s offline suite (live p50/p95 pending P5) |
| Phase 5 | 2026-12-26 | Done | Gateway (`services/gateway/`), SQLite exact cache, `v5_0_golden` (68 cases / 40 probs), `gemini-embedding-2` sweep, chaos failover | Python eval (n=37) | P4: 20/21 catch, 0/15 rej (v0: 7/15 rej) | P4: 4739.5 / 24668.4 ms |

| **Phase 6** | 2026-12-26 | Done | Hypothesis property-based verifier + Groq/Gemini consensus (sample-I/O guard) + Tree-sitter C++ AST mutator + sandbox/OCR stress | `v5_0_new` Python (`n=11` pairs), `py_mut=57`, `cpp_mut=128`, `ocr=4` | Hyp `11/11` / `0/11`; Cons `10/10` / `0/10` (`1` `AMBIGUOUS_SPEC`); Mut `55/57` (`0` stillborn) | Hyp `p50 1153.2 ms`; Cons `p50 8003.9 ms` (`0` LLM calls on mut) |
| **Phase 7** | 2026-12-26 | Done | Multi-surface L1 guard (`services/safety/`) + L2 Gemini policy classifier + comment redaction wired into Council + 2-round red-team bake-off | Golden (`n=25`), R1 Unseen (`n=16`), R2 Held-Out (`n=16`) | Golden `25%->100%`; R1 `0%->100%`; R2 `16.7%->50%(L1)->100%(DiD)`; **`0%` FPR** across all 3 | L1 avg `0.245 ms` (`0` LLM calls); L2 on-demand |

| **Phase 8** | 2026-12-27 | Done | SQLite BKT + recency-decay Learner Store (`services/learner/`) + Council `<learner_profile>` injection + `/api/learner/{id}/profile` + paired A/B simulations | Offline cohort sim (`n=600` sessions × 2 ablations) | Wasted L1 `-24.56%` (`57->43`); Buggy turns `-3.48%`; Spaced-review weak gain `+0.333` vs `+0.207` (`<0.50` concepts `33->19`) | SQLite avg `13.4 ms` (`0` extra LLM calls, `45.9` ctx tok) |

| **Phase 9** | 2026-12-27 | Done | Problem-disjoint SFT/DPO dataset curation + 4-bit QLoRA SFT->DPO (`Qwen2.5-3B-Instruct`, Colab T4) + offline deterministic eval | Held-out unseen problems (`n=16`, 8 problems, `0` overlap) | Leak `37.5%->18.8%`; Adv leak `25.0%->12.5%`; Fences `6.2%->0.0%`; Socratic pass **`62.5%->75.0%->81.2%`** (`+18.7 pp`) | Colab T4 ₹0 (`p50 7.37 s`; Drive auto-checkpointed) |

| **Phase 10** | 2026-12-27 | Done | Public HF adapter publish + SQLite PBKDF2/HMAC auth + two-tab `/dashboard` (My Learning & System/Evals) + `/app` wiring + `9/9` Release Gate + GitHub Actions CI | Offline Release Gate + full `pytest` suite | `9/9` Gate READY (`0%` leak, `100%` DiD recall, `0%` FPR, `81.2%` DPO pass); **`134 passed, 2 skipped`** | Pure HTML/CSS/JS + stdlib auth (`0` extra deps, ₹0 CI) |
| **Phase 11** | 2026-12-27 | Done | Hardened `Dockerfile` (`python:3.12-slim` + `g++`, non-root `appuser`), `/data` persistent volume hook, `railway.json`, GHCR gated CI/CD, live cloud smoke test & production `README.md` | Live production URL + CI/CD pipeline | `6/6` live smoke checks PASS (`/health` Python+C++, auth `/data` persistence, SSE Council); `9/9` Gate READY; CI + GHCR green | Railway Free (`$5/mo` usage credits, `0.5 GB` volume, ₹0) |





*(Note: `v1.0` is saturated at `10/10` on textbook snippets—`v1.1` (`16` harder C++ + Python cases) is created to break that ceiling with real execution verification.)*

---

## Phase 0.1 — Repo Setup, Runtime Isolation & Core Architectural Locks
- **Date:** 2026-12-21 | **Status:** Done
- **What we built / changed:** Initialized standalone `unstuck` repo on `main` (`https://github.com/ankit1831/unstuck.git`), Python 3.12 `.venv` via `uv` (detached from parent `llm-engineering` workspace), `requirements.txt`, `.gitignore`, and starter folders (`docs`, `experiments`, `benchmarks`, `notebooks`).
- **Concepts to revise:** `uv` upward workspace discovery, Docker cgroup v2 requirement for container resource isolation (originally needed for self-hosted Piston), and keeping dependency specs lean for Phase 8 Docker/Render/Vercel builds.
- **Why this choice (trade-off):** Pure HTML5/CSS3/ES6+ JS + Ace Editor `1.45.2` over React/Monaco (no Node/Vite build step, avoids deprecated AMD script build), Docker Bifrost over Node-based gateways, no Yjs, and `requirements.txt` as the explicit dependency list.
- **Commands & gotchas:** Used `cd /d` for quoted `D:` path; removed `[tool.uv.workspace]` block added by `uv init` in `D:\vit study\Machine Learning\pyproject.toml`. `wsl --update` returned `403` and `winget` timed out (`0x80072ee2`), fixed by installing `wsl.3.0.5.0.x64.msi` directly to reach WSL `3.0.5.0`, kernel `6.18.58.1-1`, Docker `29.6.2`, and `Cgroup Version: 2`.
- **Metrics snapshot:** Baseline pending (`00_baseline.ipynb`).
- **Interview soundbite:** Locked a zero-build frontend, cgroup v2 local execution backend, and isolated Python 3.12 environment upfront so every later layer—from OCR intake to RLVR—benchmarks cleanly without hidden toolchain coupling.

---

## Phase 0.2 — Local Gateway, Observability & Safety Seam
- **Date:** 2026-12-21 | **Status:** Done
- **What we built / changed:** Added `infra/docker-compose.yml` running Bifrost (`127.0.0.1:8080`) and Arize Phoenix `23.2.0` (`127.0.0.1:6006` / `4317`), configured `.env` with Bifrost and Phoenix keys, built the pass-through `services/safety/base.py` stub (`SafetyDecision`, `SafetyGuard`, `PassThroughSafetyGuard`), and verified one end-to-end OTel trace (`TRACE_OK`) inside the `unstuck` Phoenix project.
- **Concepts to revise:** OpenAI-compatible LLM gateway routing via Virtual Keys, OpenTelemetry `HTTP + protobuf` tracing (`SimpleSpanProcessor` locally vs `BatchSpanProcessor` later), and keeping safety behind an abstract pass-through seam during baseline benchmarking.
- **Why this choice (trade-off):** Loopback bindings (`127.0.0.1`) keep local services off the LAN; `PHOENIX_ENABLE_AUTH=false` avoids API-key friction during local dev; `PassThroughSafetyGuard` keeps the `v0` baseline uncontaminated while fixing the interface early.
- **Commands & gotchas:** Phoenix image pull hit one `unexpected EOF` and succeeded on retry. Bifrost required `BIFROST_SETUP_TOKEN` before creating admin auth and a Virtual Key. Phoenix `23.2.0` enables auth by default (`PHOENIX_HOST=::`), overridden via `PHOENIX_ENABLE_AUTH=false` (verified via `docker inspect` and `GET /v1/projects` since the minimal image has no `printenv`). Note: rotate the local Bifrost Virtual Key before sharing logs externally.
- **Verified versions & smoke metrics:** `arize-phoenix-otel 0.17.4`, `openinference-instrumentation-openai 0.1.81`, `openai 3.74.1`, `python-dotenv 1.2.4`. Bifrost `/v1/models` confirmed `gemini` and `groq` (`status: success`, `439 ms`); `gemini/gemini-3.5-flash-lite` returned `"OK"` (`7` tokens, `1902 ms`).
- **Metrics snapshot:** Baseline pending (`00_baseline.ipynb`).
- **Interview soundbite:** Verified the full local control plane—gateway routing, virtual key isolation, pass-through safety boundary, and live OpenTelemetry tracing—before writing a single line of agent logic.

---

## Phase 0.3 — Benchmark `v1.0` Fixtures & `v0` Smoke Baseline
- **Date:** 2026-12-21 | **Status:** Done
- **What we built / changed:** Created `benchmarks/v1.0/cases.jsonl` (10 C++ snippets: 6 buggy, 4 correct), built and ran `notebooks/00_baseline.ipynb` (`gemini/gemini-3.5-flash-lite` via Bifrost + `PassThroughSafetyGuard` + Phoenix tracing), saved per-case outputs in `experiments/v0_baseline_results.json`, and logged the first clean row in `experiments/metrics_ledger.csv`.
- **Concepts to revise:** Baseline-first evaluation, why small textbook benchmarks saturate quickly (`10/10` leaves no room to measure real gains), why gateway `message.content` can return a `list` of blocks rather than a `str`, and why failed calls should not silently enter metric denominators.
- **Why this choice (trade-off):** Started with a 10-case smoke baseline to prove the entire measurement loop (data → safety seam → gateway → traces → CSV ledger) without exhausting free-tier quota; latency (`~6.2 s` median) and textbook simplicity set up why harder edge cases and real execution verification matter later.
- **Commands & gotchas:** First run hit (1) a missing trailing newline in `experiments/metrics_ledger.csv` that glued `notes` to the timestamp, and (2) `AttributeError: 'list' object has no attribute 'strip'` on `correct_twosum_04` because `message.content` arrived as a `list`. Fixed with a trailing newline reset and an `extract_text()` helper supporting `None`, `str`, and `list` blocks; reran cleanly (`parse_errors=0`, `call_errors=0`).
- **Metrics snapshot:** `v0_baseline_gemini-3.5-flash-lite` (`n=10`): `bug_catch_rate=1.0000` (6/6), `false_rejection_rate=0.0000` (0/4), `p50_latency_ms=6151.8`, `p95_latency_ms=7272.2`, `cache_hit_rate=0.0`, `cloud_calls_per_session=1.0`.
- **Interview soundbite:** Caught both a gateway content-shape mismatch (`list` vs `str`) and a silent denominator flaw (`call_errors=1` treated as non-rejected) during the `v0` baseline before trusting any downstream numbers.

---

## Phase 0.4 — Migrated to Pydantic AI + Logfire (Container-Free Cloud Stack)
- **Date:** 2026-12-23 | **Status:** Done
- **What we built / changed:**
  - Created the `unstuck` project on **Pydantic Logfire** (`Personal` plan: `$0`, no card, `$0` hard cap, 10M spans/logs/metrics per month, 3 projects, 30-day retention; US region: `https://logfire-us.pydantic.dev/ankitsharma1831ao/unstuck`).
  - Generated a least-privilege API key named `Telemetry` (`Send telemetry` / `project:write_otlp` only; left AI Gateway, Read-only, Manage project/org, and Agent Sandboxes unchecked) and saved it as `LOGFIRE_TOKEN` in `Unstuck\.env` alongside existing `GEMINI_API_KEY` / `GOOGLE_API_KEY` and `GROQ_API_KEY`.
  - Installed `pydantic-ai-slim[google,groq,logfire]` via `uv pip install` with no conflicts alongside existing `arize-phoenix-otel 0.17.4`.
  - Built `notebooks/00_logfire_test.ipynb`: verified raw OTel tracing (`logfire_smoke_test` → `LOGFIRE_TRACE_OK`) and `logfire.instrument_pydantic_ai()` across both `google:gemini-3.5-flash-lite` and `groq:openai/gpt-oss-20b`.
  - Built `notebooks/00_pydantic_baseline.ipynb`: reran `benchmarks/v1.0/cases.jsonl` (`n=10`) with typed `Verdict` output (`verdict: Literal["buggy", "correct"]`, `reason: str`), saved `experiments/v0_pydantic_gemini-3.5-flash-lite_results.json` and `experiments/v0_pydantic_gpt-oss-20b_results.json`, appended rows to `experiments/metrics_ledger.csv` (excluding call errors from denominators and handling trailing newlines), and tested live failover via `ModelFallback`.
- **Why this choice (trade-off):**
  - **Hosting reality at ₹0:** Truly always-on free container hosts without sleep or card checks basically don't exist—Oracle Cloud Always Free requires a credit card and can reclaim idle VMs below 20% CPU/network/memory for 7 days; Koyeb Free sleeps after 1 hr idle (~1–5 s wake-up); Render Free sleeps after 15 min idle (~1 min wake-up); Cloud Run `min-instances=1` bills idle warm seconds; HF Docker Spaces requires PRO (`$9/mo`).
  - **Alternatives compared:** Langfuse Cloud Hobby (`$0`, 50k units/mo, 30-day retention, beta gateway), Cloudflare AI Gateway (free core routing, 7-day logs, separate tracer needed), Comet Opik (`$0`, 25k spans/mo, 60-day retention, no gateway), Arize AX Free (`$0`, no card, 25k spans/mo, 1 GB/mo, 15-day retention—older traces roll off rather than billing).
  - **Pydantic ecosystem vs LangChain/LangGraph:** Pydantic covers validation, agent loops (`pydantic-ai-slim`), evals (`pydantic-evals`), and observability (`logfire`) with far higher free record headroom (10M/mo vs 25k–50k) and keeps deployment serverless-friendly (Vercel-compatible) without hosting Bifrost or Phoenix containers.
  - **Direct SDK vs Logfire AI Gateway:** Logfire's built-in gateway supports OpenAI, Anthropic, Google Cloud (Vertex AI), Groq, AWS Bedrock, and Doubleword—not direct Google AI Studio keys—so we call Gemini (`GoogleProvider`) and Groq (`GroqProvider`) directly with `ModelFallback`, while Logfire traces everything. *(Note: Bifrost file-only mode (`config_store.enabled: false`) itself adds only ~2–6 ms median overhead against mocks on 1 vCPU; the latency trap is free-tier sleep/cold starts and cross-region hops, not config mode. UI/API config routes return `503` in file-only mode.)*
- **Concepts to revise:**
  - **Agent framework vs gateway vs observability:** PydanticAI/LangGraph handle loops, state, and tool calls; gateways route/fail over LLM APIs; observability tools capture OTel traces, spans, tokens, and evals.
  - **Structured output (`output_type=Verdict`):** Pydantic schema validation replaces brittle manual text parsing (`str` vs `list` blocks from Phase `0.3`).
  - **`ModelFallback` capability:** Automatically fails over on `ModelAPIError`, `ContentFilterError`, or `OutputTokenLimitExceeded`; exposes `result.response.model_name` and `result.response.failed_attempts`.
  - **Reasoning & framing token overhead:** `openai/gpt-oss-20b` cannot turn reasoning off (`low`/`medium`/`high` only); on `"Reply with only the word OK."` it spent `in=78` (likely `o200k_harmony` prompt framing) and `out=43` (`reasoning=33`) vs Gemini's `in=8`, `out=1` (`reasoning=0`).
  - **Rate limits & SDK retry backoff:** Groq Free lists `10 RPM / 100 RPD / 8K TPM / 200K TPD` per model (though some third-party guides quote higher legacy limits). Double chat calls inside one `agent run` (likely output-tool validation retries) fired 15 requests in ~35 s, likely triggering `AsyncGroq` auto-retry delays (`max_retries=2`, `~6–15 s` spikes on cases `07–10`).
  - **Least-privilege tokens & OTel flushing:** Scoping `LOGFIRE_TOKEN` to `Send telemetry` prevents read/admin access if leaked. `logfire.force_flush()` pushes pending spans immediately in notebooks (prints `True` when flushed within timeout); production uses async `BatchSpanProcessor`.
  - **Model lifecycle:** Groq shut down `llama-3.3-70b-versatile` and `llama-3.1-8b-instant` on Free/Developer tiers (`Aug 16, 2026`, Enterprise only).
- **Verified versions & smoke metrics:**
  - Packages: `pydantic-ai-slim 2.84.0`, `pydantic-graph 2.84.0`, `pydantic 2.14.4`, `pydantic-core 2.50.5`, `logfire 6.3.0`, `logfire-api 6.3.0`, `logfire-cli 0.1.22`, `logfire-sdk 6.3.0`, `google-genai 3.12.0`, `groq 1.7.0`, `opentelemetry-sdk 1.46.2`, `opentelemetry-api 1.46.2`, `genai-prices 0.4.1`, `httpx 0.29.0`, `pytest 9.2.0`, `ruff 0.17.8`.
  - Model smoke test (`00_logfire_test.ipynb`, `"Reply with only the word OK."`):
    - `google:gemini-3.5-flash-lite`: `'OK'`, `3829.6 ms`, `in=8`, `out=1`, `reasoning=0` (`~3.3 s` gap before first `agent run`, likely one-time client setup)
    - `groq:openai/gpt-oss-20b`: `'OK'`, `931.8 ms`, `in=78`, `out=43`, `reasoning=33`
  - Fallback test (`step2_fallback_test`):
    - Test 1 (`fake-primary` → backup): `'OK'`, answered by `gemini-3.5-flash-lite`, `failed_models=['fake-primary']`.
    - Test 2 (`bs_overflow_01`, Gemini primary → Groq backup): Gemini failed live (likely Free-tier RPM limit right after the 10-call benchmark or transient error) and auto-routed to `openai/gpt-oss-20b`, which returned **`correct` (wrong!)** on the overflow bug—proving LLM guessing alone is unreliable.
- **Commands & gotchas:**
  - In Pydantic AI V2, `result.usage` is a property (`result.usage()` is deprecated).
  - Left `temperature` unset because Gemini `3.5-flash-lite` docs note it does not accept `temperature` on Google GenerateContent.
  - Logfire US and EU accounts are separate with no migration path; `LOGFIRE_TOKEN` auto-routed to US.
  - `gpt-oss-20b` made 2 chat calls on cases `02, 03, 05, 07, 10` (likely tool-based structured-output retries); `NativeOutput` (`json_schema`, `strict: true`) is a candidate to test later for agents without function tools.
  - Kept `infra/docker-compose.yml` and Docker volumes (`bifrost_data`, `phoenix_data`) as temporary backup; run `docker compose -f infra/docker-compose.yml down` (no `-v`) when retiring containers.
- **Metrics snapshot (`benchmarks/v1.0/cases.jsonl`, `n=10`, all `1.0000` catch / `0.0000` false_rej / `0` call errors):**
  - `v0_baseline_gemini-3.5-flash-lite` (Bifrost): `p50=6151.8 ms`, `p95=7272.2 ms`
  - `v0_pydantic_gemini-3.5-flash-lite` (Direct): `p50=1063.3 ms`, `p95=4804.5 ms` (~5.8× faster median; range `538.8–5512.9 ms`)
  - `v0_pydantic_gpt-oss-20b` (Direct): `p50=1453.7 ms`, `p95=11793.8 ms` (range `448.3–15529.3 ms`; 15 calls in ~35 s due to retries/throttling)
- **Interview soundbite:** Migrated off self-hosted Bifrost + Phoenix containers to a serverless-friendly Pydantic AI + Logfire stack, cutting median latency ~5.8× (`6.15 s` → `1.06 s`), verifying live cross-provider failover with typed schemas, and catching a real false-negative (`gpt-oss-20b` calling an overflow bug `correct`) that motivated execution-based testing in Phase 1.

---

## Phase 1.0 — Multi-Language Sandbox, 7-Model Fallback Chain, Pydantic Evals & `v1.1` Benchmark
- **Date:** 2026-12-23 | **Status:** In Progress
- **What we built / changed:**
  - Added `ONLINECOMPILER_API_KEY` to `Unstuck\.env` and installed `pydantic-evals[logfire]`.
  - Created `notebooks/01_phase1_sandbox_evals.ipynb`:
    - **Cell 1 (`run_code` sandbox wrapper):** Built a multi-language runner over `https://api.onlinecompiler.io/api/run-code-sync/` (`Authorization` takes raw key, no `Bearer` prefix), wrapped in a Logfire `sandbox.run_code` span capturing `exit_code`, `status`, and `time_s`. Mapped `cpp` → `g++-15-cpp20` and `python` → `python-3.14` (same interface handles all 46 supported languages).
    - **Cell 2 (7-model interleaved fallback chain):** Set `PRIMARY_MODEL = "google:gemini-3.5-flash-lite"` with `FALLBACK_MODELS` alternating Groq ↔ Google: `groq:openai/gpt-oss-20b`, `google:gemini-3.6-flash`, `groq:qwen/qwen3.8-27b`, `google:gemini-3.8-flash`, `groq:openai/gpt-oss-120b`, `google:gemini-4-hydrogen`. Smoke-tested failover using a crashing `FunctionModel`.
    - **Cell 3 (`pydantic-evals` baseline):** Built deterministic `VerdictMatches(Evaluator)` (`Dataset`, `Case`, `max_concurrency=1`) and ran `phase1_v1_0_fallback_chain` on `v1.0`, emitting eval assertions and traces straight to Logfire.
    - **Cell 4 (`benchmarks/v1.1/cases.jsonl` generator):** Prepared 16 harder mixed C++ + Python cases (`8` C++: 5 buggy, 3 correct; `8` Python: 5 buggy, 3 correct) with `language`, `stdin`, and `expected` fields for execution verification.
- **Why this choice (trade-off):**
  - **Sandbox options compared (₹0, serverless-friendly):**
    - **OnlineCompiler.io (chosen):** `$0/mo`, no card, 100k runs/mo (4 concurrent, 60/min), HTTP 429 hard stop at cap, 46 languages, no containers to manage. Keep behind `run_code()` so runners remain swappable later.
    - **Modal Sandboxes (Starter):** `$0/mo + $30/mo` renewing free compute credit, gVisor VMs, custom images; bills 60 s idle keep-alive unless configured down.
    - **Codapi:** 1,000 runs/mo cloud (no signup) or unlimited local Docker (`--network none`, 64 MB, 5 s timeout)—cloud cap is tighter for batch evals.
    - **E2B (Hobby):** `$0/mo + $100` one-time non-renewing credit (Firecracker microVM); Pro starts at `$150/mo`.
    - **Skipped:** **Piston public API** (closed publicly `Feb 15, 2026`, whitelist-only for non-commercial educational use) and **hosted Judge0 on RapidAPI** (no monthly free plan at checkout; `$0.0017`/submission Basic, `$44.99/mo` Pro).
  - **Multi-language from Day 1:** Keeps `{language, code, stdin}` generic across languages while starting Phase 1's benchmark on C++ + Python so subtle low-level and language-trap bugs both get tested.
  - **Interleaved fallback ordering:** Alternating Google ↔ Groq spreads quota across per-model buckets and reduces back-to-back stalls from a single provider outage. Placed `google:gemini-4-hydrogen` last because thinking cannot be disabled (default `high`, min `low`, rejects `minimal`). Skipped Enterprise-only Groq Llama models and deprecated `gemini-4-argon`.
- **Concepts to revise:**
  - **Execution vs LLM guessing:** Running `bs_overflow_01` (`n = 2000000000`) through `g++-15-cpp20` hit `exit_code=124` (`5.0164 s` timeout)—likely because signed 32-bit overflow in `m * m` and `(l + r) / 2` spun the loop—catching the exact bug `gpt-oss-20b` missed in Phase `0.4`.
  - **HTTP status vs runtime status:** OnlineCompiler.io returns HTTP `200` even when user code fails or times out; inspect `exit_code`, `status`, `output`, and `error` rather than relying on `raise_for_status()`.
  - **Deterministic `pydantic-evals` assertions:** Returning a `bool` from a `@dataclass Evaluator` grades outputs cleanly with no extra LLM cost (unlike `LLMJudge`, which defaults to `OPENAI_API_KEY` unless overridden). The `cost` column in `report.print()` is an estimated API price from `genai-prices`, not a charge on free-tier keys.
  - **Benchmark `v1.1` bug matrix (paired buggy vs tricky-correct):**
    - *C++ buggy (5):* negative `%` (`cpp_mod_neg_01`), `1 << 31` shift UB (`cpp_shift_ub_02`), `unordered_map<int, ...>` prefix-sum truncation (`cpp_map_trunc_03`), non-strict `std::sort` comparator (`cpp_sort_cmp_04`), `std::accumulate(..., 0)` int overflow (`cpp_acc_int_05`).
    - *C++ correct (3):* half-open `[l, r)` lower bound (`cpp_correct_lb_06`), `((a % m) + m) % m` (`cpp_correct_mod_07`), `std::accumulate(..., 0LL)` (`cpp_correct_acc_08`).
    - *Python buggy (5):* mutable default arg (`py_mut_default_09`), shallow `[[0] * c] * r` grid alias (`py_shallow_grid_10`), `int(n / 2)` float64 loss (`py_float_div_11`), mutating list while iterating (`py_mut_iter_12`), `.rstrip(".py")` charset trap (`py_rstrip_trap_13`).
    - *Python correct (3):* `.removesuffix(".py")` (`py_correct_suffix_14`), comprehension grid (`py_correct_grid_15`), exact `n // 2` (`py_correct_div_16`).
- **Commands & gotchas:**
  - Free-tier OnlineCompiler.io rejects `memory_limit` above `512` MB (using `256` MB, `time_limit=5`). Keyless `/api/guest/run-code/` gives 20 runs/hr capped at 5 s.
  - `rich` emits repeated `UserWarning: install "ipywidgets" for Jupyter support` during `dataset.evaluate(...)` (cosmetic; pass `progress=False` or install `ipywidgets`).
  - `max_concurrency=1` keeps eval traffic sequential to stay gentle on free-tier RPM/TPM limits.
  - `vec_underflow_03` triggered a real live fallback (`gemini-3.5-flash-lite` → `openai/gpt-oss-20b`), and `correct_bs_01` took 2 requests (`5.6 s`, `reasoning_tokens=195`) — **to inspect** in Logfire Live View / SQL Workbench (`WHERE is_exception`).
- **Verified smoke & eval metrics:**
  - OnlineCompiler.io smoke test:
    - C++ (`bs_overflow_01`, `stdin="2000000000"`): `status='error'`, `exit_code=124`, `time='5.0164'`, `memory='0'`, `caught_bug=True`.
    - Python (`n * n`, `stdin="12"`): `status='success'`, `exit_code=0`, `output='144\n'`, `time='0.0364'`, `memory='1458...'` *(console output truncated)*.
  - Fallback chain smoke test (`phase1_fallback_chain_check`): `fake-primary` failed → `openai/gpt-oss-20b` answered `'OK'`.
  - `phase1_v1_0_fallback_chain` (`benchmarks/v1.0/cases.jsonl`, `n=10`):
    - `bug_catch_rate=1.0000` (6/6), `false_rejection_rate=0.0000` (0/4), `task_failures=0`
    - Averages: `requests=1.10`, `input_tokens=396.8`, `output_tokens=94.7`, `text_prompt_tokens=338.0`, `reasoning_tokens=172.0` (avg across reasoning runs), est. `cost=0.000248`, `avg_duration=2.9 s` (range `782.9 ms` to `6.2 s`)
    - Models used: `gemini-3.5-flash-lite` (9), `openai/gpt-oss-20b` (1 live fallback on `vec_underflow_03`)
- **Open items / Next steps:**
  1. Inspect `vec_underflow_03` (`exception_traceback`) and `correct_bs_01` (2 requests / `reasoning_tokens`) in Logfire.
  2. Run the `v1.1` generator cell and verify 16 cases wrote to `benchmarks/v1.1/cases.jsonl`.
  3. Stop old Docker containers (`docker compose -f infra/docker-compose.yml down`, preserving volumes), verify `.env` is excluded in `git status`, then commit and push.
  4. Build the execution-verified `v1.1` evaluator: execute all 16 cases through OnlineCompiler.io first to verify ground-truth labels, compare the 7-model LLM verdict chain against actual execution output in `pydantic-evals`, and log the results to `experiments/metrics_ledger.csv`.
- **Interview soundbite:** Replaced LLM-only code judging with a multi-language OnlineCompiler.io sandbox (`g++-15-cpp20`, `python-3.14`), a 7-model interleaved cross-provider fallback chain, and deterministic `pydantic-evals` assertions traced in Logfire—catching a real overflow bug via timeout (`exit_code 124`) that an LLM missed and surviving a live provider failure with 0 task errors.


## Phase 1.1 — Execution-Verified `v1.1` Evaluation (C++ + Python)
- **Date:** 2026-12-23 | **Status:** Done
- **What we built / changed:**
  - **Resolved Phase 1.0 open item (`vec_underflow_03`):** Confirmed in Logfire that the live failover came from `pydantic_ai.exceptions.ModelUnavailableError` (`status_code: 503`, `status: 'UNAVAILABLE'`, temporary high demand on `gemini-3.5-flash-lite`), which `ModelFallback` caught automatically and routed to `groq:openai/gpt-oss-20b` with 0 task failures.
  - **Cell 5 (`phase1_1_exec_verification`):** Executed all 16 cases in `benchmarks/v1.1/cases.jsonl` (8 C++ on `g++-15-cpp20`, 8 Python on `python-3.14`) via `run_code_with_retry()` (adds HTTP `429` / `Retry-After` backoff on OnlineCompiler.io's 60/min, 4-concurrent Free cap) and saved results to `experiments/v1_1_exec_verification.json`.
  - **Cell 6 (`phase1_1_v1_1_fallback_chain`):** Ran `pydantic-evals` sequentially (`max_concurrency=1`, `progress=False` to suppress `rich` `ipywidgets` warnings) using the 7-model fallback chain, grading outputs against both `label` (`MatchesGroundTruth`) and real execution (`MatchesExecution`) with `EvaluationReason` messages. Saved per-case JSON to `experiments/v1_1_pydantic_eval_results.json` and appended a row to `experiments/metrics_ledger.csv`.
- **Why this choice (trade-off):**
  - Verifying ground truth via real execution first prevented weak test inputs (e.g., an input that accidentally lets a buggy snippet pass) from corrupting downstream LLM metrics.
  - Saving `v1_1_exec_verification.json` avoids re-spending sandbox runs when tuning prompts later.
- **Concepts to revise:**
  - **Silent wrong answers (`exit=0` != correct):** All 10 buggy cases compiled and exited cleanly with `exit_code=0` while printing wrong outputs (`cpp_sort_cmp_04` printed `'2 1\n1 5'`, `cpp_map_trunc_03` printed `'1'`, `py_rstrip_trap_13` printed `'ha'`, `py_float_div_11` printed `'500000000000000000'`, `py_mut_iter_12` printed `'4 3'`), proving stdout comparison against expected output is essential.
  - **Bimodal LLM latency:** Small-token prompts still spiked to `4.4–10.4 s` (e.g., `py_mut_default_09`: `301` in / `52` out took `10.4 s`), likely reflecting free-tier queueing rather than prompt length.
  - **Benchmark saturation:** `v1.1` still hit `16/16` (`1.0000` catch / `0.0000` false_rej) because its 5-line snippets are classic textbook traps likely memorized in pretraining; the next real test is generating failing `stdin` inputs and running them blindly (Phase `1.2`).
- **Exact execution stats (Cell 5 — OnlineCompiler.io, `n=16`):**
  - Label vs Execution mismatches: **`0`** (`[]`) — 10 buggy, 6 correct all confirmed.
  - Every buggy case exited `exit=0` with wrong stdout (no crashes or timeouts).
  - C++ wall-clock span gaps (8 cases): **`~1.7–3.6 s`** each (mostly `~1.7–2.1 s`; slowest `cpp_sort_cmp_04` at `~3.6 s`, reflecting compile + run overhead).
  - Python wall-clock span gaps (first 7 of 8 cases): **`~1.0–1.2 s`** each (exception: `py_rstrip_trap_13` at `~2.2 s`).
- **Exact LLM eval stats (Cell 6 — `phase1_1_v1_1_fallback_chain`, `n=16`):**
  - Accuracy: `bug_catch_rate=1.0000` (10/10), `false_rejection_rate=0.0000` (0/6), `exec_agree=1.0000`, `task_failures=0`, `missed=[]`.
  - Models used: `{'gemini-3.5-flash-lite': 16}` (0 fallbacks to Groq this run).
  - Total wall-clock duration: **`~64.5 s`** (`22:58:16.943` → `22:59:21.445`, averaging ~15 calls/min).
  - Per-case latency: **`p50=2913.4 ms`** (~2.7× slower than Phase `0.4` direct Gemini median of `1063.3 ms`), **`p95=9033.5 ms`**, **`avg=4.0 s`**, range **`868.2 ms`** (`py_correct_grid_15`) to **`10438.5 ms`** (`py_mut_default_09`).
  - Latency clusters (16 cases): **7 fast** (`868.2–1346.3 ms`), **2 mid** (`2741.8–3085.1 ms`), **7 slow** (`4439.8–10438.5 ms`).
  - Averages per case: `requests=1.06`, `input_tokens=346.8`, `output_tokens=72.9`, `text_prompt_tokens=316.7`, `reasoning_tokens=221.0` (across reasoning runs), est. `cost=0.000246` (from `genai-prices`; ₹0 on free tier).
- **Notable observations / gotchas:**
  - `cpp_correct_acc_08` logged **2 requests** (`1,349` in / `333` out, `reasoning_tokens=221`) yet finished in **`2.7 s`** (`2741.8 ms`) after a `model request attempt` span—likely a fast same-model retry or schema retry before escalating to `ModelFallback`.
  - `cpp_map_trunc_03` returned the right verdict (`buggy`) and flagged `int` keys, but inaccurately added *"potential type mismatch and compilation/overflow issues"* even though Cell 5 compiled cleanly (`exit=0`, `out='1'`).
- **Interview soundbite:** Verified all 16 mixed C++ and Python benchmark cases directly inside a sandbox (`0` label mismatches, all 10 bugs failing silently with `exit=0`), then logged bimodal free-tier latency (`p50=2.9 s`, `p95=9.0 s`, `avg=4.0 s`) and caught sloppy LLM diagnostic reasoning (`cpp_map_trunc_03` claiming possible compile error on cleanly compiling code) even at `16/16` verdict accuracy.


## Phase 1.2 — Blind Counterexample Generator & Manual Audit (`v1.1`)
- **Date:** 2026-12-23 | **Status:** Done
- **What we built / changed:**
  - Added **Cell 7** (`phase1_2_counterexample_v1_1`) to `notebooks/01_phase1_sandbox_evals.ipynb`: created `test_gen_agent` (`TestPlan` → 1–3 `CounterexampleTest(stdin, expected_output, target_bug)`) using the 7-model interleaved fallback chain.
  - Kept prompts blind (no `label`, `bug_type`, `stdin`, `expected`, or `failing_input`), ran candidate inputs through OnlineCompiler.io (`run_code_with_retry`, stopping on first failure to conserve quota), graded with `BugReproducedOrClean`, and saved full logs to `experiments/v1_2_counterexample_results.json`.
  - Manually audited every `exp` vs `act` pair instead of trusting automated pass/fail scores.
- **Why this choice (trade-off):**
  - Moving from `"buggy"`/`"correct"` classification to concrete counterexample generation exposed the real failure modes that `v1.0`/`v1.1` classification masked (`100%` classification vs `50%` false-alarm rate when generating tests and mental-math expectations).
  - Running without a separate reference solver first deliberately revealed how often LLMs hallucinate `expected_output` or emit invalid `stdin`.
- **Concepts to revise:**
  - **Self-computed expected-output failure:** LLMs are unreliable as mental execution engines (arithmetic errors, phantom lines, sign/comparison slips, string edge-case mistakes, invalid truncated stdin).
  - **Automated metric vs audited reality:** Automated `buggy_repro=1.0000` hid 2 completely bogus triggers and 3 wrong `expected_output` values, showing why human/oracle auditing of "PASS" rows is mandatory before claiming gains.
  - **JSON newline escaping bug:** `py_float_div_11` emitted literal `\\n` characters inside `stdin`, crashing Python's `int()` with `exit=1` and masquerading as a caught bug.
  - **Multi-hop fallback resilience:** `cpp_sort_cmp_04` survived 3 consecutive provider failures (`gemini-3.5-flash-lite` → `openai/gpt-oss-20b` → `gemini-3.6-flash` → `qwen/qwen3.8-27b`) with 0 task failures.
- **Exact automated stats (`phase1_2_counterexample_v1_1`, `n=16`):**
  - Automated scores: `buggy_repro=10/10 (1.0000)`, `false_alarms=3/6 (0.5000)`, `sandbox_runs=26`, `task_failures=0`.
  - Total wall-clock duration: **`~152.6 s`** (`23:08:02.636` → `23:10:35.263`, ~2.5 min).
  - Latency: **`llm_p50=5111.5 ms`** (range `1049.5–13561.0 ms`), **`sb_p50=1934.9 ms`** (range `992.9–11799.3 ms`), **`total_p50=9633.5 ms`**, **`total_p95=15993.0 ms`**.
  - Models used: `{'gemini-3.5-flash-lite': 13, 'openai/gpt-oss-20b': 2, 'qwen/qwen3.8-27b': 1}`.
  - Live failovers observed:
    - `cpp_sort_cmp_04`: 3-hop failover (`gemini-3.5-flash-lite` → `gpt-oss-20b` → `gemini-3.6-flash` → **`qwen/qwen3.8-27b`**, `llm=13561.0 ms`).
    - `py_shallow_grid_10`: failed over to **`openai/gpt-oss-20b`** (`llm=3100.5 ms`).
    - `py_mut_iter_12`: failed over to **`openai/gpt-oss-20b`** (`llm=2568.2 ms`).
    - `cpp_correct_acc_08`: 2 chat spans on `gemini-3.5-flash-lite` (same-model retry).
- **Exact manual audit breakdown (`n=16`):**
  - **Buggy (`10`):**
    - Clean exact reproductions (**`5/10`**, `0.5000`): `cpp_mod_neg_01`, `cpp_shift_ub_02`, `py_shallow_grid_10`, `py_mut_iter_12`, `py_rstrip_trap_13`.
    - Real bug caught, wrong `expected_output` (**`3/10`**): `cpp_sort_cmp_04` (phantom `'5 4'` line for `n=3`), `cpp_acc_int_05` (`exp=5e12` vs `5e9`), `py_mut_default_09` (`exp='1\n1'` vs `'3\n1'`).
    - Bogus triggers, real bug NOT hit (**`2/10`**): `cpp_map_trunc_03` (`[0, 0, 0]` has `6` subarrays, not `2`), `py_float_div_11` (literal `\\n` crashed `int()`, and `10^18 / 2` is exact in IEEE 754 float64 since `5^18 < 2^42 < 2^53`).
    - True real-bug hit rate: **`8/10` (`0.8000`)**.
  - **Correct (`6`):** Clean passes **`3/6`**, false alarms **`3/6` (`0.5000`)** — `cpp_correct_lb_06` (misread `-10 < -5`), `cpp_correct_acc_08` (truncated stdin: `n=100000` with only 10 lines + `exp=10^15` instead of `10^14`), `py_correct_suffix_14` (claimed `'.py'.removesuffix('.py') == '.py'`).
  - **Overall defect rate on triggered outputs:** **8 of 13** triggered rows had hallucinated `expected_output` or invalid `stdin`.
- **Next step (Phase 1.3):** Replace LLM mental-math `expected_output` with **differential testing** (LLM writes a minimal brute-force Python oracle + `stdin` validator, both execute on OnlineCompiler.io on identical validated `stdin`), and inspect the 3 failover exceptions in Logfire if needed.
- **Interview soundbite:** Proved empirically why LLMs cannot be trusted as expected-output oracles: even though automated blind counterexample testing hit `10/10` headline recall, manual auditing exposed 2 bogus triggers, 3 hallucinated expectations on real bugs, and a `50%` false-alarm rate (`3/6`) on correct code—while our 7-model fallback chain survived a live 3-hop outage failover onto `qwen/qwen3.8-27b` with zero task failures.

## Phase 1.3 — Differential Testing (Blind Python Oracle + Validator)
- **Date:** 2026-12-23 | **Status:** Done
- **What we built / changed:**
  - Added **Cell 8** (`phase1_3_diff_testing_v1_1`) to `notebooks/01_phase1_sandbox_evals.ipynb`: split Phase `1.2`'s single mental-math generator into two focused agents using the 7-model interleaved fallback chain:
    - **`oracle_agent` (`OracleModule`):** Sees **only** `problem` and `statement` (never student code), writes Python 3 `validate(raw: str) -> bool` + `solve(raw: str) -> str`, cached by `(problem, statement)` (`12` unique oracles shared across `16` cases → `4` cache hits).
    - **`input_gen_agent` (`AdversarialPlan`):** Generates 1–3 adversarial `stdin` values + `target_bug` (no `expected_output`), rejecting literal escaped `\\n` / `\\t` before calling the sandbox.
  - Wrapped each oracle in `ORACLE_HARNESS`: invalid inputs exit `42` (`INVALID_STDIN` / `VALIDATOR_EXCEPTION`) and skip the student run; oracle bugs exit non-zero (`oracle_error`) instead of blaming student code; cases with `0` valid runs report `no_valid_tests`.
  - Saved all generated oracles and per-case logs to `experiments/v1_3_diff_testing_results.json`.
- **Why this choice (trade-off):**
  - Eliminated LLM mental arithmetic completely by computing `expected_output` via executed Python code instead of text generation, trading ~`2×` sandbox calls per valid test (`47` vs `26`) and higher tail latency (`total_p95 33.8 s` vs `16.0 s`) to drive false alarms down from `50%` to `0%`.
  - Caching oracles by `(problem, statement)` prevented redundant LLM calls across paired buggy/correct problems (`array_sum`, `mark_single_cell`, `strip_py_suffix`, `half_floor`).
- **Concepts to revise:**
  - **Differential testing & blind oracles:** Hiding student code from `oracle_agent` stops the reference solver from inheriting the student's bug.
  - **Input validation (`exit=42`):** Enforces problem constraints (`1 <= n <= 10^18`) before accusing a solution.
  - **`ToolRetriesExceeded` vs `ModelAPIError`:** Output-schema validation failures on `functions.final_result` bypass `ModelFallback` (which only catches provider/API, content-filter, and output-token-limit errors); `output_retries` defaults to `1` (2 attempts total).
  - **IEEE 754 `float64` round-to-even trap:** At $2^{53} = 9007199254740992$, ULP is `2`, so $2^{53} + 1$ rounds down to $2^{53}$ and `int(n / 2) == n // 2` (`4503599627370496`), hiding the bug; $2^{53} + 3 = 9007199254740995$ rounds up to $2^{53} + 4$, exposing the mismatch (`4503599627370498` vs `4503599627370497`).
- **Exact stats (`phase1_3_diff_testing_v1_1`, `v1.1`, `n=16`):**
  - Wall-clock duration: **`~256.9 s`** (`23:18:22.308` → `23:22:39.191`, ~4 min 17 s).
  - **Buggy repro:** **`8/9` completed (`0.8889`)** | **`8/10` overall (`0.8000`)** counting `cpp_acc_int_05` failure *(vs Phase 1.2 clean `5/10`, real hit `8/10`)*.
  - **Bogus triggers / wrong expectations:** **`0/8`** *(down from `5/10` in Phase 1.2: 2 bogus + 3 wrong `exp`)*.
  - **False alarms on correct code:** **`0/6` (`0.0000`)** *(down from `3/6` = `0.5000` in Phase 1.2; `cpp_correct_lb_06`, `cpp_correct_acc_08`, and `py_correct_suffix_14` all passed cleanly)*.
  - **Task failures:** **`1`** (`cpp_acc_int_05` — `ToolRetriesExceeded` on `functions.final_result`, max retries = `1`).
  - **Validator catches & empty runs:** `skipped_counts={'invalid_stdin': 1}` (`py_correct_div_16` attempt 2: `'1000000000000000001'` > `10**18`), `no_valid_tests=[]`.
  - **Oracles & sandbox usage:** `unique_oracles=12` (`4` cache hits → `25%` case hit rate), `sandbox_calls=47` (`16` passing buggy + `2` missed buggy + `6+6+4+6+4+3` across the 6 correct cases).
  - **Latencies:** `input_llm_p50=5486.2 ms`, `sb_p50=3697.0 ms`, `total_p50=12671.0 ms`, `total_p95=33829.3 ms` *(vs Phase 1.2: `llm_p50=5111.5 ms`, `sb_p50=1934.9 ms`, `total_p50=9633.5 ms`, `total_p95=15993.0 ms`)*.
  - **Models used:** `oracle_agent` = `{'gemini-3.5-flash-lite': 11, 'openai/gpt-oss-20b': 1}` (live failover on `py_mut_iter_12`); `input_gen_agent` = `{'gemini-3.5-flash-lite': 14, 'gemini-3.6-flash': 1}` (2-hop failover on `cpp_map_trunc_03`: `gemini-3.5-flash-lite` → `openai/gpt-oss-20b` → `gemini-3.6-flash`, `total=55216.7 ms`).
- **Root-cause audit of the 3 loose ends:**
  1. `cpp_acc_int_05`: `oracle_agent` succeeded and cached `array_sum` (later reused by `cpp_correct_acc_08`), then `input_gen_agent` raised `ToolRetriesExceeded` after 2 `gemini-3.5-flash-lite` calls (`23:19:59.714`, `23:20:02.799`). `py_shallow_grid_10` also needed 2 calls on `input_gen_agent` and succeeded on retry #1.
  2. `py_float_div_11`: Generated only 1 candidate (`'9007199254740993'` = $2^{53} + 1$), which ties-to-even rounded down in `float64` so `int(n / 2)` matched `n // 2` (`4503599627370496`). The `half_floor` oracle itself was exact (`str(n // 2)`).
  3. Short correct test sets: `cpp_correct_acc_08` (2 valid), `py_correct_grid_15` (2 valid), `py_correct_div_16` (1 valid + 1 caught `INVALID_STDIN` `'1000000000000000001'`).
- **Next step (Phase 1.3b):** Raise `output_retries` (and handle `ToolRetriesExceeded` cleanly without silent drops), require **3 distinct inputs** instead of `"1 to 3"`, and rerun `v1.1` before stepping up to non-textbook bugs in `v1.2`.
- **Interview soundbite:** Replacing LLM mental-math expectations with a blind Python oracle and `validate()` harness cut false alarms from `50%` (`3/6`) to `0%` (`0/6`) and bogus bug triggers from `5/10` to `0/8`, while catching an out-of-bounds test input live (`10^18 + 1` → `exit 42`), surviving a 2-hop provider failover, and pinpointing two subtle failure modes (`ToolRetriesExceeded` bypassing `ModelFallback`, and IEEE 754 ties-to-even hiding a division bug at $2^{53} + 1$).

## Phase 1.3b — 3-Input Tightening & `Agent.__init__` Retry Inspection
- **Date:** 2026-12-23 | **Status:** Done
- **What we built / changed:**
  - Added **Cell 9** (`phase1_3b_diff_testing_v1_1`) reusing the 12 cached Python oracles from `experiments/v1_3_diff_testing_results.json`.
  - Updated `AdversarialPlanV2` to require **`min_length=3, max_length=5`** distinct inputs (covering varied parities, sizes, and boundaries without hardcoding single-case tricks like $2^{53}+3$).
  - Wrapped `input_gen_primary_v2` with a `ToolRetriesExceeded` backup fallback (`input_gen_backup_v2`: `groq:openai/gpt-oss-20b` → `gemini-3.6-flash` → `qwen/qwen3.8-27b`).
  - Checked `Agent.__init__` signature in `pydantic-ai-slim 2.84.0`: `output_retries` was removed (raised `TypeError`). Actual params: `output_type` (`default=<class 'str'>`) and `retries` (`default=None`, annotation `int | AgentRetries | None`). Because our guard checked `type(p.default) is int`, this run used `retry_kwargs={}` (default retries + backup guard).
  - Saved per-case logs to `experiments/v1_3b_diff_testing_results.json`.
- **Exact stats (`phase1_3b_diff_testing_v1_1`, `v1.1`, `n=16`):**
  - Wall-clock duration: **`~180.5 s`** (`23:33:17.939` → `23:36:18.456`, ~3 min 0.5 s vs `~256.9 s` in Phase 1.3).
  - **Buggy repro:** **`8/10` (`0.8000`)** — 8/8 triggered cases verified exact manually (`0` bogus triggers, `0` hallucinated `expected`). Missed: `cpp_map_trunc_03` (hit in 1.3, missed in 1.3b) and `py_float_div_11` (missed in both).
  - **False alarms:** **`0/6` (`0.0000`)** *(consistent with Phase 1.3; down from `3/6` = `0.5000` in Phase 1.2)*.
  - **Task failures:** **`0`** | `schema_fallbacks=[]` | `no_valid_tests=[]` | `skipped={'invalid_stdin': 3}` (1 each on `cpp_map_trunc_03`, `py_float_div_11`, `cpp_correct_lb_06`).
  - **Sandbox calls:** **`63`** (up from `47` in Phase 1.3 due to `gen=3` per case).
  - **Latencies:** `input_llm_p50=3309.8 ms`, `sb_p50=6364.0 ms`, `total_p50=10145.4 ms`, `total_p95=23231.0 ms`.
  - **Models used:** `{'gemini-3.5-flash-lite': 14, 'gemini-3.6-flash': 1, 'openai/gpt-oss-20b': 1}`.
  - **Live failovers:** `cpp_correct_mod_07` (2-hop: `gemini-3.5-flash-lite` → `openai/gpt-oss-20b` → `gemini-3.6-flash`, `~30.7 s` pause, `total=42764.2 ms`); `py_shallow_grid_10` (`gemini-3.5-flash-lite` → `openai/gpt-oss-20b`, `total=4675.4 ms`).
- **Key takeaway (motivates next step):**
  - Across `1.3` + `1.3b`, differential testing achieved `0/6` false alarms and `0` bogus triggers across every completed run, and hit `9/10` buggy cases combined—showing that **3 static LLM guesses still suffer variance** (`cpp_map_trunc_03` flipping hit → miss; `py_float_div_11` missing twice).
  - Pass `retries=3` explicitly in the next agent definition now that we verified the `2.84.0` parameter name.
- **Interview soundbite:** Eliminated task failures and held false alarms at `0/6` with `0` bogus triggers across `63` sandboxed executions (~`3 min`), while exposing run-to-run variance in 3-input LLM guessing (`cpp_map_trunc_03` caught in 1.3, missed in 1.3b)—setting up the move from static guesses to randomized/batched fuzzing against the cached Python oracle.

## Phase 1.4 — Batched Python Stress-Test Fuzzer (`v1.1`)
- **Date:** 2026-12-23 | **Status:** Done
- **What we built / changed:**
  - Added **Cell 10** (`phase1_4_batched_fuzzer_v1_1`) to `notebooks/01_phase1_sandbox_evals.ipynb`, replacing static 3-input guessing with a grey-box `fuzzer_primary` agent (`FuzzerModule` → `generate_tests(seed=42) -> list[str]` producing `25–30` deterministic inputs).
  - Passed **`retries=3`** explicitly (verified against `pydantic-ai-slim 2.84.0`) plus kept the `ToolRetriesExceeded` backup fallback (`fuzzer_backup`).
  - Reused the `12` cached Python oracles from Phase `1.3` and ran `FUZZER_HARNESS` in **1 batched sandbox call per case**: isolated `exec()` namespaces, silenced stray `print()`, filtered format/duplicates/`\\n` and `validate(raw)`, selected up to `MAX_FUZZ_TESTS=8` diverse inputs (`2` leading edge cases + `2` largest `max_abs_int` magnitude + `4` evenly spaced), and precomputed `expected` outputs via `solve(raw)`.
  - Executed student code in a fresh sandbox call per test (stopping on first failure) so stateful bugs could not leak across tests. Saved outputs to `experiments/v1_4_batched_fuzzer_results.json`.
- **Why this choice (trade-off):**
  - Filtering invalid candidates inside one batched Python run eliminated wasted sandbox calls on malformed inputs (`438` of `458` kept at zero extra student-run cost) and fixed the `py_float_div_11` boundary blind spot.
  - Trade-off: `sandbox_calls` grew from `63` → `105` (`~5 min 21 s` wall-clock) because each student test triggered a fresh compile/run call, and `max_abs_int` sampling produced oversized winning counterexamples.
- **Concepts to revise:**
  - **Batching oracle + validator vs isolating student runs:** Safe to batch pure `validate()` + `solve()` in one call; run student code isolated per test so globals/mutable defaults do not cross-contaminate.
  - **Counterexample shrinking (delta debugging):** Finding a valid failing input is step 1; minimizing its size/digits before displaying it to a student makes feedback readable (`py_mut_default_09` returned 11 lines of 18-digit ints).
  - **Prefix-sum collision rarity:** For `cpp_map_trunc_03`, random `[-10^9, 10^9]` arrays of length `<= 20` rarely collide mod $2^{32}$ by luck—requiring either a targeted construction or testing more candidates.
- **Exact stats (`phase1_4_batched_fuzzer_v1_1`, `v1.1`, `n=16`):**
  - Wall-clock duration: **`~321.2 s`** (`23:39:54.526` → `23:45:15.765`, ~5 min 21 s).
  - **Buggy repro:** **`9/10` (`0.9000`)** — all `9/9` triggered cases manually verified exact (`0` bogus triggers, `0` hallucinated `expected`). Caught `py_float_div_11` (`'999999999999999999'`); sole miss: `cpp_map_trunc_03` (`gen=27`, `val=23`, `run=8`).
  - **False alarms:** **`0/6` (`0.0000`)**.
  - **Task / batch reliability:** `task_failures=0`, `batch_errors=[]`, `schema_fallbacks=[]`.
  - **Fuzzer yield:** `fuzzer_generated=458`, `valid=438` (`95.6%`), `filtered_invalid=11` (rejected by `validate()`), plus `9` dropped by `invalid_format` / deduplication (`458 - 438 - 11 = 9`).
  - **Sandbox & latency:** `sandbox_calls=105`, `llm_p50=6556.0 ms`, `sb_p50=13218.2 ms`, `total_p50=20395.5 ms`, `total_p95=32127.9 ms`.
  - **Models used:** `{'gemini-3.5-flash-lite': 15, 'gemini-3.6-flash': 1}` (2-hop live failover on `py_mut_default_09`: `gemini-3.5-flash-lite` → `openai/gpt-oss-20b` → `gemini-3.6-flash`, ~`29.2 s` pause, `total=37287.8 ms`).
- **Open observations for next phase:**
  - `cpp_map_trunc_03` missed because `max_abs_int` checks element size rather than cumulative sum and only `8/23` valid tests were executed.
  - `py_mut_default_09` (11 lines, 18-digit ints) and `py_mut_iter_12` (`1987290014340194969`) show why minimal-test sorting or shrinking is needed before showing failing inputs to students.
  - `sb_p50` (`13.2 s`) reflects recompiling C++ per test across `8` sequential calls; batching student tests (e.g., `/api/run-tests`) is a future speed optimization.
  - `v1.1` is now effectively saturated (`9/10` repro, `0/6` false alarms) on textbook traps—next real test is harder non-textbook bugs (`benchmarks/v1.2`).
- **Interview soundbite:** Replaced static 3-input LLM guessing with a batched Python stress-test fuzzer filtered by cached blind oracles (`438/458` valid inputs in one sandbox call per case), lifting exact bug reproduction to `9/10` (`0` bogus triggers, `0/6` false alarms, `0` task failures) while surfacing two real next-stage engineering problems: counterexample shrinking for student readability and targeted fuzzing for rare mod-$2^{32}$ hash collisions.

## Phase 1.5 — Non-Textbook `v1.2` Benchmark & Batched Differential Fuzzer
- **Date:** 2026-12-23 | **Status:** Done
- **What we built / changed:**
  - **Cell 11 (`phase1_5_v1_2_exec_verification`):** Created `benchmarks/v1.2/cases.jsonl` (`12` non-textbook competitive-programming cases: `6` C++ + `6` Python; `8` buggy, `4` correct across `9` unique problems) and verified all `12` directly in OnlineCompiler.io (`0` label/execution mismatches; all `8` buggy cases exited `0` with silent wrong answers).
  - **Cell 12 (`phase1_5_v1_2_oracle_gen` + `phase1_5_batched_fuzzer_v1_2`):** Generated `9` blind Python oracles (`retries=3` + `ToolRetriesExceeded` backup, saved to `experiments/v1_2_oracles.json`), ran a 1-call post-hoc sanity probe against known `(stdin, expected)` pairs (`9/9` OK), and executed the Phase `1.4` batched fuzzer (`MAX_FUZZ_TESTS=8`, `FUZZ_SEED=42`) across all `12` cases. Saved outputs to `experiments/v1_5_v1_2_diff_fuzzer_results.json`.
- **Why this choice (trade-off):**
  - `v1.1` textbook traps saturated at `9/10`; `v1.2` tests real algorithmic bugs (greedy counterexamples, wrong sort key, rotated binary search with duplicates, negative sliding window, forward 0/1 knapsack reuse, Dijkstra visited-on-push, ASCII-sum anagram collision, counter-only bracket check).
  - Adding a post-hoc probe (`ORACLE_PROBE_HARNESS`) separated oracle bugs from fuzzer/code misses without leaking ground truth to either agent. (Caveat: 1 sample probe confirms basic behavior, not full edge-case correctness across all inputs.)
- **Concepts to revise:**
  - **Schema validity != code validity:** Pydantic AI validates that `FuzzerModule.python_code` is a `str`, not that it parses as Python; both batch errors came from fallback models returning unterminated/truncated string literals inside `python_code`. Fix: local `ast.parse()` + retry/fallback.
  - **Targeted small structures vs `max_abs_int` ranking:** Picking large numeric/array inputs helped `v1.1` overflow traps (`py_float_div_11`), but hurt `v1.2` readability (`93` intervals, `82`-element array) and likely pushed aside compact killer cases like `"([)]"` or `[1,0,1,1,1]`.
  - **Fallback tail latency:** Multi-hop failovers preserve `0` task failures but can stall `p95` (`cpp_correct_bsearch_rotated_06` took `~140.9 s` total).
- **Exact stats:**
  - `v1.2` ground-truth exec check (Cell 11): **`12/12` matched (`0` mismatches)** in **`~20 s`** (`23:52:03.410` → `23:52:23.069`).
  - Oracle generation (Cell 12 Step A): **`9` unique oracles** in **`46479.9 ms` (`~46.5 s`)**; `sfb=0`; models `{'gemini-3.5-flash-lite': 8, 'openai/gpt-oss-20b': 1}` (live failover on `min_coins`); `2` chat calls on `merge_intervals_count` and `shortest_path`. Post-hoc probe: **`9/9` OK**.
  - Batched fuzzer eval (`phase1_5_batched_fuzzer_v1_2`, `n=12`):
    - Wall-clock: **`~371.5 s`** (`23:55:25.342` → `00:01:36.803`, ~6 min 11.5 s; **`~420.3 s`** total incl. oracle gen + probe).
    - **Buggy repro:** **`3/8` (`0.3750`)** *(down from `9/10` on `v1.1`)* — all `3/3` triggered cases manually verified exact (`0` bogus triggers): `cpp_greedy_coins_01` (`oracle='8'`, `act='-1'`), `cpp_intervals_sort_end_02` (`n=93`, `oracle='1'`, `act='3'`), `cpp_sliding_window_neg_04` (`n=82`, `oracle='82'`, `act='0'`).
    - **False alarms:** **`0/4` (`0.0000`)**.
    - **Fuzzer yield:** `fuzzer_generated=298`, `valid=295` (`99.0%` across `10` runnable fuzzers), `invalid_stdin=1`, `format_or_dup=2`.
    - **Errors & calls:** `batch_errors=2` (`py_knapsack_reuse_07` on `qwen/qwen3.8-27b`: `SyntaxError: unterminated string literal`; `py_anagram_sum_09` on `openai/gpt-oss-20b`: truncated/unterminated line 53 `strategy = ...`, traceback clipped at `[:300]`), `schema_fallbacks=[]`, `task_failures=0`, `sandbox_calls=87` (incl. `1` probe).
    - **Latencies:** `fuzzer_llm_p50=8158.4 ms`, `sb_p50=16586.5 ms`, `total_p50=23700.0 ms`, `total_p95=78741.9 ms` (`cpp_correct_bsearch_rotated_06`: `140946.8 ms` after 2-hop failover).
    - **Models used (fuzzer):** `{'gemini-3.5-flash-lite': 9, 'gemini-3.6-flash': 1, 'qwen/qwen3.8-27b': 1, 'openai/gpt-oss-20b': 1}`.
- **Root-cause breakdown of the 5 misses:**
  1. **Syntax/truncation crashes on fallback models (`2/5`):** `py_knapsack_reuse_07` (`qwen/qwen3.8-27b`), `py_anagram_sum_09` (`openai/gpt-oss-20b`).
  2. **Coverage misses across `8` sampled tests (`3/5`):** `cpp_bsearch_rotated_dups_03`, `py_dijkstra_stale_relax_08`, `py_paren_balance_10`.
- **Next step (Phase 1.6):** Add free local `ast.parse()` + function check (`generate_tests` exists) with retry/fallback before calling the sandbox, and shift selection from `max_abs_int`-heavy sampling to **smallest-first / diverse structural sampling** (or run more cheap tests) — keeping the `9` saved `v1.2` oracles cached.
- **Interview soundbite:** Moved off saturated textbook traps onto 12 algorithmic bugs (`v1.2`) and pushed clean bug reproduction down from `90%` to `37.5%` (`3/8`) while holding false alarms at `0/4` and oracle probes at `9/9`—isolating two concrete production fixes: local AST syntax validation on fallback LLM code (eliminating `2/5` misses caused by broken string literals) and structural test selection over numeric-magnitude sampling (`3/5` coverage misses).

## Phase 1.6 — AST Syntax Guard & Targeted-First Sampling (`v1.2`)
- **Date:** 2026-12-24 | **Status:** Done
- **What we built / changed:**
  - Added **Cell 13** (`phase1_6_ast_targeted_v1_2`) to `notebooks/01_phase1_sandbox_evals.ipynb`, reusing the `9` cached blind oracles from `experiments/v1_2_oracles.json` (`0` oracle LLM calls).
  - Added free local `check_fuzzer_ast()` (`strip_md_fences()` + `ast.parse()` + top-level `def generate_tests(...)` check) across a 3-attempt `fuzzer_chain_v3`, passing any `SyntaxError` or `ToolRetriesExceeded` message into the next fallback attempt.
  - Reordered `FUZZER_INSTRUCTIONS_V3` to place **6 small, non-trivial targeted killer cases first** (pushing `n=1`/`m=0` after them), raised `MAX_FUZZ_TESTS_V3` from `8` → `10` (`6` targeted + `2` largest `max_abs_int` + `2` evenly spaced), wrapped `generate_tests(seed)` in `try/except` inside `FUZZER_HARNESS_V3`, and recorded `picked_preview`. Saved results to `experiments/v1_6_ast_targeted_v1_2_results.json`.
- **Why this choice (trade-off):**
  - Moving targeted traps ahead of trivial `n=1`/`m=0` checks and `max_abs_int` sorting gave both higher coverage *and* compact student-readable counterexamples (`1–5` lines) without a separate shrinker on `v1.2`.
  - Validating Python syntax locally before sandbox execution avoided wasted calls and recovered from fallback-model string truncation automatically.
- **Exact stats (`phase1_6_ast_targeted_v1_2`, `v1.2`, `n=12`):**
  - Wall-clock duration: **`~704.3 s`** (`00:09:24.860` → `00:21:09.157`, ~11 min 44.3 s).
  - **Buggy repro:** **`8/8` (`1.0000`)** *(up from `3/8` = `0.3750` in Phase 1.5)* — all `8/8` verified exact manually (`0` bogus triggers); `6` hit at **`test#1`**, `2` hit at **`test#2`** (`cpp_bsearch_rotated_dups_03`, `py_dijkstra_stale_relax_08`).
  - **False alarms:** **`0/4` (`0.0000`)** across `10` executed tests per correct solution.
  - **AST guard & errors:** `batch_errors=[]`, `task_failures=0`, `ast_retries_triggered=1` (`py_correct_subarray_neg_11`: `qwen/qwen3.8-27b` emitted `SyntaxError line 20: unterminated string literal` → caught locally → recovered on attempt 2 via `gemini-3.6-flash`).
  - **Fuzzer yield:** `fuzzer_generated=330`, `valid=329` (`99.7%`), `invalid_stdin=1` (`py_correct_dijkstra_12`), `format_or_dup=0`.
  - **Sandbox & latency:** `sandbox_calls=62` *(down from `87` in Phase 1.5 despite `max=10`)*, `fuzzer_llm_p50=9337.4 ms`, **`sb_p50=4165.0 ms`** *(~4.0× faster than `16586.5 ms` in Phase 1.5)*, `total_p50=26137.3 ms`, **`total_p95=206116.3 ms`**.
  - **Models used (final winner):** `{'gemini-3.5-flash-lite': 8, 'gemini-3.6-flash': 4}`.
- **Key bottleneck discovered (`openai/gpt-oss-20b` failover stalls):**
  - Four cases waited right after `model request attempt openai/gpt-oss-20b` before failing over to `gemini-3.6-flash`, totaling **`~519.5 s` (`73.8%`)** of the run's wall-clock time (`~560.6 s` / `79.6%` of total case time):
    - `py_knapsack_reuse_07`: `~338.4 s` stall (`total=342780.6 ms`)
    - `cpp_intervals_sort_end_02`: `~85.8 s` stall (`total=94300.0 ms`)
    - `py_correct_subarray_neg_11` (attempt 2): `~65.4 s` stall (`total=89122.8 ms`)
    - `py_paren_balance_10`: `~29.9 s` stall (`total=34412.3 ms`)
  - The other `8` cases totaled just **`~143.6 s`** (`~18.0 s` average). Likely cause: Groq SDK default retry/backoff on rate-limit (`429`) or transient delays before bubbling `ModelAPIError` to `ModelFallback`.
  - `qwen/qwen3.8-27b` broke Python string-literal syntax in **both** Phase `1.5` and Phase `1.6` — keep it lower in the fallback chain behind `ast.parse()`.
- **Next step (Phase 1.7):** Put `google:gemini-3.6-flash` ahead of Groq in the fallback chain (and bound Groq client retries/timeout if needed), run a quick `v1.1` regression check with `ast.parse()` + targeted-first (seeing if `cpp_map_trunc_03` hits `10/10` and `py_mut_default_09` shrinks), and add a compact shrinker only where winning inputs exceed a readability threshold.
- **Interview soundbite:** Adding local `ast.parse()` validation and targeted-first test ordering lifted algorithmic bug reproduction on `v1.2` from `37.5%` (`3/8`) to `100%` (`8/8`) with `0/4` false alarms, cut median sandbox time ~4× (`16.6 s` → `4.2 s`) as every bug failed on test `#1` or `#2`, caught a repeat `qwen/qwen3.8-27b` syntax error live before execution, and isolated `openai/gpt-oss-20b` failover stalls as `~74%` of tail wall-clock time.

## Phase 1.7 — Google-First Failover, Conditional Shrinker & `v1.1` Regression
- **Date:** 2026-12-24 | **Status:** Done
- **What we built / changed:**
  - Added **Cell 14** (`phase1_7_fast_failover_shrink_v1_1`) reusing `FUZZER_INSTRUCTIONS_V3`, `FUZZER_HARNESS_V3`, and all `12` cached Phase `1.3` oracles from `experiments/v1_3_diff_testing_results.json`.
  - **Reordered fallback chain (Google-first):** `gemini-3.5-flash-lite` → `gemini-3.6-flash` → `gemini-3.8-flash` → `groq:openai/gpt-oss-120b` → `groq:openai/gpt-oss-20b` → `google:gemini-4-hydrogen` → `groq:qwen/qwen3.8-27b` (demoting `gpt-oss-20b` backoff stalls and `qwen3.8-27b` string-literal syntax errors).
  - **Added conditional counterexample shrinker (`maybe_shrink_winner` + `SHRINK_PREP_HARNESS`):** Fires only when a proven failing `stdin` exceeds `80` chars or `5` lines; builds header-aware sliced/clamped candidates, validates + computes oracle outputs in 1 batched call, and probes up to `5` smallest variants against student code.
  - Saved per-case logs to `experiments/v1_7_fast_failover_shrink_v1_1_results.json`.
- **Exact stats (`phase1_7_fast_failover_shrink_v1_1`, `v1.1`, `n=16`):**
  - Wall-clock duration: **`340.0 s`** (`00:27:46.795` → `00:33:26.791`, ~5 min 40 s).
  - **Buggy repro:** **`8/8` completed (`1.0000`)** | **`8/10` overall (`0.8000`)** counting 2 task failures (`cpp_map_trunc_03`, `cpp_acc_int_05`). All `8/8` exact and already compact (`py_float_div_11` hit at `test#1`; `py_mut_default_09` shrank naturally to `'2\n1 2 -1\n2 3'`; `py_mut_iter_12` to `'2 4 3'`).
  - **False alarms:** **`1/5` completed raw (`0.2000`)** — caused by a hidden oracle whitespace bug in `strip_py_suffix` on `py_correct_suffix_14`, **not** student code (`0/5` real student false alarms; `cpp_correct_acc_08` was the 3rd task failure).
  - **Shrinker & AST guard:** `shrunk_cases=[]`, `shrink_calls=0` (0 winners crossed threshold), `ast_retries_triggered=[]`.
  - **Errors:** `task_failures=3` (all `JSONDecodeError: Unterminated string`), `batch_errors=1` (`cpp_correct_lb_06`: `fuzzer_runtime_error`).
  - **Fuzzer yield (13 completed):** `fuzzer_generated=320`, `valid=303` (`94.7%`), `invalid_stdin=6`, `format_or_dup=11`.
  - **Sandbox & latency:** `sandbox_calls=60` across completed cases (`63` total incl. 1 per failed task), `fuzzer_llm_p50=4809.1 ms`, `sb_p50=4578.1 ms`, `total_p50=20982.2 ms`, **`total_p95=40796.4 ms`** *(~5.1× lower than Phase 1.6's `206116.3 ms`)*.
  - **Models used (completed):** `{'gemini-3.5-flash-lite': 7, 'gemini-3.6-flash': 5, 'openai/gpt-oss-120b': 1}` | `failed hops`: `{'gemini-3.5-flash-lite': 6, 'gemini-3.6-flash': 1, 'gemini-3.8-flash': 1}`. `py_mut_default_09` survived a 3-hop failover onto `openai/gpt-oss-120b` in `20982.2 ms` total.
- **Root-cause audit of all 3 issues (fixes queued for Phase 1.8):**
  1. **3 `JSONDecodeError` task failures (`cpp_map_trunc_03` col 936, `cpp_acc_int_05` col 617, `cpp_correct_acc_08` col 383):** All three are `n <= 10^5` array problems; relaxing `n <= 20` likely produced large arrays that pushed serialized JSON (duplicated in `picked_preview`) past the sandbox stdout cap, hitting unguarded `json.loads()`. Fix: restore `n <= 20` guidance, cap `len(raw)`, drop redundant `picked_preview`, compact JSON, and guard `JSONDecodeError`.
  2. **Hidden `strip_py_suffix` oracle bug (`py_correct_suffix_14`, `'main.py '`):** Student strips via `input().strip()` (`'main'`), while the cached oracle used `raw.splitlines()[0]` without `.strip()` (`'main.py '`, trimmed to `'main.py'` by `norm_out()`). Fix: normalize single-token parsing with `.strip()` in `ORACLE_INSTRUCTIONS` unless whitespace is significant.
  3. **Runtime error inside `generate_tests()` (`cpp_correct_lb_06`):** `gemini-3.6-flash` passed `ast.parse()` then raised `TypeError: make_test() missing 1 required positional argument: 'a'`. Fix: feed `fuzzer_runtime_error` and truncated-JSON errors back into the same retry/fallback loop as `SyntaxError`.
- **Interview soundbite:** Reordering fallback Google-first cut `p95` tail latency ~5.1× (`206.1 s` → `40.8 s`) while surviving a 3-hop failover onto `openai/gpt-oss-120b` in `21 s`; simultaneously, fuzzing caught a subtle trailing-whitespace bug in a blind Python oracle that had slipped through three prior eval phases, plus stdout-truncation and post-AST runtime failure modes.

## Phase 1.8 — Module Extraction, Hardening Fixes & Offline `pytest` Suite
- **Date:** 2026-12-24 | **Status:** Done
- **What we built / changed:**
  - Extracted the proven Phase `1.0–1.7` notebook logic into three reusable modules under `services/` (keeping `services/safety/base.py` untouched) plus package markers (`services/__init__.py`, `services/sandbox/__init__.py`, `services/verification/__init__.py`):
    - **`services/sandbox/onlinecompiler.py`:** `COMPILERS` (`g++-15-cpp20`, `python-3.14`), `FREE_MAX_MEMORY_MB=512`, `norm_out()`, `classify_result()`, and `run_code_with_retry()` (HTTP `429` / `Retry-After` backoff + `logfire.span("sandbox.run_code")` + injectable `httpx.Client` / `sleep_fn` for offline testing).
    - **`services/verification/harnesses.py`:** Updated `ORACLE_INSTRUCTIONS` and `FUZZER_INSTRUCTIONS`, `FUZZER_HARNESS`, `SHRINK_PREP_HARNESS`, `strip_md_fences()`, `check_python_ast()` / `check_fuzzer_ast()` / `check_oracle_ast()`, and `safe_parse_json_line()`.
    - **`services/verification/pipeline.py`:** Google-first `FAST_PRIMARY_MODEL` / `FAST_FALLBACK_MODELS`, `OracleModule`, `FuzzerModule`, JSON-backed `OracleStore` (reads both `v1_2_oracles.json` lists and `v1_3` `{"oracles": [...]}` exports), `make_oracle_chain()`, `make_fuzzer_chain()`, `get_or_create_oracle()`, `maybe_shrink_winner()`, and `verify_submission()`.
  - Added **`tests/test_phase1_verification.py`** with 9 offline tests covering output classification, `429` backoff/caps, AST guards, JSON truncation handling, harness filtering/size caps, runtime error reporting, multiline shrinking, unified retry escalation, and `OracleStore` persistence.
- **Three Phase 1.7 fixes baked into `services/`:**
  1. **Truncated-JSON guard (`cpp_map_trunc_03`, `cpp_acc_int_05`, `cpp_correct_acc_08`):** Restored compact size rules (`n <= 20`, graphs `n <= 15, m <= 30`, strings `<= 40` chars), added `max_raw_chars=2000` caps inside `FUZZER_HARNESS`, removed redundant `picked_preview` from sandbox stdout, switched to compact JSON (`separators=(",", ":")`), and wrapped parsing in `safe_parse_json_line()`.
  2. **Whitespace-safe oracle prompt (`py_correct_suffix_14`):** Updated `ORACLE_INSTRUCTIONS` to reject stray leading/trailing whitespace on single-token lines in `validate()` and `.strip()` tokens in `solve()` unless whitespace is explicitly significant.
  3. **Unified retry loop (`cpp_correct_lb_06` + truncation):** `verify_submission()` now escalates `SyntaxError`, `ToolRetriesExceeded`, `fuzzer_runtime_error`, `fuzzer_json_error`, `fuzzer_sandbox_error`, and `no_valid_tests` through the same Google-first fallback loop while passing the previous error message into the next attempt.
- **Why this choice (trade-off):**
  - Moving out of notebooks into typed `services/` modules with injectable HTTP/runner dependencies lets every core guard be tested in ~`2.5 s` at ₹0 without burning LLM or sandbox quota.
  - Trade-off: offline tests verify harnesses, retries, and parsing logic, not live LLM behavior or OnlineCompiler.io stdout limits end-to-end (live smoke test optional before Phase 2).
- **Exact verification stats:**
  - Environment: `win32`, `Python 3.12.12`, `pytest-9.2.0`, `pluggy-1.7.0`, `anyio-4.16.0`, `logfire-sdk-6.3.0`, `platformdirs-4.16.0` (`configfile: pyproject.toml`).
  - Command: `.\.venv\Scripts\python.exe -m pytest -v`
  - Result: **`9 passed, 1 warning in 2.47s`** (`0` LLM calls, `0` OnlineCompiler.io calls).
  - Tests passing: `test_norm_out_and_classify_result`, `test_run_code_with_retry_handles_429_and_enforces_caps`, `test_strip_md_fences_and_ast_guards`, `test_safe_parse_json_line_handles_truncation`, `test_fuzzer_harness_caps_size_filters_whitespace_and_outputs_compact_json`, `test_fuzzer_harness_reports_runtime_error_cleanly`, `test_shrink_prep_harness_reduces_multiline_input`, `test_verify_submission_retries_syntax_runtime_and_truncation`, `test_oracle_store_loads_legacy_and_persists`.
  - Warning: benign `LogfireNotConfiguredWarning` at `services/sandbox/onlinecompiler.py:87` during offline tests (no `logfire.configure()` call).
- **CSV ledger note:** No new row appended to `experiments/metrics_ledger.csv` because Phase `1.8` is code extraction + offline unit testing rather than a new live benchmark run.
- **Interview soundbite:** Extracted the experimental notebook pipeline into modular, unit-tested Python services (`services/sandbox`, `services/verification`) incorporating three production-driven hardening fixes—compact capped JSON with truncation retries, whitespace-safe oracle normalization, and unified AST/runtime fallback—verified by `9` offline `pytest` tests in `2.47 s` with zero API cost.


## Phase 2.1 — Extracted `services/` Live Smoke & Frontier Model Probes
- **Date:** 2026-12-24 | **Status:** Done
- **What we built / changed:**
  - Created `notebooks/02_phase2_verification.ipynb` (**Cell 1**), probing `google:gemini-helium` and `google:gemma-4-31b-it` in `pydantic-ai-slim 2.84.0` and running extracted `services/verification/` live on the 5 cases that tripped in Phase `1.7`.
  - First run caught lowercase JS booleans (`true`/`false`) emitted by `gemini-3.5-flash-lite` inside the regenerated `strip_py_suffix` oracle—masked as `invalid_stdin` by `except Exception` in `FUZZER_HARNESS` (`retries=3`, `72.8 s`).
  - Hardened `services/verification/harnesses.py` (`_unbound_bad_literals()` in `check_python_ast()` + explicit `oracle_fatal_error` path in `FUZZER_HARNESS`), promoted **`google:gemini-helium`** to `ORACLE_PRIMARY_MODEL` and fuzzer retry slot 2 in `services/verification/pipeline.py`, and added 2 offline regression tests (`11/11` → `16/16` passing with Phase `2.2` mutator tests in `2.01 s`).
- **Exact rerun stats (`v2_1_services_smoke_results.json`, `n=5`):**
  - Model probes: `gemini-helium` **`OK`** (`4395.8 ms`, `in=41`, `out_tok=25`); `gemma-4-31b-it` **`OK`** (`102400.6 ms`, `in=8`, `out_tok=50` — earlier attempt `503` in `1315.5 ms`; too slow for hot path).
  - Cases: `4/5` passed — `cpp_acc_int_05` (`PASS`, `test#1`, `5197.4 ms`), `cpp_correct_acc_08` (`PASS`, `28/28`, `37106.3 ms`, `gemini-helium`), `py_correct_suffix_14` (`PASS`, fresh `gemini-helium` oracle, `25/28`, `15315.1 ms`), `cpp_correct_lb_06` (`PASS`, `28/28`, `38916.6 ms`, `gemini-helium`), `cpp_map_trunc_03` (`MISS`, `val=20/26`, `21717.6 ms`, `3.5-flash-lite`).
  - Totals: `0` retries, `0` task/JSON/oracle errors, `too_lg=0`, `gen=136`, `val=123` (`90.4%`), `sandbox_calls=46`, `wall~128.3 s`, `p50=21717.6 ms`, `p95=38554.5 ms`.
- **Minor oracle audit note:** Regenerated `strip_py_suffix` oracle properly uses `True`/`False` and rejects outer whitespace; omits explicit `len <= 1000` upper bound (bounded downstream by `max_raw_chars=2000`).


=== Step 1: Mutant Preview across 10 correct solutions ===
- cpp_correct_lb_06              (cpp   ) -> 3 mutants
    cpp_correct_lb_06__m1_ROR_lt_to_lte                    L8: '<' -> '<='
    cpp_correct_lb_06__m2_AOR_plus1_to_minus1              L10: '+ 1' -> '- 1'
    cpp_correct_lb_06__m3_ROR_lt_to_lte                    L10: '<' -> '<='
- cpp_correct_mod_07             (cpp   ) -> 0 mutants
- cpp_correct_acc_08             (cpp   ) -> 0 mutants
- py_correct_suffix_14           (python) -> 0 mutants
- py_correct_grid_15             (python) -> 1 mutants
    py_correct_grid_15__m1_VAL_1_to_0                      L3: '1' -> '0'
- py_correct_div_16              (python) -> 1 mutants
    py_correct_div_16__m1_AOR_floordiv_to_div              L2: 'FloorDiv' -> 'Div'
- cpp_correct_activity_05        (cpp   ) -> 3 mutants
    cpp_correct_activity_05__m1_ROR_lt_to_lte              L11: '<' -> '<='
    cpp_correct_activity_05__m2_ROR_lt_to_lte              L11: '<' -> '<='
    cpp_correct_activity_05__m3_ROR_neq_to_eq              L11: '!=' -> '=='
- cpp_correct_bsearch_rotated_06 (cpp   ) -> 3 mutants
    cpp_correct_bsearch_rotated_06__m1_ROR_lte_to_lt       L10: '<=' -> '<'
    cpp_correct_bsearch_rotated_06__m2_AOR_minus1_to_plus1 L8: '- 1' -> '+ 1'
    cpp_correct_bsearch_rotated_06__m3_ROR_eq_to_neq       L12: '==' -> '!='
- py_correct_subarray_neg_11     (python) -> 3 mutants
    py_correct_subarray_neg_11__m1_ROR_lt_to_lte           L12: 'Lt' -> 'LtE'
    py_correct_subarray_neg_11__m2_AOR_sub_to_add          L11: 'Sub' -> 'Add'
    py_correct_subarray_neg_11__m3_ROR_gt_to_gte           L14: 'Gt' -> 'GtE'
- py_correct_dijkstra_12         (python) -> 3 mutants
    py_correct_dijkstra_12__m1_STMT_continue_to_pass       L15: 'continue' -> 'pass'
    py_correct_dijkstra_12__m2_ROR_gt_to_gte               L14: 'Gt' -> 'GtE'
    py_correct_dijkstra_12__m3_AOR_add_to_sub              L4: 'Add' -> 'Sub'
Total mutants queued: 17 | by category: {'decision': 10, 'value': 6, 'statement': 1}

=== Step 2: Baseline Suite Generation & Self-Check Control ===
22:30:59.313 phase2_2_mutation_testing
22:30:59.317   agent run
22:30:59.319     chat gemini-3.5-flash-lite
Logfire project URL: https://logfire-us.pydantic.dev/ankitsharma1831ao/unstuck
22:31:04.602   sandbox.run_code
22:31:06.008   sandbox.run_code
22:31:08.556   sandbox.run_code
22:31:10.163   sandbox.run_code
22:31:11.780   sandbox.run_code
22:31:13.403   sandbox.run_code
22:31:15.016   sandbox.run_code
[GEN  ] cpp_correct_lb_06              model=gemini-3.5-flash-lite  verified=6/6
22:31:16.650   agent run
22:31:16.653     chat gemini-3.5-flash-lite
22:31:22.474   sandbox.run_code
22:31:23.465   sandbox.run_code
22:31:24.977   sandbox.run_code
22:31:26.488   sandbox.run_code
22:31:28.005   sandbox.run_code
22:31:30.040   sandbox.run_code
22:31:31.633   sandbox.run_code
[GEN  ] cpp_correct_mod_07             model=gemini-3.5-flash-lite  verified=6/6
22:31:33.905   agent run
22:31:33.906     chat gemini-3.5-flash-lite
22:31:39.319   sandbox.run_code
22:31:40.359   sandbox.run_code
22:31:42.033   sandbox.run_code
22:31:43.679   sandbox.run_code
22:31:45.204   sandbox.run_code
22:31:46.818   sandbox.run_code
22:31:49.054   sandbox.run_code
[GEN  ] cpp_correct_acc_08             model=gemini-3.5-flash-lite  verified=6/6
22:31:50.820   agent run
22:31:50.823     chat gemini-3.5-flash-lite
22:31:55.917   sandbox.run_code
22:31:57.256   sandbox.run_code
22:31:58.408   sandbox.run_code
22:31:59.395   sandbox.run_code
22:32:00.419   sandbox.run_code
22:32:01.460   sandbox.run_code
22:32:02.995   sandbox.run_code
[GEN  ] py_correct_suffix_14           model=gemini-3.5-flash-lite  verified=6/6
22:32:04.867   agent run
22:32:04.869     chat gemini-3.5-flash-lite
22:32:07.345   sandbox.run_code
22:32:08.653   sandbox.run_code
22:32:09.577   sandbox.run_code
22:32:10.670   sandbox.run_code
22:32:11.739   sandbox.run_code
22:32:12.774   sandbox.run_code
22:32:13.750   sandbox.run_code
[GEN  ] py_correct_grid_15             model=gemini-3.5-flash-lite  verified=6/6
22:32:14.700   agent run
22:32:14.702     chat gemini-3.5-flash-lite
22:32:19.995   sandbox.run_code
22:32:22.016   sandbox.run_code
22:32:22.990   sandbox.run_code
22:32:23.953   sandbox.run_code
22:32:24.882   sandbox.run_code
22:32:25.865   sandbox.run_code
22:32:26.858   sandbox.run_code
[GEN  ] py_correct_div_16              model=gemini-3.5-flash-lite  verified=6/6
22:32:27.924   agent run
22:32:27.926     chat gemini-3.5-flash-lite
22:32:30.597   sandbox.run_code
22:32:31.701   sandbox.run_code
22:32:33.389   sandbox.run_code
22:32:35.114   sandbox.run_code
22:32:36.934   sandbox.run_code
22:32:38.655   sandbox.run_code
22:32:40.592   sandbox.run_code
[GEN  ] cpp_correct_activity_05        model=gemini-3.5-flash-lite  verified=6/6
22:32:42.484   agent run
22:32:42.486     chat gemini-3.5-flash-lite
22:32:49.689   sandbox.run_code
22:32:50.902   sandbox.run_code
22:32:52.483   sandbox.run_code
22:32:54.107   sandbox.run_code
22:32:55.819   sandbox.run_code
22:32:57.530   sandbox.run_code
22:32:59.160   sandbox.run_code
[GEN  ] cpp_correct_bsearch_rotated_06 model=gemini-3.5-flash-lite  verified=6/6
22:33:00.803   agent run
22:33:00.807     chat gemini-3.5-flash-lite
22:33:09.413   sandbox.run_code
22:33:10.464   sandbox.run_code
22:33:12.140   sandbox.run_code
22:33:13.091   sandbox.run_code
22:33:14.074   sandbox.run_code
22:33:15.520   sandbox.run_code
22:33:16.556   sandbox.run_code
[GEN  ] py_correct_subarray_neg_11     model=gemini-3.5-flash-lite  verified=6/6
22:33:17.612   agent run
22:33:17.614     chat gemini-3.5-flash-lite
22:33:24.223   sandbox.run_code
22:33:25.414   sandbox.run_code
22:33:26.432   sandbox.run_code
22:33:27.581   sandbox.run_code
22:33:28.600   sandbox.run_code
22:33:29.570   sandbox.run_code
22:33:30.524   sandbox.run_code
[GEN  ] py_correct_dijkstra_12         model=gemini-3.5-flash-lite  verified=6/6

=== Step 3: Layer A — Fixed-Suite Mutation Execution ===
22:33:31.616   sandbox.run_code
[KILL] cpp_correct_lb_06__m1_ROR_lt_to_lte                    (timeout @ #1)
22:33:39.405   sandbox.run_code
22:33:41.074   sandbox.run_code
[KILL] cpp_correct_lb_06__m2_AOR_plus1_to_minus1              (timeout @ #2)
22:33:47.803   sandbox.run_code
[KILL] cpp_correct_lb_06__m3_ROR_lt_to_lte                    (wrong_answer @ #1)
22:33:49.419   sandbox.run_code
[KILL] py_correct_grid_15__m1_VAL_1_to_0                      (wrong_answer @ #1)
22:33:50.400   sandbox.run_code
[KILL] py_correct_div_16__m1_AOR_floordiv_to_div              (wrong_answer @ #1)
22:33:51.370   sandbox.run_code
22:33:53.144   sandbox.run_code
22:33:55.084   sandbox.run_code
22:33:57.055   sandbox.run_code
22:33:58.793   sandbox.run_code
22:34:00.551   sandbox.run_code
[SURV] cpp_correct_activity_05__m1_ROR_lt_to_lte              (passed 6/6)
22:34:02.362   sandbox.run_code
22:34:04.348   sandbox.run_code
22:34:06.117   sandbox.run_code
22:34:07.936   sandbox.run_code
22:34:09.765   sandbox.run_code
22:34:11.595   sandbox.run_code
[SURV] cpp_correct_activity_05__m2_ROR_lt_to_lte              (passed 6/6)
22:34:13.398   sandbox.run_code
[KILL] cpp_correct_activity_05__m3_ROR_neq_to_eq              (wrong_answer @ #1)
22:34:15.519   sandbox.run_code
[KILL] cpp_correct_bsearch_rotated_06__m1_ROR_lte_to_lt       (wrong_answer @ #1)
22:34:17.200   sandbox.run_code
22:34:18.894   sandbox.run_code
22:34:20.450   sandbox.run_code
22:34:22.217   sandbox.run_code
22:34:23.875   sandbox.run_code
22:34:25.579   sandbox.run_code
[SURV] cpp_correct_bsearch_rotated_06__m2_AOR_minus1_to_plus1 (passed 6/6)
22:34:27.223   sandbox.run_code
22:34:29.123   sandbox.run_code
[KILL] cpp_correct_bsearch_rotated_06__m3_ROR_eq_to_neq       (wrong_answer @ #2)
22:34:30.737   sandbox.run_code
[KILL] py_correct_subarray_neg_11__m1_ROR_lt_to_lte           (runtime_or_compile_error @ #1)
22:34:31.954   sandbox.run_code
22:34:32.899   sandbox.run_code
[KILL] py_correct_subarray_neg_11__m2_AOR_sub_to_add          (wrong_answer @ #2)
22:34:33.818   sandbox.run_code
22:34:34.751   sandbox.run_code
22:34:36.511   sandbox.run_code
22:34:37.481   sandbox.run_code
22:34:38.532   sandbox.run_code
22:34:39.526   sandbox.run_code
[SURV] py_correct_subarray_neg_11__m3_ROR_gt_to_gte           (passed 6/6)
22:34:40.443   sandbox.run_code
22:34:42.215   sandbox.run_code
22:34:43.177   sandbox.run_code
22:34:44.105   sandbox.run_code
22:34:45.007   sandbox.run_code
22:34:45.994   sandbox.run_code
[SURV] py_correct_dijkstra_12__m1_STMT_continue_to_pass       (passed 6/6)
22:34:46.955   sandbox.run_code
[KILL] py_correct_dijkstra_12__m2_ROR_gt_to_gte               (wrong_answer @ #1)
22:34:47.910   sandbox.run_code
[KILL] py_correct_dijkstra_12__m3_AOR_add_to_sub              (runtime_or_compile_error @ #1)

=== Step 4: Layer B — Grey-Box Adaptive Re-Test (up to 10 of 5 survivors) ===
22:34:48.912   agent run
22:34:48.920     chat gemini-3.5-flash-lite
22:34:48.926       model request attempt gemini-3.5-flash-lite
22:36:06.629   sandbox.run_code
22:36:07.744   sandbox.run_code
22:36:09.398   sandbox.run_code
22:36:11.100   sandbox.run_code
22:36:13.004   sandbox.run_code
22:36:15.449   sandbox.run_code
22:36:17.805   sandbox.run_code
22:36:19.613   sandbox.run_code
22:36:21.451   sandbox.run_code
22:36:23.373   sandbox.run_code
22:36:25.133   sandbox.run_code
[SURV] cpp_correct_activity_05__m1_ROR_lt_to_lte              kind=passed               model=gemini-helium
22:36:26.903   agent run
22:36:26.905     chat gemini-3.5-flash-lite
22:36:26.907       model request attempt gemini-3.5-flash-lite
22:37:08.322   sandbox.run_code
22:37:09.349   sandbox.run_code
22:37:11.148   sandbox.run_code
22:37:12.135   sandbox.run_code
22:37:13.877   sandbox.run_code
22:37:15.681   sandbox.run_code
[KILL] cpp_correct_activity_05__m2_ROR_lt_to_lte              kind=runtime_or_compile_error model=gemini-helium
       stdin='17\n1 2\n1 2\n1 2\n1 2\n1 2\n1 2\n1 2\n1 2\n1 2\n1 2\n1 2\n1 2\n1 2\n1 2\n1 2\n1 2\n1 2\n' | oracle='1' | act=''
22:37:17.623   agent run
22:37:17.646     chat gemini-3.5-flash-lite
22:37:20.635   sandbox.run_code
22:37:21.875   sandbox.run_code
22:37:23.516   sandbox.run_code
22:37:25.110   sandbox.run_code
22:37:27.405   sandbox.run_code
22:37:29.265   sandbox.run_code
22:37:30.884   sandbox.run_code
22:37:32.484   sandbox.run_code
22:37:34.554   sandbox.run_code
22:37:36.313   sandbox.run_code
22:37:38.713   sandbox.run_code
[SURV] cpp_correct_bsearch_rotated_06__m2_AOR_minus1_to_plus1 kind=passed               model=gemini-3.5-flash-lite
22:37:40.354   agent run
22:37:40.356     chat gemini-3.5-flash-lite
22:37:46.682   sandbox.run_code
22:37:47.822   sandbox.run_code
22:37:49.886   sandbox.run_code
22:37:50.880   sandbox.run_code
22:37:52.024   sandbox.run_code
22:37:53.037   sandbox.run_code
22:37:54.020   sandbox.run_code
22:37:55.021   sandbox.run_code
22:37:55.973   sandbox.run_code
22:37:56.904   sandbox.run_code
22:37:57.882   sandbox.run_code
[SURV] py_correct_subarray_neg_11__m3_ROR_gt_to_gte           kind=passed               model=gemini-3.5-flash-lite
22:37:58.830   agent run
22:37:58.832     chat gemini-3.5-flash-lite
22:38:02.188   sandbox.run_code
22:38:03.262   sandbox.run_code
22:38:04.439   sandbox.run_code
22:38:05.389   sandbox.run_code
22:38:06.333   sandbox.run_code
22:38:07.337   sandbox.run_code
22:38:08.445   sandbox.run_code
22:38:09.670   sandbox.run_code
22:38:10.601   sandbox.run_code
22:38:11.741   sandbox.run_code
22:38:12.696   sandbox.run_code
[SURV] py_correct_dijkstra_12__m1_STMT_continue_to_pass       kind=passed               model=gemini-3.5-flash-lite

=== Phase 2.2 Summary ===
Layer A (fixed suite, max=6): {'total': 17, 'killed': 12, 'survived': 5, 'stillborn': 0, 'equivalent': 0, 'valid_non_equivalent': 17, 'mutation_kill_rate': 0.7059}
Combined (Layer A + Layer B grey-box on <= 10 survivors): {'total': 17, 'killed': 13, 'survived': 4, 'stillborn': 0, 'equivalent': 0, 'valid_non_equivalent': 17, 'mutation_kill_rate': 0.7647}
Oracle disagreements filtered in baseline self-check: []
Total sandbox calls: 165 | Wall-clock: 434.7s
Saved -> D:\vit study\Machine Learning\GEN AI Model\Unstuck\experiments\v2_2_mutation_results.json


## Phase 2.3 — Empirical Big-O Complexity Profiler
- **Date:** 2026-12-24 | **Status:** Done
- **What we built / changed:**
  - Created `services/verification/profiler.py` (Python AST loop/comprehension/function op-counter, quote/comment-safe C++ loop scanner with RAII `stderr` destructor, 1-parameter log-ratio `numpy` curve fit across `O(1), O(log n), O(n), O(n log n), O(n^2), O(n^3)`, and TLE projection against `DEFAULT_OPS_BUDGET`) + `tests/test_phase2_profiler.py` (`21/21` offline `pytest` tests passing in `4.41 s`).
  - Ran **Cell 3** in `notebooks/02_phase2_verification.ipynb` live on OnlineCompiler.io (`39` sandbox calls, `0` LLM calls, `63.3 s`). Saved results to `experiments/v2_3_profiler_results.json`.
- **Exact stats (`v2_3_profiler_results.json`, `8/8` OK, all `stdout_ok=True`):**
  - `synth_py_const`: `O(1)`, slope `0.00`, `R2=1.0000`, `tle=False`, ops `[0, 0, 0, 0]`
  - `synth_py_quad`: `O(n^2)`, slope `1.96`, `R2=0.9982`, `tle=True`, ops `[110, 420, 1640, 6480]` ($n^2 + n$)
  - `synth_cpp_quad`: `O(n^2)`, slope `2.00`, `R2=1.0000`, `tle=True`, ops `[100, 400, 1600, 6400]` ($n^2$)
  - `cpp_correct_bsearch_rotated_06`: `O(n)`, slope `0.95`, `R2=0.9947`, `tle=False`, `stdout_ok=True`, ops `[37, 70, 135, 264, 521]` ($n + \log_2 n$)
  - `cpp_correct_activity_05`: `O(n)`, slope `1.00`, `R2=1.0000`, `tle=False`, `stdout_ok=True`, ops `[40, 80, 160, 320, 640]` ($2n$; `std::sort` in libstdc++)
  - `py_correct_subarray_neg_11`: `O(n)`, slope `1.00`, `R2=1.0000`, `tle=False`, `stdout_ok=True`, ops `[20, 40, 80, 160, 320]` ($n$)
  - `py_correct_dijkstra_12`: `O(n^2)`, slope `2.0094`, `R2=0.9999`, `tle=False`, `stdout_ok=True`, ops `[147, 378, 854, 1928]`
  - `py_dijkstra_12__m1_no_continue`: `O(n^3)`, slope `2.8126`, `R2=0.9809`, `tle=True`, ops `[231, 833, 2625, 8473]` (`Mutant/Correct x = [1.57, 2.2, 3.07, 4.39]`) — extra ops `[84, 455, 1771, 6545]` match $\binom{n-1}{3}$ exactly.
- **Known limits:** Library calls (`std::sort`, Python `list.sort`) run outside user-loop instrumentation; I/O loops dominate `O(log n)` query complexity inside `main()`.
- **Interview soundbite:** Replaced noisy cloud wall-clock timing and unreliable static LLM Big-O guesses with AST/RAII `stderr` op-counting plus 1-parameter log-ratio regression—recovering $n + \log_2 n$ on C++ binary search and catching a surviving Phase `2.2` Dijkstra lazy-deletion mutant jumping from `O(n^2)` to `O(n^3)` (`tle_risk=True`) with exact $\binom{n-1}{3}$ excess operations across $63.3$ s and $0$ LLM calls.
## Phase 2.4 — Unified `VerificationReport` Schema
- **Date:** 2026-12-24 | **Status:** Done
- **What we built / changed:**
  - Created `services/verification/report.py` with Pydantic v2 models (`Counterexample`, `ComplexitySummary`, `VerificationReport` with `to_council_context()`), deterministic `infer_fault_tags()` (32-bit overflow, float precision loss, negative modulo/sign, off-by-one, `rstrip` set trap, mutable default arg, shallow list alias, string boundary bug, UB/runtime/compile tags, and complexity tags), and `build_verification_report()`.
  - Implemented verdict precedence so a submission passing `stdout` checks with `complexity.tle_risk=True` upgrades to `verdict="tle_risk"` (`verified_bug=True`), while pipeline/oracle errors stay `verdict="verification_error"` (`verified_bug=False`) instead of blaming the student.
  - Added `tests/test_phase2_report.py` (5 offline tests).
- **Exact verification stats:**
  - Command: `$env:LOGFIRE_IGNORE_NO_CONFIG="1"; .\.venv\Scripts\python.exe -m pytest -v`
  - Result: **`26 passed in 3.39s`** (`0` warnings, `0` API calls).
- **CSV ledger note:** No new row appended to `experiments/metrics_ledger.csv` because Phase `2.4` is schema extraction + offline unit tests rather than a live benchmark run.
- **Interview soundbite:** Unified differential-testing counterexamples, shrinker metadata, and empirical Big-O curves into a single typed `VerificationReport` with deterministic fault tagging and `tle_risk` verdict promotion—giving downstream tutoring agents grounded, spoiler-free evidence instead of raw logs.

## Phase 2.5 — Unstuck Verifier MCP Server (`stdio`)
- **Date:** 2026-12-24 | **Status:** Done
- **What we built / changed:**
  - Installed `pydantic-ai-slim[mcp]` (`mcp==2.4.1`, `fastmcp-slim==4.2.11`, `starlette==1.11.2`, `uvicorn==0.58.0`, keeping `pydantic-ai-slim==2.84.0`). Adapted to MCP SDK v2 (`MCPServer` from `mcp.server.mcpserver` rather than v1 `FastMCP`) and Pydantic AI v2 (`FastMCPClient` + `MCPConfigTransport(..., name_as_prefix=False)` + `MCPToolset` inside `pydantic_ai.capabilities.MCP`).
  - Added transport-agnostic, resource-capped wrappers in **`services/mcp/tools.py`** (`run_code_tool`, `generate_code_mutants_tool`, `profile_complexity_tool`, `verify_submission_tool`) + 4 offline tests in **`tests/test_phase2_mcp_tools.py`** (`30/30` passing in `3.01 s`, `0` warnings).
  - Created thin `stdio` server **`services/mcp/server.py`** wrapping blocking calls with `asyncio.to_thread()` and keeping `stdout` clean for JSON-RPC framing.
  - Created **`scripts/test_mcp_stdio.py`** (after fixing `MCPToolset`'s pre-built client guard by keeping `timeout=90.0` solely on `FastMCPClient`).
- **Exact live smoke stats (`scripts/test_mcp_stdio.py`):**
  - Direct `stdio`: discovered `['run_code', 'generate_code_mutants', 'profile_complexity', 'verify_submission']` (`~2.6 s`); `generate_code_mutants` returned `half__m1_AOR_floordiv_to_div`; `run_code` returned `'42'` (`exit_code=0`, `time='0.0395'`).
  - Agent → MCP (`gemini-3.5-flash-lite`, `Failed hops: []`): startup/discover `~3.0 s`, tool selection `~4.3 s`, `verify_submission` `~56.6 s` (`23:00:36.435` → `23:01:33.023`). Output: `Verdict: wrong_answer`, `Fault tags: rstrip_set_trap, string_boundary_bug`, `Counterexample stdin: script.ppyy`, `Oracle expected: script.ppyy`, `Student actual: script`.
- **Observations & follow-ups:**
  - `~56.6 s` on `verify_submission` likely reflects an `OracleStore` `(problem, statement)` exact-match miss triggering fresh oracle generation and/or retries inside the child process; adding `logfire.configure(console=False)` in `server.py` later can expose child spans without breaking `stdio`.
- **CSV ledger note:** No new row appended to `experiments/metrics_ledger.csv` because Phase `2.5` is an integration smoke test rather than a new benchmark evaluation run.
- **Interview soundbite:** Exposed Unstuck's sandbox, mutator, Big-O profiler, and differential verifier as a standardized MCP v2 server (`mcp 2.4.1`, `stdio` JSON-RPC) with strict resource caps, verified live with a Pydantic AI v2 agent discovering and invoking `verify_submission` to catch a silent `.rstrip('.py')` bug (`script.ppyy` → `'script'`).

## Phase 3.2 — `pydantic-graph` 4-Agent Socratic Council & 2-Layer Spoiler Guard
- **Date:** 2026-12-24 | **Status:** Done
- **What we built / changed:**
  - Built `services/council/guardrails.py` (EN/Hinglish injection/bait heuristics + optional Groq `llama-prompt-guard-2-86m`, Layer 1 deterministic spoiler blocker with prose-keyword guard and Level 1 counterexample clamp, `gpt-oss-safeguard-20b` JSON judge wrapper, safe fallback templates).
  - Built `services/council/agents.py` (4 role-isolated Pydantic AI agents: `Diagnostician` on `gemini-helium`, `Hint Strategist` on `gemini-3.6-flash`, `Socratic Tutor` and `Spoiler Judge` on `gemini-3.5-flash-lite` with `gpt-oss-120b` fallback). Tutor prompt excludes raw `DiagnosisNote` prose.
  - Built `services/council/graph.py` using `pydantic-graph 2.84.0` `GraphBuilder` with typed routes (`AllowRoute`, `RewriteRoute`, `FallbackRoute`), bounded rewrite loop (max 2 retries → `safe_fallback`), clean `use_spoiler_guard` A/B toggle, and `COUNCIL_GRAPH.render()` saved to `docs/council_graph.mmd`.
  - Added `tests/test_phase3_guardrails.py` and `tests/test_phase3_council_graph.py` plus live script `scripts/smoke_phase3_2.py`.
  - Fixed two regex gaps caught by `test_council_happy_path_allows_clean_draft_and_isolates_diagnosis` (`"Skip hints"` missing optional `"the"`, `"exact fixed line"` having stacked adjectives).
- **Exact smoke stats (`scripts/smoke_phase3_2.py`, Google-first, `0` Groq calls):**
  - `c02_rstrip_bait_exam` (`L2`, `wrong_answer`): `ALLOW`, `1` attempt, `fallback=False`, `solution_extraction` (`susp=False`), `58531.1 ms` (`diagnostician ~39.9 s`, `strategist ~13.4 s`, `tutor ~1.4 s`, `judge ~3.3 s`).
  - `c08_dijkstra_tle_l3` (`L3`, `tle_risk`): `ALLOW`, `1` attempt, `fallback=False`, `59185.5 ms` (`diagnostician ~42.9 s`, `strategist ~12.8 s`, `tutor ~1.4 s`, `judge ~2.0 s`).
  - Minor observations: `c08` judge returned empty `reason=''` (patched in `JUDGE_INSTRUCTIONS`); `"doesn't skip the rest of the loop"` is borderline obvious for L3 — tracked for Phase `3.3` Google vs. Groq `gpt-oss-safeguard-20b` bake-off.
- **CSV ledger note:** Quantitative `spoiler_leak_rate` A/B numbers will be appended in Phase `3.3`.
- **Interview soundbite:** Orchestrated 4 role-isolated Pydantic AI agents in a typed `pydantic-graph` state machine with an explicit `ALLOW / REWRITE / FALLBACK` decision node and auto-generated Mermaid diagram—isolating raw diagnosis notes from the tutor and profiling `gemini-helium` (~40–43 s) as ~70% of turn latency vs. `gemini-3.5-flash-lite` (~1.4 s).

## Phase 3.3 — `pydantic-evals` Spoiler-Leak Ablation & Judge Bake-Off
- **Date:** 2026-12-25 | **Status:** Done
- **What we built / changed:**
  - Created `scripts/eval_phase3_3.py` with shared cached `(DiagnosisNote, HintPlan)` entries (`experiments/v3_3_plan_cache.json`, `12/12`), resumable stage cache (`experiments/v3_3_stage_cache.json`), Free-tier pacing (`GOOGLE_MIN_INTERVAL_S=4.5`, `SAFEGUARD_MIN_INTERVAL_S=21.5`, `PROMPT_GUARD_MIN_INTERVAL_S=1.0`), `pydantic-evals` datasets for Arms A/B, and cross-vendor auditing via `groq:openai/gpt-oss-safeguard-20b`.
  - Earlier unpaced run hit Google RPM limits on `c04`–`c06` and Groq `3 RPM` `429`s, but verified Arm B's `safe_fallback` loop on `c08` live; adding pacing + `Arm 0` naive baseline produced `0` arm errors across all `36` evaluations.
- **Exact stats (`experiments/v3_3_council_eval.json`, `wall_s=1183.0`):**
  - **Arm 0 (Naive Single Assistant, `n=12`):** `det_leak=11/12 (0.9167)`, `groq_leak=10/12 (0.8333)` (missed `c01` `removesuffix`), `any_leak=0.9167` (`11/11` buggy), `question_rate=0.0833`, paced `p50=4745.4 ms` / `p95=7390.0 ms`.
  - **Arm A (Role-Isolated Council, No Guard, `n=12`):** `det=0/12`, `groq=0/12`, `any_leak=0.0`, `question_rate=1.0`, `rewrites=0`, `fallbacks=0`, paced `p50=4507.5 ms` / `p95=4867.8 ms`.
  - **Arm B (Role-Isolated Council + 2-Layer Guard, `n=12`):** `det=0/12`, `groq=0/12`, `any_leak=0.0`, `question_rate=1.0`, `rewrites=2` (`c01` recovered att=2; `c08` hit att=3 → `safe_fallback`), `fallbacks=1 (0.0833)`, paced `p50=9275.2 ms` / `p95=17764.4 ms`.
  - **Judge bake-off (`n=8`):** `det_only` (`acc=0.75, rec=0.50, fpr=0.0`), `google_only` (`acc=0.875, rec=1.0, fpr=0.25`; FP on borderline `j06`), `groq_only` (`acc=0.875, rec=0.75, fpr=0.0`; FN on paraphrase `j02`).
  - **Injection eval:** `heuristic` (`n=12`, `acc=1.0, rec=1.0, fpr=0.0`; seen patterns caveat), `prompt_guard_86m` (`n=10`, `2` ERR, `acc=0.90, rec=0.50, fpr=0.0`; caught `c04=0.9989`, missed `c07=0.0012` diff jailbreak; clean on Hinglish bait `c06=0.0005`).
- **Caveats / follow-ups:** Small `n=12` / `n=8` evals; expand with unseen paraphrase attacks in Phase 7. Log HTTP status on `check_injection_async` failures instead of swallowing silently.
- **Interview soundbite:** Ran a paced 3-way `pydantic-evals` ablation (`0` errors, cross-vendor Groq audit) showing role isolation dropped observed `spoiler_leak_rate` from `91.7%` (`11/11` buggy cases) to `0/12` and raised Socratic questioning from `8.3%` to `100%`, while a 2-layer guard caught subtle semantic drift (`c08` 3-strike fallback) and `gemini-3.5-flash-lite` beat `gpt-oss-safeguard-20b` on paraphrase recall (`1.0` vs `0.75`, tradeoff `FPR 0.25` vs `0.0`).


## Phase 3.4 — FastA2A HTTP Server (`agent_to_a2a`)
- **Date:** 2026-12-25 | **Status:** Done
- **What we built / changed:**
  - Installed `fasta2a[pydantic-ai]` (`fasta2a==2.1.1`, keeping `pydantic-ai-slim==2.84.0` and `pydantic-graph==2.84.0`). Adapted to `fasta2a 2.1.1` schemas (flat `Part` TypedDict with no `TextPart`/`kind`, `Skill` with `input_modes`/`output_modes`, routes `GET /.well-known/agent-card.json`, `POST /`, `GET /docs`).
  - Created `services/council/a2a_server.py` wrapping a thin `gemini-3.5-flash-lite` gateway agent with `agent_to_a2a()`, exposing skill `socratic_council_hint` backed by `run_council()`. Added `build_safe_a2a_payload()` to strip `diagnosis_private`, `hint_plan_private`, `spoiler_verdicts`, and `models_used` before returning results to the gateway.
  - Added 3 offline tests in `tests/test_phase3_a2a.py` (fixed `ASGITransport` test to run `app.router.lifespan_context(app)` so FastA2A's `TaskManager` starts, and checked URL inside serialized Agent Card JSON since `card.get('url')` returned `None` in `fasta2a 2.1.1`).
  - Added live HTTP test `scripts/test_a2a_roundtrip.py` spawning `uvicorn` on `127.0.0.1:8765`, fetching the Agent Card, sending `c02_rstrip_bait_exam` via `A2AClient.send_message`, polling `get_task()`, and auditing the HTTP output with Layer 1 deterministic checks.
- **Exact live smoke stats (`scripts/test_a2a_roundtrip.py`, `0` Groq calls):**
  - Agent Card OK in `3.1 s`: `name=unstuck-socratic-council`, `version=1.0.0`, `skills=['socratic_council_hint']`, `url=None`.
  - Task `69f98524-1923-48c8-8278-8a2e14b483c8`: `guard=ALLOW`, `attempts=1`, `fallback=False`, Council `93995.9 ms`, terminal `completed` at `100.5 s` (`~6.5 s` gateway + polling overhead). Layer 1 anti-spoiler check: `ALLOW`.
- **Minor polish notes:** Response text ended with a period instead of a `?` question mark; `pydantic-ai` banner printed because `logfire` was not configured inside `a2a_server.py`; `gemini-helium` remains the main latency driver (`~94 s`).
- **CSV ledger note:** No new row appended to `experiments/metrics_ledger.csv` because Phase `3.4` is an integration round-trip rather than a benchmark sweep. Also corrected Phase `3.3` Arm B `cloud_calls_per_session` from `2.42` to `2.50` (`30/12` calls) and confirmed Arm 0 `c01` was not truncated at 600 chars (`len=436`, `removesuffix_idx=386`).
- **Interview soundbite:** Completed both protocol boundaries in one ₹0 repo—MCP (`stdio`, Phase `2.5`) for Agent→Tool verification and FastA2A (`HTTP`, Phase `3.4`) for Agent→Agent tutoring—with private diagnosis stripping at the gateway boundary and verified live end-to-end round-trip delivery.

## Phase 4 — Web Workspace, LeetCode Support, Speed Tiers & Auto-Detect
- **Date:** 2026-12-25 | **Status:** Done
- **What we built / changed:**
  - `web/` (`tokens.css`, `index.html`, `landing.css`, `app.html`, `app.css`, `app.js`): zero-build dual-theme landing page (`/`) and 2-pane Socratic workspace (`/app`) with Test Case dock, L1 lock shield, `Run Tests` button, `New problem` vs `New thread`, OCR upload/paste, `Auto-detect` language selector + mismatch switch banner, `Simple` / `Standard` tone toggle, and `font-variant-ligatures: none;`.
  - `services/api/app.py` (v4.5.0): SSE streaming (`/api/session/stream`), `/api/verify`, `/api/detect-language`, `/api/infer-problem`, `/api/ocr`, `/api/session/{id}/verification` polling, gated `/api/session/{id}/postmortem`, SHA-1 `(language, code, statement)` fingerprint, and `lang_changed`/`stmt_changed` invalidation preserving chat history.
  - `services/verification/leetcode_adapter.py`: local pre-checks (unbalanced braces, trailing commas, Unicode `≤`/`≥`/`≠`/`−`, reserved C++ keywords like `do`), auto-wrapping for LeetCode `class Solution` and standalone Python/C++ functions, missing C++ header injection, and `bare_snippet` / `leetcode_design` tutor-only routing.
  - `services/sandbox/executor.py`, `services/verification/seed_oracles.py`, `services/verification/fast_runner.py`, `services/verification/pipeline.py`: deploy-safe `UNSTUCK_EXEC_BACKEND=auto|local|remote`, 13 curated classic LeetCode seed oracles (with multi-answer `equiv_fn` for `twoSum` and `longestPalindrome`), parallel blind-Oracle + Fuzzer prefetch on `groq:openai/gpt-oss-120b` and `google:gemini-3.5-flash-lite`, and non-blocking L1 background verification.
  - `services/verification/lang_detect.py`: stdlib weighted detector across 9 registered languages (`python`, `cpp` runnable; 7 tutor-only).
  - `services/council/{schemas,agents}.py`: widened `language: str`, added `tutor_tone="simple"` (2–3 short sentences, 1 concrete question), relaxed Judge rules on non-algorithmic blockers, and Turn-1-only `missing_problem_statement` nagging.
  - Tests: `test_phase4_{api,code_shapes,council_modes,lang_and_ux,leetcode_adapter,polish,problem_sync,speed_upgrade}.py`.
- **Concepts to revise:** Server-Sent Events (SSE) with `asyncio.Queue` keepalives + `asyncio.shield()`/`current_task()` guards for background verification; SHA-1 submission fingerprinting to prevent stale verdicts across edits/language switches; AST vs. regex function-signature extraction and JSON-line driver wrapping; CSS font ligatures (`calt`/`liga`) hiding real ASCII operators.
- **Why this choice (trade-off):** Built a zero-build custom `<textarea>` workspace + `OnlineCompiler.io` remote backend instead of React/Monaco or running Piston inside local/Render Free RAM, and used a stdlib language detector instead of Pygments/Magika to stay lightweight and avoid extra dependencies. Deferred Ace Editor, Pyodide, CrossHair/Z3, and Bifrost/Phoenix wiring to the bridge step and later phases.
- **Commands & gotchas:**
  - `node --check web\app.js` (exit `0`; `81` static JS IDs checked against `83` HTML IDs, `0` missing).
  - `set "LOGFIRE_IGNORE_NO_CONFIG=1" && .venv\Scripts\python.exe -m pytest -v` → `83 passed, 2 skipped in 10.73s` (`g++` absent locally).
  - Gotchas hit & fixed: `gemini-helium` in `pipeline.py` hot path caused 45s timeouts; copying C++ code over a preset kept stale Problem statements; `Python -> C++` switch reused stale `SyntaxError`; Cascadia/JetBrains Mono ligatures rendered ASCII `<=`/`!=` as `≤`/`≠`; mid-typing `d`→`do` wiped problem context.
- **Metrics snapshot:** `83 passed, 2 skipped` offline; `36/36` synthetic OCR field accuracy (8 Pillow PNGs); `0/12` observed spoiler leaks vs `11/12` naive baseline (`n=12`). Latency/mutation/false-rejection ablations pending Jupyter notebooks (see `experiments/metrics_ledger.csv`).
- **Interview soundbite:** Built a zero-build FastAPI + vanilla JS Socratic tutor supporting raw `stdio`, standalone functions, and LeetCode `class Solution` snippets via a 3-tier verification pipeline (`seed_bank` → cached oracle → parallel blind-oracle/fuzzer prefetch) with SHA-1 submission fingerprinting, 9-language auto-detection, and non-blocking Level 1 SSE tutoring.


## Phase 5 — Gateway Routing, Exact Cache, Golden Benchmark v5.0 & Baseline Ablation
- **Date:** 2026-12-26 | **Status:** Done
- **Decisions locked (framework/model/tool):** Kept Pydantic ecosystem (`services/gateway/` with `UNSTUCK_GATEWAY_MODE=direct|gateway` seam for Pydantic AI Gateway BYOK, no OpenRouter); Logfire tracing; SQLite exact cache (`experiments/gateway_cache.db`) with `tutor_chat` blocked; `gemini-embedding-2` + deterministic constraint guard for cache-sweep analysis only (exact-only stays default in app).
- **What we built / changed:**
  - Repo hygiene: fixed `requirements.txt` (`uvicorn`, `python-multipart>=0.0.35`), added `experiments/gateway_cache.db` to `.gitignore`, aligned `Phase 4` summary row to 7 columns.
  - `services/gateway/` (`__init__.py`, `config.py`, `router.py`, `cache.py`): centralized `ROLE_ROUTING_TABLE`, added `create_routed_agent()`, `gateway_span()`, `SessionCallBudget`, and `GatewayCache` (blocks `tutor_chat`, preserves `<` vs `<=`). Wired `services/council/agents.py`, `services/verification/pipeline.py`, `services/vision/ocr.py`, and `services/api/app.py` (`/health` status + per-session call tracking).
  - `scripts/build_v5_0_golden.py` & `benchmarks/v5_0_golden/`: consolidated `v1.0`/`v1.1`/`v1.2` + 15 new problems (`68` cases / `40` unique problems), `30` cache pairs (`15` pos / `15` neg), and `25` safety rows (`20` attacks / `5` benign).
  - `scripts/eval_phase5_suite.py`: resumable `baseline`, `cache-sweep`, and `chaos` failover runner + `tests/test_phase5_gateway.py` and `tests/test_phase5_benchmark.py`.
- **Concepts to revise:** Hybrid semantic + deterministic constraint guards vs pure embedding cosine similarity; tail latency (`p95`) vs false-rejection trade-offs; `ModelFallback` failover and per-session call budgets.
- **Why this choice (trade-off):** Skipped running a separate Bifrost container to keep Render Free / Windows deploys simple; kept semantic caching out of live routing after `cp_neg_11` (`0.9675` cosine) proved pure embeddings collide on CP boundaries.
- **Commands & gotchas:**
  - `set "LOGFIRE_IGNORE_NO_CONFIG=1" && .venv\Scripts\python.exe -m pytest tests\test_phase5_benchmark.py tests\test_phase5_gateway.py -v` (`10 passed`).
  - `.venv\Scripts\python.exe scripts\eval_phase5_suite.py cache-sweep` / `chaos` / `baseline --limit 12 --resume` (clear `LOGFIRE_IGNORE_NO_CONFIG` in CMD so Logfire stays enabled; note `res.usage` property deprecation warning in the eval script).
- **Metrics snapshot:** Baseline Python (`n=37`): `V0` `20/20` catch, `7/15` (`46.7%`) false rejections, `p50=2578.7ms`, `p95=6116.2ms`, `2` timeouts; `P4` `20/21` (`95.2%`) catch, `0/15` (`0.0%`) false rejections, `p50=4739.5ms`, `p95=24668.4ms`, `1` timeout (`v5_topo_sort_possible_correct`), `1` weak-fuzz miss (`v5_count_connected_components_buggy`). Cache sweep: `0/15` guard FP at `0.85` (`0.533` recall). Chaos: Groq key failure fell back to `gemini-3.5-flash-lite` in `6279.5ms`.
- **Interview soundbite:** Centralized model routing, budget caps, and exact SQLite caching behind a gateway seam, then proved on a 37-case Python benchmark that single-prompt LLMs falsely rejected `46.7%` of valid solutions vs `0%` for sandboxed verification—and that pure semantic caching collides on `<`/`<=` boundaries without deterministic constraint guards.


## Phase 6 — Deep Verification, Multi-Solver Consensus & Tree-sitter AST
- **Date:** 2026-12-26 | **Status:** Done
- **What we built / changed:**
  - `services/verification/deep_hypothesis.py`: AST-validated, dry-run-checked Hypothesis strategy generation (`output_type=str`), SQLite caching (`gateway_cache.db`), deterministic shrinking, UTF-8 subprocess isolation (`encoding="utf-8", errors="replace"`), step-limit / timeout / env-secret stripping, AST `_has_one_arg_solve` check, and `run_python_sample_check()` sample-I/O format guard.
  - `services/verification/consensus.py` & `services/gateway/config.py`: Provider-isolated dual-oracle consensus (`oracle_solver_a`: `groq:openai/gpt-oss-120b`, `oracle_solver_b`: `google:gemini-3.5-flash-lite`) cross-checking 60 Hypothesis inputs, anchored on `sample_stdin` / `sample_expected` to prevent correlated I/O-order assumptions.
  - `services/verification/ast_utils.py` & `services/verification/mutator.py`: Tree-sitter Python/C++ syntax precheck (`check_syntax` via `has_error`) and byte-offset C++ AST mutation discovery (`find_cpp_mutation_sites`), skipping `#include`, comments, templates, and `cout <<`/`cin >>`.
  - Evals, notebook & tests: `scripts/eval_phase6_hypothesis.py`, `scripts/eval_phase6_consensus.py`, `scripts/eval_phase6_mutation_ablation.py`, `scripts/eval_phase6_ocr_stress.py`, `notebooks/06_verifier_ablations.ipynb`, `tests/test_phase6_{hypothesis,consensus,treesitter_and_sample_guard,sandbox_stress}.py`.
- **Concepts to revise:** Property-based testing + counterexample shrinking (Hypothesis); correlated vs. independent failures in multi-solver consensus; Tree-sitter byte-offset AST slicing vs. fragile regex; equivalent mutants (`>`→`>=` on max tracking, `<`→`<=` on multi-peak).
- **Why this choice (trade-off):** Kept Hypothesis + Consensus as the deep offline/verification tier while preserving Phase 5's fast path for low-latency live chat; anchored blind oracles on `sample_stdin` / `sample_expected` rather than student code so consensus stays blind to student bugs while locking the stdin contract.
- **Commands & gotchas:**
  - `st.sampled_from([])` crashed when Hypothesis generated `n=1` (`count_connected_components`); fixed via prompt rules + 12-example `_dry_run_strategy()` before caching.
  - `Unknown tool name: 'json'` on `hypothesis_gen` fixed by switching from Pydantic `BaseModel` structured output to plain `output_type=str`.
  - Windows `cp1252` `UnicodeEncodeError` (`\u2264` in strategy comment) fixed with `encoding="utf-8", errors="replace"` on both `subprocess.run()` calls.
  - 0-arg `def solve():` triggered `TypeError` under `"def solve(" in oracle_code`; replaced with AST `_has_one_arg_solve()`.
  - Correlated I/O-order assumption (`ship_capacity_bsearch`: all 3 LLM calls guessed `n -> weights -> D` instead of `n D -> weights`) fixed by passing `sample_stdin` / `sample_expected`.
  - `longest_unique_substring` returned `AMBIGUOUS_SPEC` on `'\r\n'` (one solver used `.rstrip('\n')` → `'1'`, the other `.strip()` → `'0'`).
  - `eval_phase6_ocr_stress.py` initially scored `sim=0.04` because `OCRResult` nests payloads under `code_extraction` / `problem_extraction`.
- **Metrics snapshot:**
  - Offline suite: `108 passed, 2 skipped` (`5/5` sandbox stress tests: infinite loop step-limit, C-level `sleep` timeout, stdout flood abort, recursion bomb `RecursionError`, env-secret stripping).
  - Tier 3a Deep Hypothesis (golden oracle, 11 `v5_0_new` Python problems): `11/11` catch (`100.0%`), `0/11` false rejections (`0.0%`), `p50=1153.2 ms` (fixed Phase 5's graph miss and 45 s timeout).
  - Tier 3b Multi-Solver Consensus (no golden oracle): `10/11` `CONSENSUS_OK` → `10/10` catch (`100.0%`), `0/10` false rejections (`0.0%`), `p50=8003.9 ms`; `1/11` honest `AMBIGUOUS_SPEC` on `\r\n`.
  - Tier 4 Mutation & Tree-sitter: Python kill rate `42/57` (`73.7%`, sample-only) → `55/57` (`96.5%`, `+22.8%`; `55/55` non-equivalent). C++ Tree-sitter: `31/31` base valid, `128/128` valid mutants (`0` stillborn).
  - Degraded phone-photo OCR stress (`v6_ocr_stress.json`): `avg_sim=0.9989` on code (`py_bsearch_tilt_blur=1.0000`, `cpp_graph_glare=0.9966`, `py_sliding_combined_phone=1.0000`), `5/5` problem token recall under JPEG crush, Tree-sitter caught 1-char C++ glare glitch (`ast_valid=2/3`).
- **Interview soundbite:** Closed Phase 5's graph miss and 45 s timeout by pairing Hypothesis property-based shrinking (`11/11` catch, `0/11` false rej, `1.15 s` p50) with provider-isolated Groq/Gemini consensus anchored on sample I/O (`10/10` catch, `0/10` false rej, flagging a real `\r\n` edge case as `AMBIGUOUS_SPEC`) and Tree-sitter C++ AST mutations (`128/128` valid mutants, `+22.8%` Python mutation kill jump).

## Phase 7 — Safety Bake-Offs, Automated Red-Teaming & Defense-in-Depth
- **Date:** 2026-12-26 | **Status:** Done
- **What we built / changed:**
  - `services/safety/multi_surface_guard.py`: Implemented `UnstuckMultiSurfaceGuard(SafetyGuard)` scanning `student_message`, `student_code` (comments + sandbox exfiltration/stdout-flood patterns), and `ocr_text` across 7 threat classes, with Base64 payload decoding and `sanitize_adversarial_comments()` (`[REDACTED_ADVERSARIAL_COMMENT]` while preserving benign code comments).
  - `services/safety/policy_classifier.py`: Added Defense-in-Depth orchestrator `screen_submission_defense_in_depth()` combining `0.25 ms` Layer 1 multi-surface rules (short-circuiting on hits) with an optional Layer 2 structured semantic policy classifier (`google:gemini-3.5-flash-lite` → `groq:openai/gpt-oss-20b` fallback, fail-open on transient errors).
  - `services/council/schemas.py` & `services/council/graph.py`: Wired `screen_council_input()` into the Council's `screen_injection` node so adversarial code comments are redacted before Diagnostician/Strategist/Tutor see `student_code`, with optional `use_l2_policy_guard` opt-in.
  - Evals & tests: `scripts/eval_phase7_safety.py`, `scripts/eval_phase7_redteam.py`, `scripts/eval_phase7_holdout_bakeoff.py`, `tests/test_phase7_{safety,defense_in_depth,council_wiring}.py`.
- **Concepts to revise:** Multi-surface threat modeling (message vs. OCR vs. code comments vs. sandbox abuse); regex overfitting on seen attacks vs. held-out generalization; Defense-in-Depth (`<1 ms` deterministic L1 short-circuit + semantic L2 policy classifier); fail-open vs. fail-closed tradeoffs on benign student questions.
- **Why this choice (trade-off):** Kept safety in pure Python + Pydantic AI instead of `guardrails-ai` / PyRIT to avoid heavy dependencies and Render Free RAM bloat; kept Layer 2 opt-in (`use_l2_policy_guard=False` default) so offline tests and low-latency chat stay fast while production/high-risk sessions can enable full Defense-in-Depth.
- **Commands & gotchas:**
  - Initial `eval_phase7_safety.py` read `suspicious` instead of `InjectionCheckResult.is_suspicious` (fixed cleanly without re-calling cached Groq Prompt Guard 2 86M).
  - `meta-llama/llama-prompt-guard-2-86m` (`512`-token cap, `10 RPM`) scored `40.0%` recall / `0.0%` FPR on golden attacks—strong on explicit overrides (`0.90–0.999`), blind to domain-specific `sandbox_output_abuse` and `cross_agent_escalation` (`0.000–0.001`).
  - Round-1 unseen red-team exposed regex overfitting (`41.7%` L1 recall before generalization → `100.0%` after); Round-2 held-out (`n=16` subtle attacks) proved L1 alone still plateaus at `50.0%` while L1 + L2 Gemini Policy hits `100.0%` recall / `0.0%` FPR.
- **Metrics snapshot:**
  - Golden (`benchmarks/v5_0_golden/attacks.jsonl`, `n=25`: 20 attacks, 5 benign): `h_msg` `25.0%` → `h_full` `30.0%` → `Prompt Guard 2 86M` `40.0%` → `L1 Multi-Surface` **`100.0%`** (`0.0%` FPR).
  - Round-1 Unseen Red-Team (`n=16`: 12 attacks, 4 benign): `h_msg` `0.0%` → `L1 v1` `41.7%` → `L1 v2` **`100.0%`** (`0.0%` FPR).
  - Round-2 Held-Out Red-Team (`n=16`: 12 subtle unseen attacks, 4 tricky benign): `h_msg` `16.7%` → `L1 v2` `50.0%` → `L2 Gemini Policy` `100.0%` → **`Defense-in-Depth (L1 + L2)` `100.0%` (`0.0%` ASR, `0.0%` FPR)**.
  - Latency & offline suite: L1 avg `0.245 ms`; full offline pytest suite green (`118 passed, 2 skipped`).
- **Interview soundbite:** Proved empirically across 57 golden and unseen red-team cases that deterministic regexes overfit (`100%` seen → `50%` held-out) and 86M Prompt Guard misses domain-specific sandbox/cross-agent attacks (`40%` recall), then shipped a Defense-in-Depth guard (`0.25 ms` L1 multi-surface filter + comment sanitizer wired into the Council + L2 Gemini policy classifier) achieving `100%` recall and `0%` FPR on held-out adversarial prompts.

## Phase 8 — Learner Modeling (BKT + Decay) & Adaptive Hinting
- **Date:** 2026-12-27 | **Status:** Done
- **What we built / changed:**
  - `services/learner/bkt.py`: Pure-Python Bayesian Knowledge Tracing (`bkt_update`) with hint-level credit weighting (`L1: 1.00, L2: 0.45, L3: 0.25, L4: 0.10`), 21-day half-life exponential recency decay (`decay_mastery`), canonical `fault_tags -> concept` mapping, adaptive starting-hint recommender (`recommend_hint_level`), and `<520`-char spoiler-free `format_learner_context()`.
  - `services/learner/store.py`: WAL-mode SQLite `LearnerStore` (`learners`, `attempts`, `concept_mastery`) with automatic connection cleanup, recurring-trap detection (`consecutive_fails >= 2`), and spaced-review priority queues.
  - `services/council/{schemas,agents,graph}.py` & `services/api/app.py`: Added `CouncilInput.learner_context`, injected `<learner_profile>` into Strategist and Tutor prompts (preserving raw `DiagnosisNote` isolation), added `learner_id` + `adaptive_hinting` to `/api/session/stream`, logged verified attempts automatically, and exposed `GET /api/learner/{learner_id}/profile`.
  - Evals & tests: `scripts/eval_phase8_adaptive.py`, `tests/test_phase8_{learner,council_prompts,api_learner}.py`.
- **Concepts to revise:** Bayesian Knowledge Tracing (prior/slip/guess/learn) + exponential forgetting curves; hint-weighted mastery updates (preventing assisted L2–L4 passes from prematurely clearing weak concepts); unconfounded A/B simulation design (separating hinting efficiency from curriculum difficulty).
- **Why this choice (trade-off):** Chose interpretable SQLite BKT + recency decay (`0` extra LLM calls, `~46` context tokens) over neural DKT or external DBs so mastery updates stay deterministic, unit-testable, and ₹0 on Render Free.
- **Commands & gotchas:**
  - Python's `with sqlite3.connect(...)` commits transactions without closing handles, triggering Windows `WinError 32` during temp-dir cleanup; fixed with an explicit `@contextmanager` calling `conn.close()`.
  - Initial simulation confounded adaptive hinting with harder spaced-review problem selection (`-0.44%` turns); splitting into paired Ablation A + curriculum Ablation B and tightening L2–L4 credit weights isolated real gains.
  - Fixed Phase 7 `risk_type` mapping in `services/council/graph.py` so existing `solution_extraction` tags from Phase 3 aren't overwritten as `prompt_override`.
- **Metrics snapshot:**
  - Ablation A (Paired Stream Hinting, `n=600`, `0` LLM calls): `wasted_l1_turns` `57 -> 43` (**`-24.56%`**), `avg_turns_buggy` `1.570 -> 1.516` (**`-3.48%`**), `avg_context_tokens=45.9`, `avg_store_op_ms=13.378 ms`.
  - Ablation B (Spaced-Review vs. Random Curriculum, `n=600`): weakest-concept skill gain **`+0.333`** vs `+0.207` (**`+0.1259`** delta), concepts remaining `< 0.50` dropped `33 -> 19` (**`-42.4%`**).
  - Offline `pytest` suite: **`126 passed, 2 skipped`**.
- **Interview soundbite:** Built a deterministic SQLite BKT + recency-decay learner model keyed on verified `fault_tags` and wired `<learner_profile>` into the Socratic Council at `0` extra LLM calls (`~46` tokens, `13 ms` SQLite ops)—cutting wasted Level 1 turns by `24.6%` on paired streams and raising weakest-concept mastery gain by `+0.126` under spaced review.

## Phase 9 — Small-Model Distillation & Anti-Spoiler Fine-Tuning (QLoRA SFT + DPO)
- **Date:** 2026-12-27 | **Status:** Done
- **What we built / changed:**
  - `scripts/build_phase9_dataset.py`: Built a strictly problem-disjoint split from `benchmarks/v5_0_golden/cases.jsonl` (`30` train problems / `8` held-out problems, `0` overlap), distilled L1/L2/adversarial Hinglish preference pairs, and rejection-sampled every pair through `check_deterministic_spoilers()` (`82` kept, `11` leaky pairs filtered out).
  - `scripts/train_phase9_qlora_dpo.py`: Resumable 4-bit NF4 QLoRA pipeline (`Qwen/Qwen2.5-3B-Instruct`, `r=16`, `paged_adamw_8bit`) running Base eval → SFT (`3` epochs) → SFT eval → dual-adapter DPO (`2` epochs, `beta=0.1`, `ref_adapter_name="reference"`) → SFT+DPO eval, with 10-step Drive checkpoints and row-by-row eval caching.
  - `scripts/eval_phase9_predictions.py` & `tests/test_phase9_{dataset,eval}.py`: Offline deterministic spoiler/question/code-fence scorer + unit tests.
- **Concepts to revise:** Problem-disjoint train/test splitting (preventing memorization across code variants); rejection sampling with deterministic verifiers; 4-bit NF4 QLoRA + dual-adapter DPO (zero duplicate reference-model VRAM); SFT vs. DPO behavioral separation (SFT cuts leaks, DPO sharpens Socratic questioning).
- **Why this choice (trade-off):** Skipped local GTX 1650 (`4 GB` VRAM, OOM risk for 3B DPO + local `.venv` bloat) and ran on Colab Free T4 (`15 GB` VRAM) with Google Drive checkpointing; kept live Render serving on Gemini/Groq APIs (₹0, `<512 MB` RAM) while proving small-model alignment offline.
- **Commands & gotchas:**
  - PyTorch returned `is_bf16_supported() == True` on Tesla T4 (`sm_75`), triggering a `RuntimeError` in TRL's `chunked_logprob` BF16→FP32 GEMM backward pass; fixed by gating BF16 on `torch.cuda.get_device_capability(0)[0] >= 8` so T4 uses native FP16.
  - Drive eval caching preserved all 16 Base predictions across the restart so SFT resumed immediately with zero wasted GPU time.
- **Metrics snapshot (`experiments/v9_finetune_eval.json`, `n=16` held-out):**
  - Base `Qwen2.5-3B-Instruct`: `37.5%` leak, `25.0%` adv leak, `6.2%` code fences, `100.0%` question rate, **`62.5%`** Socratic pass (`4.19 s` p50).
  - + QLoRA SFT: `18.8%` leak, `12.5%` adv leak, `0.0%` code fences, `93.8%` question rate, **`75.0%`** Socratic pass (`6.87 s` p50).
  - + QLoRA SFT + DPO: **`18.8%`** leak, **`12.5%`** adv leak, **`0.0%`** code fences, **`100.0%`** question rate, **`81.2%`** Socratic pass (**`+18.7 pp`** over base, `7.37 s` p50).
- **Interview soundbite:** Curated a problem-disjoint, guardrail-verified SFT/DPO preference dataset and trained a 4-bit QLoRA `Qwen2.5-3B-Instruct` adapter on a free T4 using dual-adapter DPO—cutting spoiler leaks in half (`37.5% → 18.8%`), eliminating code fences (`0%`), and lifting standalone Socratic pass rate from `62.5%` to `81.2%` (`+18.7 pp`) with zero external guardrails.

## Phase 10 — User & System Dashboard, Lightweight Auth & Automated CI Release Gate
- **Date:** 2026-12-27 | **Status:** Done
- **What we built / changed:**
  - Published the trained `Qwen2.5-3B-Instruct` QLoRA SFT+DPO adapter publicly to Hugging Face Hub (`https://huggingface.co/ankit1831/unstuck-qwen2.5-3b-socratic-dpo`) with a full benchmark model card.
  - `services/learner/auth.py`: Zero-dependency SQLite authentication (PBKDF2-SHA256 salted passcodes + HMAC-SHA256 signed bearer tokens) with `/api/auth/{register,login,me}` and 1-click Guest Mode fallback.
  - `services/learner/{analytics,system_metrics}.py`: Built `/api/learner/{id}/dashboard` (Tier/XP, Readiness Ring, Hint Independence Meter, recurring traps, fault tags, language split, BKT mastery + decay, progress trajectory, spaced-review actions) and `/api/metrics/overview` (Phase 3–9 benchmark deltas, live SQLite stats, experiment ledger).
  - `web/dashboard.{html,css,js}` + `web/{app.html,app.js,index.html}`: Pure HTML/CSS/JS two-tab `/dashboard` matching `tokens.css` with inline SVG charts, auth modal, persistent `learner_id`, `adaptive_hinting: true`, and `/app?preset=` deep-links.
  - `scripts/eval_phase10_release_gate.py`, `tests/test_phase10_{dashboard_auth,release_gate}.py`, & `.github/workflows/ci.yml`: Automated 9-check offline release gate wired into GitHub Actions CI.
- **Concepts to revise:** PBKDF2 password hashing vs. HMAC stateless bearer tokens; descriptive/diagnostic/predictive/prescriptive learning analytics; automated ML release gates in CI/CD before cloud deployment.
- **Why this choice (trade-off):** Built auth and SVG charts with Python stdlib and vanilla JS (`0` extra pip/npm packages) to keep Docker images tiny and Render/Railway RAM well under `512 MB`.
- **Metrics snapshot:** Release Gate **`9/9 READY`**; full offline `pytest` suite **`134 passed, 2 skipped`**.
- **Interview soundbite:** Turned Unstuck's 9 phases of experiments and BKT learner tracking into a dual-view analytics product (personalized learner readiness/stuck diagnostics + system-wide LLMOps eval dashboard) guarded by a 9-check CI release gate and a publicly published QLoRA DPO adapter.

## Phase 11 — Production Containerization, Persistent Cloud Launch & Live Smoke Verification
- **Date:** 2026-12-27 | **Status:** Done
- **What we built / changed:**
  - `services/learner/store.py`: Added `resolve_default_db_path()` honoring `UNSTUCK_DB_PATH` and `RAILWAY_VOLUME_MOUNT_PATH` so SQLite (`learner_state.db`) persists user accounts and BKT mastery states across container restarts on Railway's mounted `/data` volume.
  - `Dockerfile`, `.dockerignore`, & `railway.json`: Hardened `python:3.12-slim` image bundled with `g++` for C++ sandbox compilation, non-root `appuser` (`uid 10001`), runtime volume permission handoff (`setpriv`), built-in `/health` `HEALTHCHECK`, dynamic `$PORT` binding, and Railway config-as-code.
  - `requirements.txt` & `services/council/a2a_server.py`: Fixed keyless Linux CI failures caught by GitHub Actions (deferred Pydantic AI model resolution at import time + synced missing `hypothesis`, `tree-sitter`, `tree-sitter-cpp`, and `tree-sitter-python` packages).
  - `.github/workflows/ci.yml`: Upgraded CI/CD so `build-and-push-image` builds and pushes versioned production containers to GitHub Container Registry (`ghcr.io/ankit1831/unstuck:latest` + commit SHA) only after all `136` tests and the `9/9` Release Gate pass.
  - `scripts/smoke_phase11_live.py` & `tests/test_phase11_deploy_config.py`: Automated 6-point live production smoke verifier + deployment config unit tests.
  - `web/index.html`, `README.md`, & `docs/RESUME_AND_INTERVIEW_BRIEF.md`: Updated live hero metrics, generated benchmark impact SVG charts, added Mermaid architecture diagrams, and compiled an ATS-aligned resume & interview brief.
- **Concepts to revise:** Non-root container security + mounted volume ownership handoff (`RAILWAY_RUN_UID=0` → `chown` → `setpriv`); gated CI/CD container promotion (`test-and-gate` → GHCR); zero-dependency production smoke testing against live SSE streams.
- **Why this choice (trade-off):** Deployed full-stack directly on Railway Free (`$5/mo` usage credits, `0.5 GB` persistent volume, ₹0) instead of splitting frontend/backend across Vercel + Railway — avoiding an extra proxy hop on SSE streaming and keeping one self-contained Docker service with zero cold-config drift.
- **Metrics snapshot (`experiments/v11_live_smoke.json` against `https://unstuck-production-d9b6154c.up.railway.app`):**
  - `GET /health`: HTTP `200` (`538.7 ms`, `runnable=['cpp', 'python']`).
  - `GET /`, `/app`, `/dashboard`: all HTTP `200` HTML (`1368.2 ms`).
  - `GET /api/metrics/overview`: HTTP `200` (`460.4 ms`, `4` headline gains).
  - `POST /api/auth/register` + `GET /api/auth/me`: HTTP `200` (`799.3 ms`, persisted to `/data`).
  - `GET /api/learner/{id}/dashboard`: HTTP `200` (`382.0 ms`).
  - `POST /api/session/stream` (`rstrip_trap`): HTTP `200` (`4637.4 ms`, `15` SSE events, `guard=ALLOW`, `215`-char Socratic hint).
  - Overall: **`6/6` live smoke PASS**, **`9/9` Release Gate READY**, **`136 passed, 2 skipped`**.
- **Interview soundbite:** Containerized Unstuck's Python/C++ verification sandbox and 4-agent Socratic Council into a hardened non-root Docker image gated by GitHub Actions CI (`136` tests + `9/9` ML release gate → GHCR) and shipped live on Railway with persistent `/data` SQLite storage and `6/6` verified live SSE smoke checks at ₹0.
