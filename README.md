# HVAC BOD Agent

A multi-agent system that writes a **Basis of Design (BOD)** document for HVAC projects. A firm can use it when bidding.

You give it a project brief, either as a requirements PDF or a filled-in form. It returns a styled Word document covering design loads, the recommended system, the equipment schedule, cost, timeline, codes and controls. A **critic** reviews the two riskiest steps before anything is sent out.

![Architecture](docs/architecture.jpg)

Sample output: [`docs/sample_BOD_Report.pdf`](docs/sample_BOD_Report.pdf), an unedited live run with Gemini and web search. How the project was tested and fixed: [`build_log.md`](build_log.md)

---

## How it works

One request runs as a single AWS Lambda invocation, usually in 5–12 minutes with GPT-4o. Gemini's free tier is limited per minute, so calls are paced (`GEMINI_RPM`):

1. **Request**: project ID, environment (`Development` / `Testing` / `Production`), and the S3 locations of the input and output files.
2. **Inputs** are downloaded into a per-request `/tmp` workspace, which is deleted afterwards.
3. **PDF Reader Agent** (optional): `pdfplumber` extracts the text and tables, and the model turns them into a typed `ProjectInput`. Any values typed into the form override values extracted from the PDF.
4. **Bidding Agent**: a LangGraph workflow:

| # | Node | What it does | Tools |
|---|------|--------------|-------|
| 1 | Context | Organises the facts, design conditions, constraints and assumptions | – |
| 2 | Rough Load Estimation | Calculates cooling and heating kW, tons, and ventilation in L/s | ReAct + Tavily + rule-of-thumb calculator |
| ↺ | **Critic** | Engineering checks plus a model review; if it rejects, the step is retried with feedback | – |
| 3 | HVAC System | Proposes one system with a rationale | – |
| 4a ‖ 4b | Cost ‖ Timeline | Run **in parallel**, both for the **selected** system | ReAct + Tavily |
| 5 | Generate BOD | Writes all 13 sections using only the computed numbers | – |
| ↺ | **Critic** | Checks sections, placeholders and number consistency, plus a model review; retries on rejection | – |
| 6 | Report | Renders the styled `.docx` (cover, company block, tables) | python-docx |

5. **Token usage**: every model call is counted, per task, and written to CloudWatch (one JSON log line) and DynamoDB. The total is also added to the project owner's quota.
6. **Output**: the `.docx` is uploaded to S3, and the response returns a summary and the critic's verdicts.

### The critic

Reviews from a model alone often miss arithmetic and unit errors, so each review runs **deterministic checks first**:

- **Loads**: `tons = kW / 3.517`. The result must be within 0.5–2× the rule-of-thumb value for the building type and climate, the W/m² must be plausible, and ventilation must be present.
- **System**: if the main cooling plant is called N+1, it must still carry the load with one unit out of service. This check is code only, and a false claim is sent back for a new selection. The report is also checked against the selected plant, so its chillers stay the ones that were priced.
- **BOD**: all 13 sections must be present, with no placeholders (`[TBD]`, lorem ipsum) and no thin sections. The cost total and cooling load in the text must match the estimates. If the timeline overruns the client's target date, the document must say so.

If either the checks or the model review fails, the output is sent back to its node with the feedback, up to `CRITIC_MAX_RETRIES` times. If issues are still open after the last retry, the pipeline finishes anyway. Those issues are listed in an **"Open Review Items"** appendix in the document, so they are never hidden.

---

## Design decisions

These address weaknesses that are common in first versions of agent pipelines like this one:

| Concern | How this project handles it |
|---------|-----------------------------|
| Cost and timeline estimated for a generic system | Both nodes receive `state["system"]`, and their output is tied to the selected `system_type` |
| Critic only logs and never asks for a redo | Conditional edges send rejected work back with feedback, with a cap on retries |
| Token counts building up across warm Lambda starts | A new `TokenTracker` is created per request and attached as a callback to every call |
| Some model calls not counted | PDF extraction, ReAct sub-calls and the critic all go through the same client and tracker |
| Company details not in the document | A company block on the cover page, the name in the overview, and a footer |
| Error handling that is vaguer than the docs describe | Typed `ErrorCode`s (`INVALID_REQUEST`, `PDF_EXTRACTION_FAILED`, `AGENT_FAILED`, …) with matching HTTP status codes |

