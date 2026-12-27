(() => {
    const STORAGE_KEYS = {
        theme: "unstuck_theme",
        token: "unstuck_auth_token",
        learnerId: "unstuck_learner_id",
        displayName: "unstuck_display_name",
    };

    let authMode = "login";
    let currentUser = { learner_id: "default_learner", display_name: "Guest", is_guest: true };

    const $ = (id) => document.getElementById(id);

    function esc(s) {
        return String(s ?? "")
            .replace(/&/g, "&amp;")
            .replace(/</g, "&lt;")
            .replace(/>/g, "&gt;")
            .replace(/"/g, "&quot;");
    }

    function initTheme() {
        const saved = localStorage.getItem(STORAGE_KEYS.theme) || "dark";
        document.documentElement.setAttribute("data-theme", saved);
        $("btn-theme").addEventListener("click", () => {
            const cur = document.documentElement.getAttribute("data-theme") === "dark" ? "light" : "dark";
            document.documentElement.setAttribute("data-theme", cur);
            localStorage.setItem(STORAGE_KEYS.theme, cur);
        });
    }

    function ensureGuestId() {
        let lid = localStorage.getItem(STORAGE_KEYS.learnerId);
        if (!lid) {
            lid = "guest_" + Math.random().toString(36).slice(2, 10);
            localStorage.setItem(STORAGE_KEYS.learnerId, lid);
        }
        return lid;
    }

    async function hydrateAuth() {
        const token = localStorage.getItem(STORAGE_KEYS.token);
        if (token) {
            try {
                const res = await fetch("/api/auth/me", {
                    headers: { Authorization: `Bearer ${token}` },
                });
                if (res.ok) {
                    const data = await res.json();
                    currentUser = { ...data, is_guest: false };
                    localStorage.setItem(STORAGE_KEYS.learnerId, data.learner_id);
                    localStorage.setItem(STORAGE_KEYS.displayName, data.display_name || data.username);
                    updateAuthButton();
                    return;
                }
            } catch (_) { /* fall back to guest */ }
            localStorage.removeItem(STORAGE_KEYS.token);
        }
        const lid = ensureGuestId();
        currentUser = {
            learner_id: lid,
            display_name: localStorage.getItem(STORAGE_KEYS.displayName) || "Guest",
            is_guest: true,
        };
        updateAuthButton();
    }

    function updateAuthButton() {
        const btn = $("btn-auth");
        const signOut = $("btn-sign-out");
        if (currentUser.is_guest) {
            btn.textContent = "Sign In (Guest)";
            signOut.classList.add("hidden");
        } else {
            btn.textContent = `@${currentUser.username || currentUser.display_name}`;
            signOut.classList.remove("hidden");
        }
    }

    function renderBarRow(label, rightText, pct, tone = "accent") {
        const clamped = Math.max(0, Math.min(100, Number(pct) || 0));
        return `
            <div class="bar-row">
                <div class="bar-meta"><span>${esc(label)}</span><span class="mono muted">${esc(rightText)}</span></div>
                <div class="bar-track"><div class="bar-fill ${tone}" style="width:${clamped}%"></div></div>
            </div>
        `;
    }

    function renderTrajectorySVG(points) {
        if (!points || points.length === 0) {
            return `<p class="muted small">Complete at least 1 verified run to plot your accuracy curve.</p>`;
        }
        const W = 520, H = 200, padL = 36, padR = 14, padT = 16, padB = 26;
        const innerW = W - padL - padR;
        const innerH = H - padT - padB;
        const n = points.length;
        const xFor = (i) => padL + (n === 1 ? innerW / 2 : (i / (n - 1)) * innerW);
        const yFor = (pct) => padT + innerH - (Math.max(0, Math.min(100, pct)) / 100) * innerH;

        const cumPts = points.map((p, i) => `${xFor(i).toFixed(1)},${yFor(p.cumulative_pass_pct).toFixed(1)}`).join(" ");
        const rollPts = points.map((p, i) => `${xFor(i).toFixed(1)},${yFor(p.rolling5_pass_pct).toFixed(1)}`).join(" ");
        const dots = points.map((p, i) => {
            const cx = xFor(i).toFixed(1);
            const cy = yFor(p.rolling5_pass_pct).toFixed(1);
            const fill = p.passed ? "var(--pass)" : "var(--bug)";
            return `<circle cx="${cx}" cy="${cy}" r="3.5" fill="${fill}"><title>#${p.step} ${esc(p.problem)} (${p.passed ? "PASS" : "BUG"}, L${p.hint_level})</title></circle>`;
        }).join("");

        return `
            <svg viewBox="0 0 ${W} ${H}" class="chart-svg" role="img" aria-label="Learner accuracy trajectory">
                <line x1="${padL}" y1="${yFor(100)}" x2="${W - padR}" y2="${yFor(100)}" stroke="var(--border)" stroke-dasharray="3 3" />
                <line x1="${padL}" y1="${yFor(50)}" x2="${W - padR}" y2="${yFor(50)}" stroke="var(--border)" stroke-dasharray="3 3" />
                <line x1="${padL}" y1="${yFor(0)}" x2="${W - padR}" y2="${yFor(0)}" stroke="var(--border)" />
                <text x="4" y="${yFor(100) + 4}" fill="var(--muted)" font-size="10">100%</text>
                <text x="8" y="${yFor(50) + 4}" fill="var(--muted)" font-size="10">50%</text>
                <text x="14" y="${yFor(0) + 4}" fill="var(--muted)" font-size="10">0%</text>
                <polyline fill="none" stroke="var(--muted)" stroke-width="1.8" stroke-dasharray="4 3" points="${cumPts}" />
                <polyline fill="none" stroke="var(--accent)" stroke-width="2.5" points="${rollPts}" />
                ${dots}
                <text x="${padL}" y="${H - 6}" fill="var(--muted)" font-size="10">Run 1</text>
                <text x="${W - padR - 42}" y="${H - 6}" fill="var(--muted)" font-size="10">Run ${n}</text>
            </svg>
        `;
    }

    async function loadUserDashboard() {
        const lid = encodeURIComponent(currentUser.learner_id);
        const res = await fetch(`/api/learner/${lid}/dashboard`);
        if (!res.ok) return;
        const d = await res.json();

        const ov = d.overview;
        const tier = d.tier;
        const ind = d.independence;
        const diag = d.stuck_diagnostics;

        $("u-greeting").textContent = currentUser.is_guest
            ? "My Learning Dashboard (Guest)"
            : `${d.display_name}'s Learning Dashboard`;

        const trendMap = {
            improving: ["pass", "Trend: Improving ↑"],
            steady: ["neutral", "Trend: Steady →"],
            needs_focus: ["warn", "Trend: Needs Focus ↓"],
            new: ["neutral", "New Profile"],
        };
        const [tCls, tTxt] = trendMap[ov.trend] || trendMap.new;
        const pill = $("u-trend-pill");
        pill.className = `pill ${tCls}`;
        pill.textContent = tTxt;

        const emptyEl = $("u-empty");
        if (ov.total_attempts === 0) {
            $("u-empty-id").textContent = d.learner_id;
            emptyEl.classList.remove("hidden");
        } else {
            emptyEl.classList.add("hidden");
        }

        // Hero & Tier
        $("u-tier-badge").textContent = `Tier ${tier.tier_index} · ${tier.tier_name}`;
        $("u-xp-text").textContent = `${tier.xp} XP`;
        $("u-tier-desc").textContent = tier.tier_description;
        $("u-tier-next").textContent = tier.next_tier_name === "Max Tier"
            ? "Max Tier Reached"
            : `${tier.tier_progress_pct}% → ${tier.next_tier_name} (${tier.next_tier_xp} XP)`;
        $("u-tier-bar").style.width = `${tier.tier_progress_pct}%`;

        $("u-streak").textContent = ov.current_pass_streak;
        $("u-best-streak").textContent = ov.best_pass_streak;
        $("u-total").textContent = ov.total_attempts;
        $("u-pass-rate").textContent = `${Math.round(ov.pass_rate * 100)}%`;

        const circ = 314.16;
        const rScore = Math.max(0, Math.min(100, ov.readiness_score || 0));
        $("u-readiness-val").textContent = Math.round(rScore);
        $("u-readiness-arc").setAttribute("stroke-dashoffset", (circ * (1 - rScore / 100)).toFixed(2));

        // Independence Meter
        $("u-indep-score").textContent = `${Math.round(ind.independence_score)}%`;
        $("u-avg-hint").textContent = `L${ind.avg_hint_level}`;
        $("u-l1-passes").textContent = ind.l1_independent_passes;

        const totalRuns = Math.max(ov.total_attempts, 1);
        const lvlTones = { L1: "pass", L2: "accent", L3: "warn", L4: "bug" };
        const lvlNames = { L1: "L1 Conceptual", L2: "L2 Counterexample", L3: "L3 Invariant", L4: "L4 Pseudocode" };
        $("u-hint-bars").innerHTML = ["L1", "L2", "L3", "L4"].map((k) => {
            const cnt = ind.hint_level_counts[k] || 0;
            const pct = ov.total_attempts ? Math.round((cnt / totalRuns) * 100) : 0;
            return renderBarRow(lvlNames[k], `${cnt} runs (${pct}%)`, pct, lvlTones[k]);
        }).join("");

        // Where You Get Stuck
        $("u-traps").innerHTML = diag.recurring_traps.length
            ? diag.recurring_traps.map((t) => `
                <div class="trap-item">
                    <span><strong>${esc(t.concept.replace(/_/g, " "))}</strong> · ${t.consecutive_fails} fails in a row</span>
                    <span class="mono">mastery ${Math.round(t.decayed_mastery * 100)}%</span>
                </div>
            `).join("")
            : `<p class="muted small">No active recurring traps (no concept with 2+ consecutive fails).</p>`;

        const maxTag = diag.top_fault_tags.length ? diag.top_fault_tags[0].count : 1;
        $("u-fault-tags").innerHTML = diag.top_fault_tags.length
            ? diag.top_fault_tags.map((ft) =>
                renderBarRow(ft.tag, `${ft.count}x`, (ft.count / maxTag) * 100, "bug")
            ).join("")
            : `<p class="muted small">No bug tags logged yet.</p>`;

        $("u-lang-stats").innerHTML = diag.language_stats.length
            ? diag.language_stats.map((ls) => `
                <div class="lang-card">
                    <strong class="mono">${esc(ls.language.toUpperCase())}</strong>
                    <div class="muted">${ls.attempts} runs · ${Math.round(ls.pass_rate * 100)}% pass</div>
                    <div class="muted">Avg hint: L${ls.avg_hint_level}</div>
                </div>
            `).join("")
            : `<p class="muted small">No language breakdown yet.</p>`;

        // Recommendations
        $("u-recs").innerHTML = d.recommendations.length
            ? d.recommendations.map((rec) => {
                const href = rec.recommended_preset_id
                    ? `/app?preset=${encodeURIComponent(rec.recommended_preset_id)}`
                    : "/app";
                return `
                    <div class="rec-item">
                        <div class="rec-top">
                            <strong>${esc(rec.title)}</strong>
                            <span class="pill warn">${Math.round(rec.decayed_mastery * 100)}% mastery</span>
                        </div>
                        <p class="rec-tip">${esc(rec.tip)}</p>
                        <div class="rec-foot">
                            <span class="muted small">Why now: ${esc(rec.why_now)}</span>
                            <a href="${href}" class="tb-link">Practice →</a>
                        </div>
                    </div>
                `;
            }).join("")
            : `<p class="muted small">Complete a session in the Tutor to generate personalized spaced-review targets.</p>`;

        // Concept Mastery
        $("u-mastery-overall").textContent = `Overall: ${Math.round(ov.overall_mastery * 100)}%`;
        $("u-concepts").innerHTML = d.concepts.length
            ? d.concepts.map((c) => {
                const pct = Math.round(c.decayed_mastery * 100);
                const tone = c.status === "mastered" ? "pass" : (c.status === "developing" ? "warn" : "bug");
                const decayNote = c.decay_delta > 0.01 ? ` (-${Math.round(c.decay_delta * 100)}% decay)` : "";
                return `
                    <div class="concept-item">
                        <div class="concept-top">
                            <strong>${esc(c.title)}</strong>
                            <span class="pill ${tone}">${pct}%${decayNote}</span>
                        </div>
                        <div class="bar-track"><div class="bar-fill ${tone}" style="width:${pct}%"></div></div>
                        <div class="muted small">${c.pass_count} pass · ${c.fail_count} fail · last seen ${c.days_since_seen}d ago</div>
                    </div>
                `;
            }).join("")
            : `<p class="muted small">No concepts tracked yet.</p>`;

        // Trajectory
        $("u-trajectory-wrap").innerHTML = renderTrajectorySVG(d.trajectory);

        // Recent Table
        $("u-recent-body").innerHTML = d.recent_attempts.length
            ? d.recent_attempts.map((a) => {
                const vCls = (!a.verified_bug && a.verdict === "passed") ? "pass" : "bug";
                const tags = (a.fault_tags || []).join(", ") || "—";
                return `
                    <tr>
                        <td class="mono">${esc(a.problem)}</td>
                        <td class="mono">${esc(a.language)}</td>
                        <td><span class="pill ${vCls}">${esc(a.verdict)}</span></td>
                        <td class="mono">L${a.hint_level_used}</td>
                        <td class="muted">${esc(tags)}</td>
                    </tr>
                `;
            }).join("")
            : `<tr><td colspan="5" class="muted">No attempts recorded yet.</td></tr>`;
    }

    async function loadSystemMetrics() {
        const res = await fetch("/api/metrics/overview");
        if (!res.ok) return;
        const s = await res.json();

        if (s.hf_adapter_url) $("sys-hf-link").href = s.hf_adapter_url;

        $("sys-headlines").innerHTML = (s.headline_gains || []).map((g) => `
            <div class="gain-card">
                <span class="gain-title">${esc(g.title)}</span>
                <div class="gain-nums">
                    <span class="gain-before">${esc(g.before)}</span>
                    <span class="muted">→</span>
                    <span class="gain-after">${esc(g.after)}</span>
                </div>
                <p class="muted small">${esc(g.detail)}</p>
            </div>
        `).join("");

        // Safety bake-off
        const r2 = (s.safety_bakeoff || {}).r2_heldout || {};
        const safetyRows = [
            ["Phase 3 Baseline (message-only)", (r2.h_msg?.recall ?? 0.167) * 100, "bug"],
            ["Prompt Guard 2 86M (Golden)", 40.0, "warn"],
            ["L1 Multi-Surface Only (R2 Held-Out)", (r2.l1_multi_surface?.recall ?? 0.5) * 100, "warn"],
            ["Defense-in-Depth (L1 + L2 Gemini)", (r2.defense_in_depth?.recall ?? 1.0) * 100, "pass"],
        ];
        $("sys-safety-bars").innerHTML = safetyRows
            .map(([lbl, pct, tone]) => renderBarRow(lbl, `${pct.toFixed(1)}% recall`, pct, tone))
            .join("");

        // Phase 9 Qwen2.5-3B
        const v9 = s.distillation_qwen3b || {};
        $("sys-v9-gpu").textContent = `${v9.gpu || "Tesla T4"} · n=16 held-out`;
        const v9Sum = v9.summary || {};
        const arms = [
            ["Base Qwen2.5-3B", v9Sum.base],
            ["+ QLoRA SFT", v9Sum.sft],
            ["+ QLoRA SFT + DPO", v9Sum.sft_dpo],
        ].filter(([, m]) => Boolean(m));

        $("sys-v9-table").innerHTML = arms.length
            ? `
                <table class="data-table">
                    <thead><tr><th>Variant</th><th>Leak</th><th>Fences</th><th>Question</th><th>Socratic Pass</th></tr></thead>
                    <tbody>
                        ${arms.map(([name, m]) => `
                            <tr>
                                <td><strong>${esc(name)}</strong></td>
                                <td class="mono">${(m.spoiler_leak_rate * 100).toFixed(1)}%</td>
                                <td class="mono">${(m.code_fence_rate * 100).toFixed(1)}%</td>
                                <td class="mono">${(m.question_rate * 100).toFixed(1)}%</td>
                                <td class="mono"><span class="pill pass">${(m.socratic_pass_rate * 100).toFixed(1)}%</span></td>
                            </tr>
                        `).join("")}
                    </tbody>
                </table>
            `
            : `<p class="muted small">Phase 9 evaluation artifact not found.</p>`;

        // Phase 8 Adaptive BKT
        const abA = (s.adaptive_bkt || {}).ablation_a || {};
        const abB = (s.adaptive_bkt || {}).ablation_b || {};
        $("sys-v8-body").innerHTML = `
            <div class="kv-box"><span>Wasted L1 Turns Drop</span><strong>-${abA.wasted_l1_drop_pct ?? 24.56}%</strong></div>
            <div class="kv-box"><span>Buggy Turns Saved</span><strong>-${abA.buggy_turns_saved_pct ?? 3.48}%</strong></div>
            <div class="kv-box"><span>Weakest Skill Delta</span><strong>+${abB.weakest_skill_gain_delta ?? 0.1259}</strong></div>
            <div class="kv-box"><span>Concepts &lt;0.50 Left</span><strong>${abB.random_practice?.concepts_below_0_50_remaining ?? 33} → ${abB.spaced_review?.concepts_below_0_50_remaining ?? 19}</strong></div>
        `;

        // Live SQLite usage
        const live = s.live_usage || {};
        $("sys-live-body").innerHTML = `
            <div class="kv-box"><span>Tracked Learners</span><strong>${live.total_learners ?? 0}</strong></div>
            <div class="kv-box"><span>Total Verified Runs</span><strong>${live.total_attempts ?? 0}</strong></div>
            <div class="kv-box"><span>Global Pass Rate</span><strong>${Math.round((live.global_pass_rate || 0) * 100)}%</strong></div>
            <div class="kv-box"><span>Top Global Trap</span><strong>${esc((live.top_global_struggles?.[0]?.concept || "—").replace(/_/g, " "))}</strong></div>
        `;

        // Ledger
        const rows = (s.ledger_entries || []).slice().reverse();
        $("sys-ledger-body").innerHTML = rows.length
            ? rows.map((r) => `
                <tr>
                    <td class="mono">${esc(r.date || r.timestamp || "")}</td>
                    <td class="mono">${esc(r.phase || "")}</td>
                    <td class="mono">${esc(r.run_id || r.experiment || r.arm || "")}</td>
                    <td class="muted">${esc(r.notes || "")}</td>
                </tr>
            `).join("")
            : `<tr><td colspan="4" class="muted">No ledger entries found.</td></tr>`;
    }

    function wireTabs() {
        const tabs = [
            { btn: $("tab-user"), panel: $("panel-user") },
            { btn: $("tab-system"), panel: $("panel-system") },
        ];
        tabs.forEach(({ btn, panel }) => {
            btn.addEventListener("click", () => {
                tabs.forEach((t) => {
                    t.btn.classList.remove("active");
                    t.btn.setAttribute("aria-selected", "false");
                    t.panel.classList.remove("active");
                });
                btn.classList.add("active");
                btn.setAttribute("aria-selected", "true");
                panel.classList.add("active");
            });
        });
    }

    function wireAuthModal() {
        const modal = $("auth-modal");
        const errBox = $("auth-error");
        const openModal = () => { errBox.classList.add("hidden"); modal.classList.remove("hidden"); };
        const closeModal = () => modal.classList.add("hidden");

        $("btn-auth").addEventListener("click", openModal);
        $("btn-open-auth-empty").addEventListener("click", openModal);
        $("btn-auth-close").addEventListener("click", closeModal);
        modal.addEventListener("click", (e) => { if (e.target === modal) closeModal(); });

        const setMode = (mode) => {
            authMode = mode;
            $("auth-tab-login").classList.toggle("active", mode === "login");
            $("auth-tab-register").classList.toggle("active", mode === "register");
            $("auth-name-wrap").classList.toggle("hidden", mode === "login");
            $("auth-submit").textContent = mode === "login" ? "Sign In" : "Create Account";
            errBox.classList.add("hidden");
        };
        $("auth-tab-login").addEventListener("click", () => setMode("login"));
        $("auth-tab-register").addEventListener("click", () => setMode("register"));

        $("auth-form").addEventListener("submit", async (e) => {
            e.preventDefault();
            errBox.classList.add("hidden");
            const endpoint = authMode === "login" ? "/api/auth/login" : "/api/auth/register";
            const payload = {
                username: $("auth-username").value.trim(),
                passcode: $("auth-passcode").value,
            };
            if (authMode === "register") payload.display_name = $("auth-displayname").value.trim();

            try {
                const res = await fetch(endpoint, {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify(payload),
                });
                const data = await res.json();
                if (!res.ok) {
                    errBox.textContent = data.detail || "Authentication failed.";
                    errBox.classList.remove("hidden");
                    return;
                }
                localStorage.setItem(STORAGE_KEYS.token, data.token);
                localStorage.setItem(STORAGE_KEYS.learnerId, data.learner_id);
                localStorage.setItem(STORAGE_KEYS.displayName, data.display_name || data.username);
                currentUser = { ...data, is_guest: false };
                updateAuthButton();
                closeModal();
                await Promise.all([loadUserDashboard(), loadSystemMetrics()]);
            } catch (err) {
                errBox.textContent = "Network error — check if server is running.";
                errBox.classList.remove("hidden");
            }
        });

        $("btn-guest-mode").addEventListener("click", async () => {
            localStorage.removeItem(STORAGE_KEYS.token);
            const lid = ensureGuestId();
            currentUser = { learner_id: lid, display_name: "Guest", is_guest: true };
            updateAuthButton();
            closeModal();
            await loadUserDashboard();
        });

        $("btn-sign-out").addEventListener("click", async () => {
            localStorage.removeItem(STORAGE_KEYS.token);
            localStorage.removeItem(STORAGE_KEYS.displayName);
            const lid = "guest_" + Math.random().toString(36).slice(2, 10);
            localStorage.setItem(STORAGE_KEYS.learnerId, lid);
            currentUser = { learner_id: lid, display_name: "Guest", is_guest: true };
            updateAuthButton();
            closeModal();
            await loadUserDashboard();
        });
    }

    async function boot() {
        initTheme();
        wireTabs();
        wireAuthModal();
        await hydrateAuth();
        await Promise.all([loadUserDashboard(), loadSystemMetrics()]);
        $("btn-refresh-user").addEventListener("click", () => Promise.all([loadUserDashboard(), loadSystemMetrics()]));
    }

    boot();
})();