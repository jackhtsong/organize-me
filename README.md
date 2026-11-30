simple agent harness powered by ollama for organizing messy folders

## Modules

- [x] `organizer/tools.py` — Path jail (`resolve_safe_path`), `list_files`, `list_existing_folders`, `peek_file`, and Ollama tool schemas (`get_tool_schemas`)
- [ ] `organizer/agent.py` — `PlanItem`, Ollama model check (`ensure_model_available`), and ReAct tool-calling loop (`run_agent`)
- [ ] `organizer/executor.py` — Rich preview table (`preview_plan`), `y`/`n`/`skip` prompt (`prompt_user_selection`), collision handling (`resolve_collision`), safe moves (`execute_plan`), and `--undo` (`undo_last_run`)
- [ ] `organize.py` — CLI entry point
- [ ] `make_messy_folder.py` — Sample messy folder generator for safe local testing
- [ ] `package.sh` — App-only release `.zip` packager

## Tests

```bash
python3 -m unittest discover -s tests -v
```