---

## Project structure

```
app.py                     Web page (Gradio) for the free Hugging Face Space
handler.py                 Lambda entry point (direct or API Gateway events)
config.py                  Settings from environment variables
bidding_agent/
  graph.py                 LangGraph wiring: fan-out/join and critic loops
  nodes.py                 One method per node
  critic.py                Deterministic engineering and document checks
  schedule.py              Estimated finish date compared with the target date
  prompts.py               System prompts
  schemas.py               Pydantic models for every hand-off
  state.py                 Shared graph state
  tools.py                 Rule-of-thumb load calculator, unit conversion, Tavily
  llm.py                   Gemini or OpenAI (structured and ReAct) behind one interface
  mock_llm.py              Deterministic offline model for tests and demos
pdf_agent/pdf_reader.py    PDF → text → ProjectInput, plus merging with the form
services/
  lambda_services.py       End-to-end orchestration
  storage.py               S3 (or local) download and upload
  report_writer.py         Styled Word rendering
  token_tracker.py         Per-request, thread-safe token accounting
  usage_logger.py          CloudWatch, DynamoDB and quota
  responses.py             Response format and error codes
user_data/workspace.py     Per-request /tmp folder with cleanup
scripts/deploy_space.py    Publishes the web page to a Hugging Face Space
deploy/space_README.md     The Space's settings and description
tests/                     83 tests, all run offline
```

---

## Quick start

Create and activate a virtual environment:

```powershell
# Windows (PowerShell)
py -m venv .venv
.venv\Scripts\Activate.ps1
```

```bash
# macOS / Linux
python3 -m venv .venv && source .venv/bin/activate
```

Then, on any system:

```bash
python -m pip install -r requirements-dev.txt

python -m pytest                                      # 83 offline tests
python scripts/run_local.py --mock                    # full pipeline with the mock model → out/PRJ-1024/BOD_Report.docx
python scripts/run_local.py --mock --inject-error     # injects a unit error so you can watch the critic reject and the retry fix it
```

