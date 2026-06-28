# Agentic AI Certification — Meal Plan Assistant (Group Project)

An agentic application that helps users with calorie tracking, diet planning, and
hydration, backed by a USDA-sourced nutrition database. This repository holds the
shared dataset, the application source, evaluation harnesses, and tests for the team.

## Folder structure

```
.
├── data/                  # The nutrition dataset and its documentation
│   ├── nutrition.db       #   SQLite database, ready to query (foods, nutrients, allergens, …)
│   ├── schema.sql         #   Table definitions used to build nutrition.db
│   └── docs/              #   Dataset documentation — start here to understand the data
│       ├── README.md      #     Overview of the dataset package
│       ├── SETUP.md       #     How to open / import the database with various tools
│       ├── schema_overview.md  # Table-by-table explanation + example queries
│       └── tagging_logic.md    # How allergen & vegan flags are derived
├── src/                   # Application source code (the agent / app logic)
│   ├── agent/             #   Core agent orchestration / reasoning loop / langragh
│   │   └── nebius_model.py  # Factory for Nebius Token Factory models (LLM + embeddings)
│   ├── tools/             #   Tools the agent can call (queries, calculations, weather etc.)
│   ├── database/          #   Database access layer for nutrition.db - SQLLite setup
│   ├── knowledge/         #   Knowledge / retrieval resources for the agent - RAG
│   ├── models/            #   Data models and schemas - user biometric profile - shared pydantic models
│   │   └── user_profile.py  # Pydantic models for the user profile (biometrics, goals, allergies, …)
│   └── platform/          #   memory read/write, guardrails, logging(debugging purposes)
├── evals/                 # Evaluation harnesses and datasets for measuring agent quality
├── tests/                 # Automated tests
│   ├── sql_tests.py       #   Data-integrity tests against data/nutrition.db
│   └── test_nebius_tool_calling.py  # Live Nebius chat + tool-calling smoke test (skips w/o key)
├── .env.example           # Template for required env vars (copy to .env)
├── .env                   # Your local secrets — NEBIUS_API_KEY (gitignored, never committed)
├── .gitignore             # Excludes .venv/, .env, caches, …
├── pyproject.toml         # Project metadata + dependencies (managed by uv)
├── uv.lock                # Locked, exact dependency versions — committed for reproducibility
└── README.md              # This file
```

> Note: most `src/` subfolders and `evals/` are scaffolding for in-progress work and
> are currently empty. Git does not track empty folders, so they may not appear on a
> fresh clone — recreate them as needed. `src/models/` already contains the shared
> user-profile models (see below).

## Shared data models (`src/models/`)

[`src/models/user_profile.py`](src/models/user_profile.py) defines the Pydantic
(v2) models that represent a user and drive meal-plan recommendations:

- **`UserProfile`** — biometrics (`age`, `sex`, `height_cm`, `weight_kg`),
  `activity_level`, `goal`, dietary `restrictions`, `allergies`, optional
  `location`, and an `updated_at` timestamp. Biometric/activity fields are
  **required** (they feed the BMR/TDEE calorie calculation); preferences default
  to empty lists; `location` is optional. Units are metric (cm/kg).
- **Enums** — `Sex`, `ActivityLevel`, `Goal`, `DietaryRestriction`, and
  `Allergen`. The `Allergen` values match the `code` column in the
  `allergens` table of `nutrition.db`, so allergy filtering joins directly
  against the database.
- **`updated_at`** is a timezone-aware **UTC** datetime, set server-side on every
  write via `profile.touch()` (naive datetimes are rejected). Format to the
  user's local timezone in the UI layer, not in storage.

Example:

```python
from models.user_profile import UserProfile, Sex, ActivityLevel, Goal, Allergen

profile = UserProfile(
    user_id="u123",
    age=30,
    sex=Sex.FEMALE,
    height_cm=165,
    weight_kg=60,
    activity_level=ActivityLevel.MODERATELY_ACTIVE,
    goal=Goal.LOSE_WEIGHT,
    allergies=[Allergen.PEANUT, Allergen.SHELLFISH],
)
profile.touch()  # refresh updated_at after a change
```

## Getting started (for the team)

