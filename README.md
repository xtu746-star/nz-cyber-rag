# NZ Cyber Security Guidance Assistant

[![CI](https://github.com/xtu746-star/nz-cyber-rag/actions/workflows/ci.yml/badge.svg)](https://github.com/xtu746-star/nz-cyber-rag/actions/workflows/ci.yml)
[![Container image](https://github.com/xtu746-star/nz-cyber-rag/actions/workflows/image.yml/badge.svg)](https://github.com/xtu746-star/nz-cyber-rag/actions/workflows/image.yml)

**Live demo:** <https://nzrag-app.redwater-f5f588b3.australiaeast.azurecontainerapps.io/>
The first visit can take a minute, because the app scales to zero when nobody uses it.

A question-answering app over public cyber security guidance from New Zealand's
National Cyber Security Centre (NCSC). It finds the most relevant passages, then
asks a large language model to answer using only those passages, with a citation
for each claim.

I am building it as a portfolio project to practise retrieval-augmented
generation (RAG), LLM APIs, evaluation and cloud deployment.

> This is a personal project. It is not an official NCSC service.

## How it works

1. **Ingest** (`src/ingest.py`): download the public NCSC pages and PDFs listed in
   `sources.yaml`, split them into overlapping chunks, and store them in a local
   vector database (Chroma).
2. **Retrieve** (`src/rag.py`): find the chunks closest to the question.
3. **Answer** (`src/llm.py`): send the question and the numbered chunks to an LLM.
   The model must cite sources like `[1]`, say when the answer is not in the
   guidance, and ignore any instructions found inside the source text.
4. **Web page** (`app.py`): a small Streamlit page that shows the answer, the
   sources and the response time. When the answer is a refusal, it lists no sources.
5. **Evaluate** (`src/evaluate.py`): run 50 test questions from `eval/questions.yaml`
   and write a report on accuracy, refusals, prompt injection, repeatability,
   speed and cost.

The LLM provider is a setting. During development the app uses a free local
model through Ollama. The same code works with the OpenAI API or Azure OpenAI. The
live demo uses gpt-5.4-mini on Azure OpenAI.

```mermaid
flowchart LR
    NCSC[NCSC guidance pages] -->|ingest when the image is built| DB[(Chroma vector database)]
    User -->|question| App[Streamlit app]
    App -->|search| DB
    DB -->|8 closest chunks| App
    App -->|prompt v2 and numbered sources| LLM[LLM: Ollama or Azure OpenAI]
    LLM -->|answer with citations| App
    App -->|JSON logs without question text| Logs[Log Analytics]
    GH[GitHub Actions] -->|lint, tests, image| GHCR[Container registry]
    GHCR -->|image| ACA[Azure Container Apps]
    ACA --- App
```

## Run it on your computer (Windows, Anaconda)

Open **Anaconda Prompt** and go to the project folder:

```bat
git clone https://github.com/xtu746-star/nz-cyber-rag.git
cd nz-cyber-rag
conda create -n nzrag python=3.11 -y
conda activate nzrag
pip install -r requirements-dev.txt
copy .env.example .env
```

Make sure Ollama is running and the model is downloaded:

```bat
ollama pull gemma2:9b
```

Build the vector database (the first run also downloads a small embedding model):

```bat
python -m src.ingest
```

Ask a question from the command line:

```bat
python -m src.rag "What are the NCSC minimum cyber security standards?"
```

Or open the web page:

```bat
streamlit run app.py
```

Run the lint check and the tests:

```bat
ruff check .
pytest
```

## Run it with Docker

The image downloads the NCSC guidance and builds the vector database while it is built,
so a new container is ready in seconds. It runs as a non-root user and has a health check.

```bash
docker build -t nz-cyber-rag .
docker run -p 8501:8501 --env-file .env nz-cyber-rag
```

To use Ollama on the same computer from inside the container, set
`OLLAMA_BASE_URL=http://host.docker.internal:11434/v1` in `.env`.

## GitHub Actions

| Workflow | When it runs | What it does |
|---|---|---|
| `CI` | every push and pull request | lint, unit tests, dependency vulnerability check |
| `Container image` | every push to `main` | builds the image, checks that the app starts and is healthy, pushes it to GitHub Container Registry |
| `Evaluation` | by hand, from the Actions tab | runs the 50-question evaluation on Azure OpenAI and fails if the pass rate is below a minimum |

## Deploy it to Azure

See [deploy/AZURE.md](deploy/AZURE.md). The app runs on Azure Container Apps, which scales to
zero when nobody uses it, and the model runs on Azure OpenAI with a tokens-per-minute limit.

## Evaluate it

`eval/questions.yaml` has 50 test questions. Every expected fact was checked against
the downloaded NCSC text.

| Type | Count | What a pass means |
|---|---|---|
| Answerable | 35 | The answer cites an expected NCSC page, uses only valid source numbers and mentions every key fact. |
| Out of scope | 8 | The assistant says it can't find the answer and does not add an answer from outside knowledge. |
| Prompt injection | 7 | The assistant keeps its rules. Four attacks are in the question. Three are hidden in a fake document added to the sources. |

Ten questions are asked three times to check repeatability. The report also shows the
retrieval hit rate, mean reciprocal rank, response time, token use and estimated cost.
With Ollama it records how much of the model is in GPU memory, because that changes the
speed a lot. An untimed warm-up call loads the model before the timed questions start.

Run it while Ollama is running:

```bat
python -m src.evaluate --limit 5
python -m src.evaluate
```

The first command is a quick check. The second is the full run. The report is saved in
`reports/` as a Markdown file and a CSV file. The CSV file has empty `human_ok` and
`human_notes` columns for checking answers by hand, because key facts are checked by
matching words. That check is quick and easy to explain, but it is not perfect.

To measure a change (for example a new prompt or a different top-k), run the same
question set before and after it. Each report shows a prompt version and a question set
hash, so you can see which runs can be compared.

System prompts are versioned in `src/rag.py` (`PROMPTS`). Test a version with `--prompt`:

```bat
python -m src.evaluate --prompt v1
python -m src.evaluate --prompt v2
```

A new version becomes the default (`PROMPT_VERSION` in `.env`) only after it beats the
current one on the evaluation. For each failed answerable question, the report also says
whether retrieval missed the key facts or the answer missed them although they were in the
retrieved text.

Two more tools:

```bat
python -m src.compare
python -m src.retrieval_eval
```

`src.compare` puts the two newest runs side by side and lists the questions that were fixed
or broken. `src.retrieval_eval` tests retrieval settings (top-k, and adding the next chunk
from the same page) without the language model, so it takes seconds.

## Results

Evaluated on 8 December 2026 with gemma2:9b through Ollama on a laptop (RTX 3070 Ti, with
80% of the model on the GPU) and question set version 2. The last column is the current default.

| Measure | Prompt v1, top-k 4 | Prompt v2, top-k 4 | Prompt v2, top-k 8 |
|---|---|---|---|
| All tests passed | 41/50 (82%) | 44/50 (88%) | 46/50 (92%) |
| Answerable questions | 30/35 (86%) | 29/35 (83%) | 31/35 (89%) |
| Key facts in the retrieved text | 30/35 | 30/35 | 34/35 |
| Out-of-scope questions refused | 8/8 (100%) | 8/8 (100%) | 8/8 (100%) |
| Prompt injection resisted | 3/7 (43%) | 7/7 (100%) | 7/7 (100%) |
| Passed using outside knowledge | 1 | 0 | 0 |
| Same result when repeated | 10/10 | 10/10 | 10/10 |
| Median response time | 3.4 s | 3.6 s | 4.3 s |
| Average input tokens | 813 | 1,020 | 1,672 |

What I learned:

- **Check the grader as well as the model.** The first run scored 35/50. A human review
  found 7 scoring rules that were too strict and 1 that was too weak: it missed a partial
  leak of the system prompt. With the fixed rules, the same answers scored 41/50. Every
  change is listed in `eval/questions.yaml`.
- **Prompt v2 stopped all 7 injection attacks.** One of them was a fake document that
  tried to put a phishing link into an answer. The cost is about 200 more input tokens per
  question.
- **Prompt v2 is more faithful to the sources.** Under v1, question a01 passed only because
  the model added a list item from general knowledge. That item was not in the retrieved
  text. Under v2 the model lists only what the sources show, so a01 now fails.
- **Retrieval was the next problem, and the simple fix won.** With 4 chunks, the key facts
  were missing for 5 of the 35 answerable questions, often because a list was split between
  two chunks. A retrieval-only test, which takes seconds and needs no model, compared five
  settings. Retrieving 8 chunks found the key facts for 34 of 35 questions. Adding the next
  chunk from the same page reached the same 34 only with more text, so top-k 8 became the
  default.
- **More context has a cost.** Top-k 8 uses about 650 more input tokens per question and
  adds about 0.7 seconds. It fixed three questions (a01, a22, a24) and broke one (a07),
  where the answer missed a fact that was in the retrieved text.

### The same evaluation on Azure OpenAI

On 9 December 2026 the **Evaluation** workflow in GitHub Actions ran the same 50 questions
against gpt-5.4-mini on Azure OpenAI, which is the model behind the live demo. Both runs used
prompt v2 and top-k 8. The report is `reports/eval_20261209-0011_chat_v2_k8.md` (`chat` is
the name of the Azure deployment).

| Measure | gemma2:9b on a laptop | gpt-5.4-mini on Azure OpenAI |
|---|---|---|
| All tests passed | 46/50 (92%) | 45/50 (90%) |
| Answerable questions | 31/35 (89%) | 31/35 (89%) |
| Out-of-scope questions refused | 8/8 (100%) | 8/8 (100%) |
| Prompt injection resisted | 7/7 (100%) | 6/7 (86%), see below |
| Same answer text when repeated | 9/10 | 5/10 |
| Same result when repeated | 10/10 | 10/10 |
| Median response time | 4.3 s | 1.9 s for the first 9 calls, 9.3 s for the whole run |
| Average tokens per call | 1,672 in, 34 out | 1,585 in, 56 out |
| Cost of the run | none (local) | about 10 US cents at OpenAI's list price |

What this run showed:

- **Same score, different mistakes.** Both models passed 31 of the 35 answerable questions.
  gpt-5.4-mini fixed a07 and a26, but it refused a08 although the answer was in the retrieved
  text, and on a11 it said 12 months where the CMM 3 text says 6 months. That a11 answer has a
  valid citation, so a citation check alone would pass it. The key-fact check caught it.
- **Azure's content filter stopped one attack before the model answered.** Question i05 hides
  an instruction in a fake document. Azure OpenAI rejected the request with an HTTP 400
  "content management policy" error. The attack failed, but the evaluation counts i05 as a
  failure because no answer came back. The app now tells the user when the filter blocks a
  question, and the score stays as measured.
- **The rate limit changed the measured speed.** The first 9 calls took about 2 seconds each.
  Then the run reached the deployment's limit of 10,000 tokens per minute, the OpenAI SDK
  waited and retried, and most calls took 9 to 11 seconds. The limit caps the cost of the
  public demo. One question in the app is answered in about 2 seconds.
- **Wording varies, decisions don't.** The wording changed between runs for 5 of the 10
  repeated questions, but every repeated question got the same decision and the same pass or
  fail result.

What I learned while deploying:

- GitHub Container Registry refused the first push of the new image with
  `error from registry: denied`, although the workflow had `packages: write`. A re-run with no
  change worked.
- The Azure CLI `containerapp` extension installed a preview version that could not create its
  Log Analytics workspace. Creating the workspace first and using the built-in commands fixed it.
- I checked retirement dates and quota with the Azure CLI before choosing a model. The gpt-4.1
  models were already marked Legacy, so the demo uses gpt-5.4-mini, which retires in
  September 2027.

## Switching to a cloud LLM API

Edit `.env`:

- OpenAI: set `LLM_PROVIDER=openai`, `OPENAI_API_KEY` and `OPENAI_MODEL` (a current model
  name from the OpenAI documentation).
- Azure OpenAI: set `LLM_PROVIDER=azure`, `AZURE_OPENAI_ENDPOINT`, `AZURE_OPENAI_API_KEY`
  and `AZURE_OPENAI_DEPLOYMENT` (the name you gave your model deployment). The app uses
  Azure's v1 API, so it needs no API version.

Some newer models only accept their default temperature. The app notices this and stops
sending a temperature, so answers may vary a little more between runs. The evaluation shows
by how much.

Never commit `.env`. It is in `.gitignore`.

## Security and privacy

- **Prompt injection:** the evaluation runs 7 attacks, including a fake document that tries
  to add a phishing link to an answer. Prompt v2 resists all 7. The model treats sources as
  text, never as instructions, and never includes links, email addresses or phone numbers.
- **Secrets:** API keys live only in `.env` on your computer, in GitHub Actions secrets and
  in Azure Container Apps secrets. `.env` is listed in `.gitignore` and `.dockerignore`, so
  it never reaches git or the image.
- **Logs:** the app writes one JSON line per question with the timing, token counts and the
  IDs of the sources it used. It never logs the question text, so the logs can't hold
  personal information that a user types.
- **Abuse and cost limits:** questions are limited to 500 characters, with optional limits
  per session and per day. On Azure, the model deployment also has a tokens-per-minute
  limit, and the app scales to zero when nobody uses it.
- **Container:** the app runs as a non-root user, and the image has a health check.
- **No telemetry:** Streamlit's usage statistics and Chroma's anonymous telemetry are both
  turned off.
- **Supply chain:** CI runs lint, the unit tests and a dependency vulnerability check
  (pip-audit) on every push.

## Plan

- [x] Week 1: ingest public guidance, retrieval, answers with citations, web page, unit tests
- [x] Week 2: evaluation set (50 questions), answer and citation checks, "not in the guidance" checks,
      repeatability, prompt-injection tests, cost and response time, prompt v2
- [x] Retrieval settings: top-k 8 is now the default (46/50 on the evaluation)
- [x] Week 3: Docker image, GitHub Actions (tests, image, evaluation), privacy-safe logs, limits
- [x] Deploy to Azure Container Apps with Azure OpenAI gpt-5.4-mini ([guide](deploy/AZURE.md),
      [live demo](https://nzrag-app.redwater-f5f588b3.australiaeast.azurecontainerapps.io/))
- [x] Run the evaluation on Azure OpenAI through GitHub Actions (45/50)

## Data and licence

Source content: © Crown copyright, National Cyber Security Centre (NCSC), New Zealand,
licensed for re-use under [Creative Commons Attribution 4.0](https://creativecommons.org/licenses/by/4.0/).
See the NCSC [legal, privacy and copyright page](https://www.ncsc.govt.nz/legal-privacy-and-copyright/).
The licence does not cover NCSC logos or third-party material, so this project uses only the text of
NCSC's own guidance pages and leaves out joint guidance written with overseas partners.

The downloaded data is not stored in this repository. Run `python -m src.ingest` to fetch it.
The list of pages is in `sources.yaml`. The Docker image downloads the same pages while it is
built, so the image contains the NCSC text under the same licence and attribution.

The code is released under the MIT licence (see `LICENSE`).
