simple agent harness powered by ollama qwen2.5:7b for organizing messy folders
includes a simple gui or cli command

## Modules

- [x] `organizer/tools.py` — Path jail (`resolve_safe_path`), `list_files`, `list_existing_folders`, `peek_file`, and Ollama tool schemas (`get_tool_schemas`)
- [x] `organizer/agent.py` — `PlanItem`, Ollama model check (`ensure_model_available`), and ReAct tool-calling loop (`run_agent`)
- [x] `organizer/executor.py` — Rich preview table (`preview_plan`), `y`/`n`/`skip` prompt (`prompt_user_selection`), collision handling (`resolve_collision`), safe moves (`execute_plan`), and `--undo` (`undo_last_run`)
- [x] `gui.py` — Native desktop GUI (Tkinter) for browsing folders, previewing/toggling moves, applying plans, and undoing runs
- [x] `organize.py` — CLI entry point
- [x] `make_messy_folder.py` — Sample messy folder generator for safe local testing
- [x] `package.sh` — App-only release `.zip` packager

## Tests

```bash
python3 -m unittest discover -s tests -v
```
