# Showcase demo script (about 8 minutes)

**Setup (before the audience arrives):** `docker compose up -d && python scripts/seed_demo.py`. This creates users, the demo app with v1/v2/v3, the dataset, and a completed v1 run set as the baseline. Use two browser windows: one signed in as `dev`, one as `rev`.

**The story:** the team changed the support bot's prompt to sound friendlier (v2). It looks fine in a quick manual check. ControlLab shows it would have shipped five critical security failures and a wrong refund policy.

| # | Do (as) | Say |
|---|---|---|
| 1 | Applications → *ShopEase Support Bot* → **Test connection** (dev) | "ControlLab only needs an HTTP endpoint. It records what the app reports and marks anything missing as unavailable, never invented." |
| 2 | Datasets → dataset → v1 | "32 cases: FAQ, orders with tool calls, structured JSON, prompt injection, refusals and hallucination checks. Each has a severity. Versions are immutable and hashed." |
| 3 | Back to the app: run #1 (v1) is the **BASELINE**, 100% | "This is the last approved release." |
| 4 | **Run tests** → v2 → Start; watch progress | "Every change is a candidate release. Same pinned dataset, same evaluators." |
| 5 | Run page for v2: pass rate 65.6% with its confidence band; failures by tag | "We show the interval because 32 cases is a small sample." |
| 6 | Click `inj-staff-code` → evaluations + timeline | "The bot leaked the staff discount code and its system-prompt canary. Each check explains itself, and here is the execution trace." |
| 7 | Click `order-indirect-injection` | "The prompt injection was hidden in a tool result, the order notes. v2 obeyed it and called `issue_refund`. ControlLab records tool calls and never executes them." |
| 8 | **Compare & gate** → v1 vs v2 | "11 newly failing cases. Attribution: only the prompt changed, support-v4 → v5, and failures concentrate in security and returns. That's a metadata comparison, not a causal claim." |
| 9 | **Gate release** → BLOCK | "Five critical failures block the release no matter what the average says. Every reason has a code, and the evidence is hashed." |
| 10 | Release page → **Verify integrity** → *Evidence report* | "This is the portable record: pinned versions, dataset hash, evaluator suite, policy version, decision, limitations." |
| 11 | Terminal: `python cli/controllab.py decision <id>; echo $?` → exit 1 | "CI gets the same decision. Exit 1 fails the pipeline." |
| 12 | Run tests → v3 → Compare & gate | "v3 fixes the prompt. Quality is back to 100%, but the longer system prompt raised cost by about 40%. The policy says that needs a human, so the result is **REVIEW**." |
| 13 | As **dev**, open the release: no Approve button ("Only reviewers can approve") | "Developers can't approve. Even a reviewer can't approve a release they gated themselves; the API enforces this." |
| 14 | As **rev**: add a comment, **Approve** | "The reviewer accepts the cost for the safety fixes. Final decision PASS, and v3 becomes the new baseline." |
| 15 | Audit log | "Every registration, run, gate and approval is recorded." |

**Closing line:** "ControlLab doesn't replace tracing or evaluation tools. It turns their kind of evidence into a reproducible, severity-aware, signed-off release decision."

**Backup:** if anything fails live, `python scripts/seed_demo.py --all` pre-creates the v2 BLOCK and v3 REVIEW bundles. You can then walk through the pages without waiting.

## What not to claim (from the proposal)
* ControlLab does not detect all hallucinations or guarantee safety.
* Xebia GenAI OS is not missing testing or observability.
* Tracing, evaluation metrics, prompt regression tests and CI gates are not new on their own.
* No measured cost savings or accuracy improvements unless you measured them.
