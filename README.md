# Downloads Organizer Agent

A local-first AI agent powered by **Python + Ollama** (`qwen2.5:7b`) that inspects a messy folder, proposes a clean move/rename plan, lets you review or skip rows, and supports one-command `--undo`.

## Architecture

1. **Inspect & Plan (`organizer/agent.py`, `organizer/tools.py`)**  
   A ReAct tool-calling loop using 4 read-only/planning tools (`list_files`, `list_existing_folders`, `peek_file`, `submit_plan`).
2. **Review & Execute (`organizer/executor.py`)**  
   Displays a numbered `rich` table, supports `y` / `n` / `skip 2,5`, never deletes or overwrites files, and writes `.organizer_undo.json`.

## Project Layout

```text
downloads-organizer/
├── organize.py             # CLI entry point
├── organizer/
│   ├── __init__.py
│   ├── agent.py            # ReAct tool-calling loop + Ollama setup check
│   ├── tools.py            # 4 safe read-only/planning tools + path jail
│   └── executor.py         # Rich table preview, row skipping, safe moves, --undo
├── make_messy_folder.py    # Generates a fake test_downloads/ folder for safe testing
├── Modelfile               # Pins base Ollama model & parameters
├── requirements.txt        # Python dependencies
├── package.sh              # Builds dist/downloads-organizer.zip for GitHub / website
└── .gitignore
```

## Quickstart (Once Built)

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# Generate a safe fake folder to test on
python make_messy_folder.py

# Run the organizer
python organize.py ./test_downloads
python organize.py ./test_downloads "put tax PDFs in Finance/2026" --limit 25 --model qwen2.5:7b

# Undo the last run
python organize.py ./test_downloads --undo
```
