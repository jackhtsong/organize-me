#!/usr/bin/env python3
"""Simple native desktop GUI (Tkinter) for the Folder Organizer Agent."""

import sys
import threading
from pathlib import Path
from typing import Optional

try:
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk
except ImportError as exc:
    ver = f"{sys.version_info.major}.{sys.version_info.minor}"
    print(
        f"Tkinter is not available in this Python ({ver}) installation.\n"
        f"On macOS with Homebrew, install it with:\n"
        f"  brew install python-tk@{ver}\n"
        f"Original error: {exc}",
        file=sys.stderr,
    )
    sys.exit(1)

from organizer.agent import PlanItem, _extract_model_name, _get_ollama, run_agent
from organizer.executor import UNDO_LOG_NAME, execute_plan, undo_last_run


class OrganizerApp(tk.Tk):
    """Native desktop window for previewing, approving, executing, and undoing plans."""

    def __init__(self) -> None:
        super().__init__()
        self.title("Folder Organizer Agent")
        self.geometry("920x600")
        self.minsize(740, 460)

        self.plan: list[PlanItem] = []
        self.checked: list[bool] = []
        self._busy = False

        self.target_var = tk.StringVar(value=str(Path.home() / "Downloads"))
        self.instruction_var = tk.StringVar()
        self.model_var = tk.StringVar(value="qwen2.5:7b")
        self.limit_var = tk.IntVar(value=25)
        self.status_var = tk.StringVar(value="Ready. Pick a folder and click Analyze & Plan.")

        self._build_ui()
        self._refresh_undo_button()
        self._load_models_async()

    def _build_ui(self) -> None:
        container = ttk.Frame(self, padding=12)
        container.pack(fill=tk.BOTH, expand=True)

        # --- Configuration Form ---
        form = ttk.LabelFrame(container, text="Settings", padding=10)
        form.pack(fill=tk.X, pady=(0, 10))
        form.columnconfigure(1, weight=1)

        # Target folder row
        ttk.Label(form, text="Target Folder:").grid(row=0, column=0, sticky=tk.W, padx=(0, 8), pady=4)
        target_entry = ttk.Entry(form, textvariable=self.target_var)
        target_entry.grid(row=0, column=1, sticky=tk.EW, pady=4)
        self.target_var.trace_add("write", lambda *_: self._refresh_undo_button())
        self.browse_btn = ttk.Button(form, text="Browse...", command=self._browse_folder)
        self.browse_btn.grid(row=0, column=2, padx=(8, 0), pady=4)

        # Instruction row
        ttk.Label(form, text="Instruction:").grid(row=1, column=0, sticky=tk.W, padx=(0, 8), pady=4)
        instruction_entry = ttk.Entry(form, textvariable=self.instruction_var)
        instruction_entry.grid(row=1, column=1, columnspan=2, sticky=tk.EW, pady=4)

        # Model + Limit row
        ttk.Label(form, text="Ollama Model:").grid(row=2, column=0, sticky=tk.W, padx=(0, 8), pady=4)
        opts_frame = ttk.Frame(form)
        opts_frame.grid(row=2, column=1, columnspan=2, sticky=tk.EW, pady=4)

        self.model_combo = ttk.Combobox(opts_frame, textvariable=self.model_var, width=28)
        self.model_combo.pack(side=tk.LEFT)

        ttk.Label(opts_frame, text="Max Files:").pack(side=tk.LEFT, padx=(18, 6))
        self.limit_spin = ttk.Spinbox(opts_frame, from_=1, to=200, textvariable=self.limit_var, width=6)
        self.limit_spin.pack(side=tk.LEFT)

        # --- Action Bar ---
        actions = ttk.Frame(container)
        actions.pack(fill=tk.X, pady=(0, 8))

        self.plan_btn = ttk.Button(actions, text="Analyze & Plan", command=self._start_plan)
        self.plan_btn.pack(side=tk.LEFT)

        self.select_all_btn = ttk.Button(actions, text="Select All", command=lambda: self._set_all(True), state=tk.DISABLED)
        self.select_all_btn.pack(side=tk.LEFT, padx=(12, 4))

        self.select_none_btn = ttk.Button(actions, text="Select None", command=lambda: self._set_all(False), state=tk.DISABLED)
        self.select_none_btn.pack(side=tk.LEFT, padx=4)

        self.undo_btn = ttk.Button(actions, text="Undo Last Run", command=self._undo_last_run)
        self.undo_btn.pack(side=tk.RIGHT)

        self.apply_btn = ttk.Button(actions, text="Apply Selected", command=self._apply_selected, state=tk.DISABLED)
        self.apply_btn.pack(side=tk.RIGHT, padx=(0, 8))

        # --- Plan Preview Table ---
        table_frame = ttk.LabelFrame(container, text="Proposed Plan (click a row or press Space to toggle)", padding=6)
        table_frame.pack(fill=tk.BOTH, expand=True)

        columns = ("include", "num", "source", "destination", "reason")
        self.tree = ttk.Treeview(table_frame, columns=columns, show="headings", selectmode="browse")
        self.tree.heading("include", text="Keep")
        self.tree.heading("num", text="#")
        self.tree.heading("source", text="Source")
        self.tree.heading("destination", text="Destination")
        self.tree.heading("reason", text="Reason")

        self.tree.column("include", width=55, anchor=tk.CENTER, stretch=False)
        self.tree.column("num", width=40, anchor=tk.E, stretch=False)
        self.tree.column("source", width=210, anchor=tk.W)
        self.tree.column("destination", width=250, anchor=tk.W)
        self.tree.column("reason", width=310, anchor=tk.W)

        yscroll = ttk.Scrollbar(table_frame, orient=tk.VERTICAL, command=self.tree.yview)
        xscroll = ttk.Scrollbar(table_frame, orient=tk.HORIZONTAL, command=self.tree.xview)
        self.tree.configure(yscrollcommand=yscroll.set, xscrollcommand=xscroll.set)

        self.tree.grid(row=0, column=0, sticky=tk.NSEW)
        yscroll.grid(row=0, column=1, sticky=tk.NS)
        xscroll.grid(row=1, column=0, sticky=tk.EW)
        table_frame.rowconfigure(0, weight=1)
        table_frame.columnconfigure(0, weight=1)

        self.tree.bind("<ButtonRelease-1>", self._on_row_click)
        self.tree.bind("<space>", self._on_space_toggle)

        # --- Agent Tool Trace ---
        trace_frame = ttk.LabelFrame(container, text="Agent Tool Trace", padding=6)
        trace_frame.pack(fill=tk.X, pady=(8, 0))

        self.trace_text = tk.Text(
            trace_frame,
            height=6,
            wrap=tk.WORD,
            state=tk.DISABLED,
            font=("Menlo", 11),
        )
        trace_scroll = ttk.Scrollbar(trace_frame, orient=tk.VERTICAL, command=self.trace_text.yview)
        self.trace_text.configure(yscrollcommand=trace_scroll.set)
        self.trace_text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        trace_scroll.pack(side=tk.RIGHT, fill=tk.Y)

        # --- Status Bar ---
        status_frame = ttk.Frame(container)
        status_frame.pack(fill=tk.X, pady=(8, 0))

        self.progress = ttk.Progressbar(status_frame, mode="indeterminate", length=140)
        self.progress.pack(side=tk.RIGHT)

        ttk.Label(status_frame, textvariable=self.status_var).pack(side=tk.LEFT, fill=tk.X, expand=True)

    # --- Helpers ---

    def _browse_folder(self) -> None:
        chosen = filedialog.askdirectory(initialdir=self.target_var.get() or str(Path.home()))
        if chosen:
            self.target_var.set(chosen)

    def _load_models_async(self) -> None:
        def worker() -> None:
            try:
                client = _get_ollama()
                resp = client.list()
                raw_models = resp.get("models", []) if isinstance(resp, dict) else getattr(resp, "models", [])
                names = sorted({n for m in raw_models if (n := _extract_model_name(m))})
                if names:
                    self.after(0, lambda: self.model_combo.configure(values=names))
            except Exception:
                pass

        threading.Thread(target=worker, daemon=True).start()

    def _set_busy(self, busy: bool, status: Optional[str] = None) -> None:
        self._busy = busy
        state = tk.DISABLED if busy else tk.NORMAL
        self.plan_btn.configure(state=state)
        self.browse_btn.configure(state=state)
        if busy:
            self.apply_btn.configure(state=tk.DISABLED)
            self.select_all_btn.configure(state=tk.DISABLED)
            self.select_none_btn.configure(state=tk.DISABLED)
            self.undo_btn.configure(state=tk.DISABLED)
            self.progress.start(10)
        else:
            self.progress.stop()
            self._refresh_plan_buttons()
            self._refresh_undo_button()
        if status is not None:
            self.status_var.set(status)

    def _refresh_plan_buttons(self) -> None:
        has_plan = bool(self.plan) and not self._busy
        has_selected = any(self.checked) and not self._busy
        self.select_all_btn.configure(state=tk.NORMAL if has_plan else tk.DISABLED)
        self.select_none_btn.configure(state=tk.NORMAL if has_plan else tk.DISABLED)
        self.apply_btn.configure(state=tk.NORMAL if has_selected else tk.DISABLED)

    def _refresh_undo_button(self) -> None:
        if self._busy:
            self.undo_btn.configure(state=tk.DISABLED)
            return
        target = Path(self.target_var.get().strip())
        has_undo = target.is_dir() and (target / UNDO_LOG_NAME).exists()
        self.undo_btn.configure(state=tk.NORMAL if has_undo else tk.DISABLED)

    def _render_plan(self) -> None:
        self.tree.delete(*self.tree.get_children())
        for idx, (item, keep) in enumerate(zip(self.plan, self.checked), start=1):
            mark = "[x]" if keep else "[ ]"
            self.tree.insert(
                "",
                tk.END,
                iid=str(idx - 1),
                values=(mark, idx, item.source, item.destination, item.reason),
            )
        self._refresh_plan_buttons()
        if self.plan:
            selected_count = sum(self.checked)
            self.status_var.set(f"Proposed {len(self.plan)} moves ({selected_count} selected).")

    def _toggle_index(self, idx: int) -> None:
        if 0 <= idx < len(self.checked):
            self.checked[idx] = not self.checked[idx]
            item = self.plan[idx]
            mark = "[x]" if self.checked[idx] else "[ ]"
            self.tree.item(str(idx), values=(mark, idx + 1, item.source, item.destination, item.reason))
            self._refresh_plan_buttons()
            self.status_var.set(f"Proposed {len(self.plan)} moves ({sum(self.checked)} selected).")

    def _on_row_click(self, event: tk.Event) -> None:
        row_id = self.tree.identify_row(event.y)
        if row_id:
            self._toggle_index(int(row_id))

    def _on_space_toggle(self, _event: tk.Event) -> None:
        selected = self.tree.selection()
        if selected:
            self._toggle_index(int(selected[0]))

    def _set_all(self, value: bool) -> None:
        self.checked = [value] * len(self.plan)
        self._render_plan()

    def _clear_trace(self) -> None:
        self.trace_text.configure(state=tk.NORMAL)
        self.trace_text.delete("1.0", tk.END)
        self.trace_text.configure(state=tk.DISABLED)

    def _append_trace(self, line: str) -> None:
        self.trace_text.configure(state=tk.NORMAL)
        self.trace_text.insert(tk.END, line + "\n")
        self.trace_text.see(tk.END)
        self.trace_text.configure(state=tk.DISABLED)

    # --- Actions ---

    def _start_plan(self) -> None:
        target = Path(self.target_var.get().strip()).expanduser()
        if not target.is_dir():
            messagebox.showerror("Invalid Folder", f"Folder does not exist:\n{target}")
            return

        model = self.model_var.get().strip() or "qwen2.5:7b"
        instruction = self.instruction_var.get().strip() or None
        try:
            limit = max(1, int(self.limit_var.get()))
        except (ValueError, tk.TclError):
            limit = 25

        self.plan = []
        self.checked = []
        self._render_plan()
        self._clear_trace()
        self._set_busy(True, f"Analyzing {target.name} with {model}...")

        def worker() -> None:
            try:
                plan = run_agent(
                    target_dir=target,
                    model=model,
                    instruction=instruction,
                    limit=limit,
                    on_trace=lambda line: self.after(0, lambda msg=line: self._append_trace(msg)),
                )
                self.after(0, lambda: self._on_plan_ready(plan))
            except Exception as exc:
                self.after(0, lambda err=exc: self._on_plan_error(err))

        threading.Thread(target=worker, daemon=True).start()

    def _on_plan_ready(self, plan: list[PlanItem]) -> None:
        self.plan = plan
        self.checked = [True] * len(plan)
        self._set_busy(False)
        self._render_plan()
        if not plan:
            self.status_var.set("No file changes proposed.")
            messagebox.showinfo("No Changes", "The agent did not propose any file moves.")

    def _on_plan_error(self, exc: Exception) -> None:
        self._set_busy(False, f"Error: {exc}")
        messagebox.showerror("Agent Error", str(exc))

    def _apply_selected(self) -> None:
        target = Path(self.target_var.get().strip()).expanduser()
        approved = [item for item, keep in zip(self.plan, self.checked) if keep]
        if not approved:
            return

        if not messagebox.askyesno(
            "Confirm Moves",
            f"Move/rename {len(approved)} file(s) inside:\n{target}?",
        ):
            return

        try:
            executed = execute_plan(target, approved)
        except Exception as exc:
            messagebox.showerror("Execution Error", str(exc))
            self.status_var.set(f"Execution failed: {exc}")
            return

        self.plan = []
        self.checked = []
        self._render_plan()
        self._refresh_undo_button()
        self.status_var.set(f"Moved {len(executed)} file(s). Undo log saved.")
        messagebox.showinfo("Done", f"Successfully moved {len(executed)} file(s).")

    def _undo_last_run(self) -> None:
        target = Path(self.target_var.get().strip()).expanduser()
        if not (target / UNDO_LOG_NAME).exists():
            messagebox.showinfo("Nothing to Undo", "No undo log found in this folder.")
            self._refresh_undo_button()
            return

        if not messagebox.askyesno(
            "Confirm Undo",
            f"Revert the last organization run in:\n{target}?",
        ):
            return

        try:
            undo_last_run(target)
        except Exception as exc:
            messagebox.showerror("Undo Error", str(exc))
            self.status_var.set(f"Undo failed: {exc}")
            return

        self._refresh_undo_button()
        self.status_var.set("Reverted the last run.")
        messagebox.showinfo("Undo Complete", "Files have been restored to their previous locations.")


def main() -> None:
    app = OrganizerApp()
    app.mainloop()


if __name__ == "__main__":
    main()
