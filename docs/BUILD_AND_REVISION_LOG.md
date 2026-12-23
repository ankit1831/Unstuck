# Unstuck — Build & Revision Log

## Phase 0.1 — Repo Setup, Runtime Isolation & Core Architectural Locks
- **Date:** 2026-12-21 | **Status:** Done
- **What we built / changed:** Initialized standalone `unstuck` repo on `main` (`https://github.com/ankit1831/unstuck.git`), Python 3.12 `.venv` via `uv` (detached from parent `llm-engineering` workspace), `requirements.txt`, `.gitignore`, and starter folders (`docs`, `experiments`, `benchmarks`, `notebooks`).
- **Concepts to revise:** `uv` upward workspace discovery, Docker cgroup v2 requirement for container resource isolation (needed by self-hosted Piston), and keeping dependency specs lean for Phase 8 Docker/Render builds.
- **Why this choice (trade-off):** Pure HTML5/CSS3/ES6+ JS + Ace Editor 1.45.2 over React/Monaco (zero Node/Vite build step, avoids deprecated AMD script build), Docker Bifrost over Node-based gateways, no Yjs, and `requirements.txt` as the explicit dependency list.
- **Commands & gotchas:** Used `cd /d` for quoted `D:` path; removed `[tool.uv.workspace]` block added by `uv init` in `D:\vit study\Machine Learning\pyproject.toml`. `wsl --update` returned `403` and `winget` timed out (`0x80072ee2`), fixed by installing `wsl.3.0.5.0.x64.msi` directly to reach WSL `3.0.5.0`, kernel `6.18.58.1-1`, Docker `29.6.2`, and `Cgroup Version: 2`.
- **Metrics snapshot:** Baseline pending (`00_baseline.ipynb`).
- **Interview soundbite:** Locked a zero-build frontend, cgroup v2 local execution backend, and isolated Python 3.12 environment upfront so every later layer—from OCR intake to RLVR—benchmarks cleanly without hidden toolchain coupling.

## Phase 0.2 — Local Gateway, Observability & Safety Seam
- **Date:** 2026-12-21 | **Status:** Done
- **What we built / changed:** Added `infra/docker-compose.yml` running Bifrost (`127.0.0.1:8080`) and Arize Phoenix `23.2.0` (`127.0.0.1:6006` / `4317`), configured `.env` with Bifrost and Phoenix keys, built the pass-through `services/safety/base.py` stub (`SafetyDecision`, `SafetyGuard`, `PassThroughSafetyGuard`), and verified one end-to-end OTel trace (`TRACE_OK`) inside the `unstuck` Phoenix project.
- **Concepts to revise:** OpenAI-compatible LLM gateway routing via Virtual Keys, OpenTelemetry `HTTP + protobuf` tracing (`SimpleSpanProcessor` locally vs `BatchSpanProcessor` later), and keeping safety behind an abstract pass-through seam during baseline benchmarking.
- **Why this choice (trade-off):** Loopback bindings (`127.0.0.1`) keep local services off the LAN; `PHOENIX_ENABLE_AUTH=false` avoids API-key friction during local dev; `PassThroughSafetyGuard` keeps the v0 baseline uncontaminated while fixing the interface early.
- **Commands & gotchas:** Phoenix image pull hit one `unexpected EOF` and succeeded on retry. Bifrost required `BIFROST_SETUP_TOKEN` before creating admin auth and a Virtual Key. Phoenix `23.2.0` enables auth by default (`PHOENIX_HOST=::`), overridden via `PHOENIX_ENABLE_AUTH=false` (verified via `docker inspect` and `GET /v1/projects` since the minimal image has no `printenv`). Note: rotate the local Bifrost Virtual Key before sharing logs externally.
- **Verified versions & smoke metrics:** `arize-phoenix-otel 0.17.4`, `openinference-instrumentation-openai 0.1.81`, `openai 3.74.1`, `python-dotenv 1.2.4`. Bifrost `/v1/models` confirmed `gemini` and `groq` (`status: success`, `439 ms`); `gemini/gemini-3.5-flash-lite` returned `"OK"` (`7` tokens, `1902 ms`).
- **Metrics snapshot:** Baseline pending (`00_baseline.ipynb`).
- **Interview soundbite:** Verified the full local control plane—gateway routing, virtual key isolation, pass-through safety boundary, and live OpenTelemetry tracing—before writing a single line of agent logic.

