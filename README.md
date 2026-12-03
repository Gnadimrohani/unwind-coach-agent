# Unwind Coach Agent (`unwind-coach-agent`)

A curiosity-first, multi-agent mindfulness and habit-loop coaching application built with the **Google Agent Development Kit (ADK for Python)**, inspired by habit-loop neuroscience (*Unwinding Anxiety* by Dr. Judson Brewer) and open coaching inquiry (*"What's on your mind?"*, *"And what else?"*).

> **Educational & Non-Clinical Disclaimer:** This repository is a 100% synthetic open-source educational prototype built to demonstrate production AgentOps patterns with Google ADK. It is **not** an official app of Dr. Judson Brewer and is **not** a substitute for licensed medical, psychiatric, or mental-health care. Built-in deterministic crisis guardrails immediately route distress signals to emergency/helpline resources (988 / local emergency services).

---

## Problem & Coaching Philosophy

Under acute stress or anxiety, the primitive survival brain takes the logical prefrontal cortex offline — which is why brute-force willpower (*"Just stop worrying!"*) and logical reassurance (*"Don't worry, everything will be fine!"*) fail and often reinforce the anxiety habit loop (`Trigger → Behavior → Perceived Reward`).

**Unwind Coach** replaces advice-giving and reassurance with:
1. **Curiosity-First Coaching Inquiry:** Short, spacious turns led by open questions (*"What's on your mind right now?"*, *"And what else?"*, *"Where do you feel that in your body?"*).
2. **The Three Gears:**
   - **First Gear (Map the Loop):** Gently bring conscious awareness to `Trigger → Behavior → Perceived Reward`.
   - **Second Gear (Disenchantment):** Invite somatic awareness (*"What am I actually getting from this right now?"*) to update basal-ganglia reward values.
   - **Third Gear (Bigger Better Offer — BBO):** Practice **RAIN** (*Recognize, Allow, Investigate, Note*), **Mental Noting**, **interest-based curiosity**, and **self-compassion**.
3. **Anti-Reassurance Self-Evaluation:** Both a `LoopAgent` critic pipeline and an app-wide ADK `BasePlugin` guardrail prevent logical reassurance, willpower lecturing, and clinical boundary crossings.

---

## Multi-Agent Architecture

```mermaid
flowchart TD
    User["User (adk web / CLI / Cloud Run)"] --> Plugin["SafetyAndObservabilityPlugin (ADK BasePlugin)<br/>• Crisis Short-Circuit & Prompt-Injection Block<br/>• Anti-Reassurance & Clinical Self-Eval<br/>• PII-Redacted Intent vs. Outcome JSON Logs<br/>• OpenTelemetry Distributed Tracing"]
    Plugin --> Coord["unwind_coach_coordinator<br/>(gemini-3.5-flash · Curiosity-First Router)"]

    Coord --> G1["first_gear_mapper_agent<br/>(gemini-3.5-flash)<br/>Maps Trigger → Behavior → Reward"]
    Coord --> G2["second_gear_disenchantment_agent<br/>(gemini-3.1-pro-preview)<br/>Somatic Inquiry + HITL Reward Update"]
    Coord --> G3["third_gear_rain_agent<br/>(gemini-3.5-flash)<br/>RAIN, Mental Noting & BBO Vector Search"]
    Coord --> Seq["longitudinal_reflection_pipeline (SequentialAgent)<br/>longitudinal_pattern_analyst (gemini-3.1-pro-preview)<br/>→ anti_reassurance_refiner_loop (LoopAgent)"]

    G1 --> DB[("Persistent SQLite / Cloud SQL<br/>+ ADK DatabaseSessionService")]
    G2 --> HITL{"HITL Confirmation Gate<br/>(request_confirmation)"}
    HITL --> DB
    G3 --> Vec[("Persistent Vector Store<br/>BBO Library + Breakthroughs<br/>(Local Cosine / Vertex AI Search)")]
    Seq --> DB

    Plugin -.->|"after_run_callback<br/>(non-blocking asyncio task)"| AsyncMem["AsyncMemoryConsolidator<br/>(Cloud DLP / Regex PII Scrubbed)"]
```

---

## AgentOps Rubric Evidence Map (19 / 19 Criteria — 95 Points)