This project uses [**uv**](https://docs.astral.sh/uv/) to manage the Python
environment and dependencies. You do **not** commit your virtual environment —
`uv.lock` is committed, and each person recreates an identical `.venv` locally
from it. This guarantees everyone runs the same package versions.

### 1. Install uv (one-time, per machine)

**macOS / Linux:**
```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

**Windows (PowerShell):**
```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

Verify it's on your PATH (you may need to restart your terminal):
```bash
uv --version
```

### 2. Clone the repo

```bash
git clone https://github.com/ArjunAcharya0311/Agentic-AI-Certification-Meal-Plan-Assistant-Group-Project.git
cd Agentic-AI-Certification-Meal-Plan-Assistant-Group-Project
```

### 3. Create the environment from the lockfile

```bash
uv sync
```

That's it. `uv sync` reads `pyproject.toml` + `uv.lock`, creates a `.venv/` in the
project root, and installs the exact pinned dependencies (`pydantic` for the
data models, `openai` + `python-dotenv` for the Nebius model client, plus
`pytest` for tests).
uv also installs the correct Python version (3.13) automatically if you don't
have it.

### 4. Run things

Prefix commands with `uv run` and uv uses the project's environment — no manual
"activate" step needed:

```bash
# Run the SQL data-integrity tests
uv run pytest tests/sql_tests.py -v -s
```

If you prefer a traditional activated shell instead of `uv run`:

```bash
# macOS / Linux
source .venv/bin/activate

# Windows (PowerShell)
.venv\Scripts\Activate.ps1

# Windows (cmd)
.venv\Scripts\activate.bat
```

Then run tools directly (e.g. `pytest tests/sql_tests.py -v`). Run `deactivate`
to exit the activated shell.

## Managing dependencies

- **Add a package:** `uv add <package>` (updates `pyproject.toml` + `uv.lock`).
- **Add a dev-only package:** `uv add --dev <package>`.
- **Remove a package:** `uv remove <package>`.

After adding or removing, commit the updated `pyproject.toml` **and** `uv.lock`
so teammates get the change on their next `uv sync`.

## Using a Nebius model (LLM or embeddings)

The app talks to hosted models on **Nebius Token Factory** through one factory in
[`src/agent/nebius_model.py`](src/agent/nebius_model.py). Creating a model is the
**same call regardless of model type** — you just pass the model id you want.
Pass a chat model id to get an LLM, or an embedding model id to get an embedder.

### One-time setup

1. Copy the template and add your key (the `.env` file is gitignored):
   ```bash
   cp .env.example .env
   ```
2. Create a key at <https://tokenfactory.nebius.com/> and set it in `.env`:
   ```dotenv
   NEBIUS_API_KEY=your_key_here
   # NEBIUS_BASE_URL is optional; defaults to the Token Factory endpoint.
   ```

The key is read **only from the environment** — never pass it as an argument.

### Invoking from another module

```python
from agent.nebius_model import create_model

# --- LLM / agent use: hard-code a chat model id ---
llm = create_model("meta-llama/Llama-3.3-70B-Instruct", temperature=0.2)
resp = llm.chat([{"role": "user", "content": "Suggest a high-protein lunch."}])
print(resp.choices[0].message.content)

# --- Tool calling: pass tools=[...] (OpenAI tool schema) ---
resp = llm.chat(messages, tools=[my_tool_schema], tool_choice="auto")
tool_calls = resp.choices[0].message.tool_calls

# --- Embedding use: hard-code an embedding model id ---
embedder = create_model("Qwen/Qwen3-Embedding-8B")
vectors = embedder.embed(["oats and berries", "grilled chicken salad"])
```

Notes:
- `create_model(model_id, **defaults)` — `model_id` is required; `**defaults`
  (e.g. `temperature=0.2`) apply to every request from that instance.
- `.chat()` hits the chat-completions endpoint; `.embed()` hits the embeddings
  endpoint. Use the one matching the model id you passed.
- Imports assume `src/` is on the path. Modules already under `src/` import as
  `from agent.nebius_model import ...`; scripts/tests outside `src/` add it first
  (see [`tests/test_nebius_tool_calling.py`](tests/test_nebius_tool_calling.py)).
- Confirm current model ids against the
  [Token Factory catalog](https://tokenfactory.nebius.com/) — availability changes.

### Verifying it works

A live tool-calling test ships in
[`tests/test_nebius_tool_calling.py`](tests/test_nebius_tool_calling.py). It
**skips automatically** until `NEBIUS_API_KEY` is set, then runs a real
round-trip (model requests a tool → we execute it → model uses the result):

```bash
uv run pytest tests/test_nebius_tool_calling.py -v -s
```

## Working with the database

`data/nutrition.db` is ready to query as-is. See [`data/docs/README.md`](data/docs/README.md)
for the dataset overview and [`data/docs/SETUP.md`](data/docs/SETUP.md) for ways to
open it. Key facts:

- Built from USDA FoodData Central (Foundation Foods, 469 items).
- Nutrient `amount` values are **per 100 g** of food.
- Allergen / vegan flags are **rule-based**, not USDA-certified — see
  [`data/docs/tagging_logic.md`](data/docs/tagging_logic.md).