## Phase 0.3 — Benchmark v1.0 Fixtures & v0 Smoke Baseline
- **Date:** 2026-12-21 | **Status:** Done
- **What we built / changed:** Created `benchmarks/v1.0/cases.jsonl` (10 C++ snippets: 6 buggy, 4 correct), built and ran `notebooks/00_baseline.ipynb` (`gemini/gemini-3.5-flash-lite` via Bifrost + `PassThroughSafetyGuard` + Phoenix tracing), saved per-case outputs in `experiments/v0_baseline_results.json`, and logged the first clean row in `experiments/metrics_ledger.csv`.
- **Concepts to revise:** Baseline-first evaluation, why small textbook benchmarks saturate quickly (`10/10` leaves no room to measure real gains), why gateway `message.content` can return a `list` of blocks rather than a `str`, and why failed calls should not silently enter metric denominators.
- **Why this choice (trade-off):** Started with a 10-case smoke baseline to prove the entire measurement loop (data → safety seam → gateway → traces → CSV ledger) without exhausting free-tier quota; latency (`~6.2 s` median) and textbook simplicity set up why harder edge cases and local verification matter later.
- **Commands & gotchas:** First run hit (1) a missing trailing newline in `experiments/metrics_ledger.csv` that glued `notes` to the timestamp, and (2) `AttributeError: 'list' object has no attribute 'strip'` on `correct_twosum_04` because `message.content` arrived as a `list`. Fixed with a trailing newline reset and an `extract_text()` helper supporting `None`, `str`, and `list` blocks; reran cleanly (`parse_errors=0`, `call_errors=0`).
- **Metrics snapshot:** `v0_baseline_gemini-3.5-flash-lite` (`n=10`): `bug_catch_rate=1.0000` (6/6), `false_rejection_rate=0.0000` (0/4), `p50_latency_ms=6151.8`, `p95_latency_ms=7272.2`, `cache_hit_rate=0.0`, `cloud_calls_per_session=1.0`.
- **Interview soundbite:** Caught both a gateway content-shape mismatch (`list` vs `str`) and a silent denominator flaw (`call_errors=1` treated as non-rejected) during the v0 baseline before trusting any downstream numbers.




## Phase 0.4 — Migrated to Pydantic AI + Logfire
- **Date:** 2026-12-23 | **Status:** Done
- **What changed:** Installed `pydantic-ai-slim[google,groq,logfire]` (`2.84.0`) and `logfire` (`6.3.0`) in `.venv`, connected Logfire (`unstuck` US project, `LOGFIRE_TOKEN` write-only key), reran the 10-case benchmark directly against Gemini and Groq using typed `Verdict` output (`output_type=Verdict`), and verified automatic failover with `ModelFallback`.
- **Why (trade-off):** Removed the need to host always-on Docker containers (Bifrost + Phoenix) on free cloud tiers later; Logfire Personal gives 10M spans/logs/metrics/mo free (30-day retention, no card). Kept `infra/` and Docker volumes untouched as backup for now.
- **Key terms to remember:**
  - **Structured output (`output_type=Verdict`):** Pydantic schema validation replaces brittle manual text parsing (`str` vs `list`).
  - **`ModelFallback` capability:** Automatically routes to backup models on `ModelAPIError`, `ContentFilterError`, or `OutputTokenLimitExceeded`; tracks who answered via `result.response.model_name` and `failed_attempts`.
  - **RPM / TPM throttling:** Groq free tier caps `openai/gpt-oss-20b` at 10 RPM / 8K TPM; double chat calls (output-tool retries) triggered SDK backoff delays (`~6–15 s`).
- **Metrics snapshot (`n=10`, all `1.0000` catch / `0.0000` false_rej / `0` errors):**
  - `v0_baseline_gemini-3.5-flash-lite` (Bifrost): `p50=6151.8 ms`, `p95=7272.2 ms`
  - `v0_pydantic_gemini-3.5-flash-lite` (Direct): `p50=1063.3 ms`, `p95=4804.5 ms` (~5.8× faster median)
  - `v0_pydantic_gpt-oss-20b` (Direct): `p50=1453.7 ms`, `p95=11793.8 ms` (15 calls in ~35 s from retries/rate limits)


  ## Phase 0.4 — Migrated to Pydantic AI + Logfire
- **Date:** 2026-12-23 | **Status:** Done
- **What changed:** Installed `pydantic-ai-slim[google,groq,logfire]` (`2.84.0`) and `logfire` (`6.3.0`) in `.venv`, connected Logfire (`unstuck` US project, `LOGFIRE_TOKEN` write-only key), reran `v1.0` (`n=10`) directly against Gemini and Groq using typed `Verdict` output (`output_type=Verdict`), and verified `ModelFallback`.
- **Metrics snapshot (`n=10`, all `1.0000` catch / `0.0000` false_rej / `0` errors):**
  - `v0_baseline_gemini-3.5-flash-lite` (Bifrost): `p50=6151.8 ms`, `p95=7272.2 ms`
  - `v0_pydantic_gemini-3.5-flash-lite` (Direct): `p50=1063.3 ms`, `p95=4804.5 ms` (~5.8× faster median)
  - `v0_pydantic_gpt-oss-20b` (Direct): `p50=1453.7 ms`, `p95=11793.8 ms`

## Phase 1.0 — Sandbox + 7-Model Fallback + Pydantic Evals + `v1.1` Benchmark
- **Date:** 2026-12-23 | **Status:** In Progress
- **What changed:**
  - Wired OnlineCompiler.io REST runner (`g++-15-cpp20`, `python-3.14`); smoke test caught `bs_overflow_01` via exit code `124` (`5.0164 s` timeout) and ran Python (`144` in `0.0364 s`).
  - Configured 7-model interleaved `ModelFallback` chain (Google ↔ Groq) and installed `pydantic-evals[logfire]`.
  - `phase1_v1_0_fallback_chain` (`n=10`): `10/10` (`100.0%`), `avg=2.9 s`, `1.10 req/case` (`gemini-3.5-flash-lite`: 9, `openai/gpt-oss-20b`: 1 live fallback on `vec_underflow_03`).
  - Created `benchmarks/v1.1/cases.jsonl` (16 harder mixed C++ + Python cases with `stdin` + `expected` for execution-verified evals).