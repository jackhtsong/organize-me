A simple agent harness powered by ollama qwen2.5:7b for organizing messy folders, includes a simple GUI or CLI command.

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
ollama pull qwen2.5:7b
```

## Run

GUI:

```bash
python3 gui.py
```

CLI:

```bash
python3 organize.py ~/Downloads
```

CLI with custom rule:

```bash
python3 organize.py ~/Downloads "put tax pdfs in Finance/2026"
```

Undo last run:

```bash
python3 organize.py ~/Downloads --undo
```

Generate a sample test folder:

```bash
python3 make_messy_folder.py
```

## TODO

- [ ] Cloud agent backend (e.g. Gemini / OpenAI / Anthropic API) as an alternative to local Ollama
- [ ] Parallel per-file subagents (map-reduce: classify/peek files concurrently, then reconcile folder names and collisions in a final pass)