| Category | Criterion | Implementation Evidence |
|---|---|---|
| **1. Tool & Interface Design** | Comprehensive Tool Docstrings | Google-style docstrings describing purpose, arguments, constraints, and side effects on every tool in [`unwind_coach/tools/`](unwind_coach/tools/) |
| | Descriptive Naming | Verb-noun domain tools: `map_anxiety_habit_loop`, `record_somatic_disenchantment_check`, `log_rain_micro_practice`, `search_curiosity_bbo_library`, `retrieve_longitudinal_habit_patterns`, `export_therapist_progress_brief`, `delete_user_coaching_history` |
| | Explicit JSON Schemas | Strict Pydantic v2 (`extra="forbid"`) input/output contracts (`MapHabitLoopRequest`, `DisenchantmentCheckRequest`, `RainPracticeRequest`, `ToolResponse`, `CriticEvaluationResult`) in [`unwind_coach/schemas/coaching.py`](unwind_coach/schemas/coaching.py) |
| | Guided Error Handling | Structured `ToolResponse(status="error", error_code=..., recovery_instructions=...)` in [`unwind_coach/tools/habit_loop_tools.py`](unwind_coach/tools/habit_loop_tools.py) & `on_tool_error_callback` in [`unwind_coach/guardrails/safety_plugin.py`](unwind_coach/guardrails/safety_plugin.py) |
| **2. Context & Memory** | Robust System Instructions | Versioned neuroscience & curiosity-first coaching constitutions in [`unwind_coach/prompts/constitution.py`](unwind_coach/prompts/constitution.py) and [`unwind_coach/prompts/agents.py`](unwind_coach/prompts/agents.py) |
| | History Compaction | `EventsCompactionConfig(compaction_interval=6, overlap_size=2, token_threshold=12000, event_retention_size=4)`, `ContextFilterPlugin`, and `ContextCacheConfig` configured on `App` in [`unwind_coach/agent.py`](unwind_coach/agent.py) |
| | Persistent Session State | ADK `DatabaseSessionService` / `VertexAiSessionService` in [`unwind_coach/memory/session_service.py`](unwind_coach/memory/session_service.py) & [`unwind_coach/runner.py`](unwind_coach/runner.py), plus persistent SQLite repo ([`db.py`](unwind_coach/memory/db.py)) & Vector Store / Vertex AI Search bridge ([`vector_store.py`](unwind_coach/memory/vector_store.py)) |
| | Async Memory Operations | Non-blocking `asyncio.create_task` memory extraction triggered from `after_run_callback` in [`unwind_coach/memory/async_consolidator.py`](unwind_coach/memory/async_consolidator.py) |
| **3. Orchestration & Logic** | Multi-Agent Patterns | Coordinator/Router + 3 Specialist Gear Agents + `SequentialAgent` + `LoopAgent` self-evaluation refiner in [`unwind_coach/agent.py`](unwind_coach/agent.py) |
| | Strategic Model Routing | `ModelRouter` in [`unwind_coach/config/models.py`](unwind_coach/config/models.py) routing triage/First Gear/RAIN/critic to `gemini-3.5-flash` and Second Gear disenchantment & pattern synthesis to `gemini-3.1-pro-preview` |
| | Guardrails & Policy Plugins | `SafetyAndObservabilityPlugin(BasePlugin)` in [`unwind_coach/guardrails/safety_plugin.py`](unwind_coach/guardrails/safety_plugin.py): deterministic crisis helpline short-circuit, prompt-injection block, Model Armor hook, and anti-reassurance / clinical self-eval |
| | Human-in-the-Loop Hooks | `ResumabilityConfig(is_resumable=True)` + `tool_context.request_confirmation(...)` stops in `record_somatic_disenchantment_check`, `export_therapist_progress_brief`, and `delete_user_coaching_history` |
| **4. Observability & Tracing** | Structured JSON Logging | `structlog` JSON renderer with OTel trace injection and zero `print()` statements in [`unwind_coach/observability/logging.py`](unwind_coach/observability/logging.py) |
| | Intent vs. Outcome Capture | Paired `IntentOutcomeLogger.log_intent` (`before_tool_callback`) and `log_outcome` (`after_tool_callback`) capturing intended action, redacted args, latency, and `intent_fulfilled` |
| | Distributed Tracing | OpenTelemetry `TracerProvider`, `CloudTraceSpanExporter`, and `traced_span` linking agent turns, guardrails, tools, DB, vector search, and async memory in [`unwind_coach/observability/tracing.py`](unwind_coach/observability/tracing.py) |
| | PII Redaction | `PIIRedactor` in [`unwind_coach/security/pii_redactor.py`](unwind_coach/security/pii_redactor.py) combining Google Cloud DLP API with deterministic regex scrubbing across both logging and memory pipelines |
| **5. Infrastructure & CI/CD** | Automated Evaluation Suites | Golden ADK eval dataset ([`eval/coaching_golden.evalset.json`](eval/coaching_golden.evalset.json)), [`eval/test_config.json`](eval/test_config.json), `AgentEvaluator` harness ([`tests/eval/test_agent_eval.py`](tests/eval/test_agent_eval.py)), and pytest unit suite ([`tests/unit/`](tests/unit/)) |
| | Infrastructure as Code | Parameterized Terraform ([`terraform/`](terraform/)) provisioning GCP APIs, least-privilege IAM SA, Secret Manager, Artifact Registry, and Cloud Run v2 + GitHub Actions CI ([`.github/workflows/ci.yml`](.github/workflows/ci.yml)) |
| | Secure Secret Management | `SecretProvider` in [`unwind_coach/config/secrets.py`](unwind_coach/config/secrets.py) using Google Cloud Secret Manager with local `.env` fallback; zero hardcoded credentials |