To run with a real model and live web search, copy `.env.example` to `.env`, fill in `GEMINI_API_KEY` ([Google AI Studio](https://aistudio.google.com)) and `TAVILY_API_KEY`, then:

```bash
python scripts/run_local.py
```

### Choosing the model

| `LLM_PROVIDER` | Key | Default model |
|----------------|-----|---------------|
| `gemini` (default) | `GEMINI_API_KEY` | `gemini-3.5-flash-lite` (`GEMINI_MODEL`) |
| `openai` | `OPENAI_API_KEY` | `gpt-4o` (`OPENAI_MODEL`) |

Gemini's free tier has per-minute and per-day request limits for each model, shown in Google AI Studio. One report takes roughly 15–25 requests, so a model with a small daily limit (such as `gemini-3.8-flash`, 20 a day when tested) may not finish one. Set `GEMINI_RPM` to match your per-minute limit. Google may use free-tier content to improve its products, so do not send confidential client briefs through it.

### Request format

```json
{
  "project_id": "PRJ-2048",
  "user_id": "user-42",
  "environment": "Production",
  "pdf_uri": "s3://bod-inputs/PRJ-2048/requirements.pdf",
  "output_uri": "s3://bod-outputs/PRJ-2048/BOD_Report.docx",
  "company": { "name": "Apex MEP Consultants", "email": "bids@apexmep.example" },
  "project": { "budget_usd": 2000000 }
}
```

You must provide `pdf_uri`, a full `project` form, or both. See `samples/` for complete examples.

### Response (abridged)

```json
{
  "status": "success",
  "output_uri": "s3://bod-outputs/PRJ-2048/BOD_Report.docx",
  "system": "Central chilled-water plant with VAV air handling",
  "cooling_tons": 431.6,
  "cost_total_usd": 3120000,
  "timeline_weeks": 47.8,
  "meets_target_date": true,
  "critic": [{ "stage": "load", "attempt": 1, "approved": false, "issues": ["..."] },
             { "stage": "load", "attempt": 2, "approved": true,  "issues": [] }],
  "tokens": { "total_tokens": 5159, "by_task": { "...": {} } }
}
```

---

## Free web version (Hugging Face Spaces)

`app.py` is a web page for the agent, hosted free on Hugging Face Spaces (no card needed). Reports are kept on the host and usage is logged, so no AWS account is needed.

- **Demo mode** uses the offline sample model: free and open to everyone.
- **Live mode** uses Gemini and Tavily. It needs the `ACCESS_CODE` secret, so visitors cannot use up your free quota, and is capped at `LIVE_DAILY_LIMIT` runs a day (default 20).

Run it locally with `pip install gradio` and `python app.py`, then open http://127.0.0.1:7860.

To publish, create a free Hugging Face account and a token with write access, then:

```bash
pip install huggingface_hub
hf auth login
python scripts/deploy_space.py YOUR_USER/hvac-bod-agent --secrets
```

`--secrets` stores the keys in `.env` as private Space secrets and creates an access code if `.env` has none. Leave it out to publish demo mode only. On Gemini's free tier, Google may use what is sent to improve its products, so avoid confidential briefs in live mode.

---

## Testing the container locally

The image includes AWS's Lambda emulator, so it can be tested without an AWS account. This runs the offline mock model, so no API keys are needed:

```bash
docker build --platform linux/amd64 --provenance=false -t hvac-bod-agent .
docker run -d --name bod-test -p 127.0.0.1:9000:8080 -e MOCK_LLM=1 -e LOCAL_STORAGE=1 hvac-bod-agent

curl -X POST http://127.0.0.1:9000/2015-03-31/functions/function/invocations -d @samples/event_form.json

docker rm -f bod-test
```

Send one request at a time: the emulator can crash if a second arrives while the first is still running.

---

## Deploying to AWS

These commands assume the `agent_bidding` Lambda function and an ECR repository of the same name already exist. Set `ACCOUNT` to your AWS account ID:

```bash
ACCOUNT=123456789012
REGION=us-west-2
REGISTRY=$ACCOUNT.dkr.ecr.$REGION.amazonaws.com
IMAGE=$REGISTRY/agent_bidding:latest

aws ecr get-login-password --region $REGION | docker login --username AWS --password-stdin $REGISTRY
docker build --platform linux/amd64 --provenance=false -t $IMAGE .
docker push $IMAGE
aws lambda update-function-code --region $REGION --function-name agent_bidding --image-uri $IMAGE
```

Live runs take longer than API Gateway's default limit of about 30 seconds, so start the function asynchronously (`InvocationType=Event`) and collect the report from S3.

Recommended Lambda settings: **15-minute timeout**, 1024 MB memory, and 512 MB or more of ephemeral storage. The function's role needs `s3:GetObject` on the input bucket, `s3:PutObject` on the output bucket, `dynamodb:PutItem` and `dynamodb:UpdateItem` on the two tables, and CloudWatch Logs access. Keep the API keys in Secrets Manager or encrypted environment variables.

DynamoDB tables:

- `bod_token_usage`, with partition key `request_id` (String)
- `bod_user_quota`, with partition key `user_id` (String)

---

## Tech stack

Python 3.13 · LangGraph · LangChain · Google Gemini (default) or OpenAI GPT-4o · Tavily · pdfplumber · python-docx · Pydantic · Gradio · Hugging Face Spaces · AWS Lambda (container) · ECR · S3 · DynamoDB · CloudWatch · pytest

## Limitations

- Loads are **concept-stage estimates** (area-based, adjusted for climate). They do not replace a room-by-room calculation to ASHRAE or ISHRAE standards.
- Scanned PDFs that are only images need OCR, which is not included.
- Cost and timeline figures are order-of-magnitude estimates (±25%), and they depend on what the web search returns.