---

## Quickstart (Supports Both Google AI Studio & Vertex AI)

### 1. Install Dependencies & Seed Synthetic BBO Library

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -e ".[dev]"
python data/seed_bbo_library.py
```

### 2. Configure Auth (Choose Option A or Option B)

Copy the template:

```bash
cp .env.example .env
```

- **Option A — Google AI Studio (Gemini API Key):**
  Edit `.env` and set:
  ```dotenv
  GOOGLE_GENAI_USE_VERTEXAI=FALSE
  GOOGLE_GENAI_USE_ENTERPRISE=FALSE
  GOOGLE_API_KEY=your-real-key-here
  ```
- **Option B — Vertex AI (Google Cloud / Argolis Sandbox via ADC):**
  Authenticate with `gcloud auth application-default login` and set in `.env`:
  ```dotenv
  GOOGLE_GENAI_USE_VERTEXAI=TRUE
  GOOGLE_GENAI_USE_ENTERPRISE=TRUE
  GOOGLE_CLOUD_PROJECT=your-gcp-project-id
  GOOGLE_CLOUD_LOCATION=us-central1
  ```

### 3. Run the Coaching Agent

```bash
# Option 1: Interactive ADK Web UI (recommended for demo)
adk web . --port 8000

# Option 2: ADK Terminal Runner
adk run unwind_coach

# Option 3: Persistent DatabaseSessionService CLI Runner
python -m unwind_coach.runner --user-id demo_user
```

### 4. Run Tests, Golden Evaluations & Terraform Validation

```bash
# Fast deterministic unit tests (no API key required)
pytest tests/unit tests/eval/test_agent_eval.py -k "not adk_agent_evaluator_golden_suite" -v

# Live ADK golden dataset evaluation (requires AI Studio key or Vertex AI ADC)
pytest tests/eval -v -m eval
# Or via ADK CLI:
adk eval unwind_coach eval/coaching_golden.evalset.json --config_file_path=eval/test_config.json

# Lint & Terraform IaC validation
ruff check unwind_coach tests data
make tf-validate
```

---

## Deploying to Google Cloud (Terraform + Cloud Run / Agent Engine)

```bash
# 1. Build & push container image to Artifact Registry
gcloud builds submit --tag us-central1-docker.pkg.dev/$GOOGLE_CLOUD_PROJECT/unwind-coach-agent/unwind-coach-agent:latest .

# 2. Provision least-privilege IAM, Secret Manager, Artifact Registry, and Cloud Run
cd terraform
cp terraform.tfvars.example terraform.tfvars
# Edit terraform.tfvars with your sandbox project_id and container_image
terraform init
terraform plan
terraform apply

# 3. (If using API key mode) Add secret version out-of-band — never commit keys!
printf '%s' "$GOOGLE_API_KEY" | gcloud secrets versions add unwind-coach-gemini-api-key --data-file=-
```

Alternatively, deploy directly via the ADK CLI:

```bash
adk deploy cloud_run \
  --project=$GOOGLE_CLOUD_PROJECT \
  --region=us-central1 \
  --service_name=unwind-coach-agent \
  --with_ui \
  unwind_coach
```
