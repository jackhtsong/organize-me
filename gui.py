#!/usr/bin/env python3
"""Minimal flat dark-gray monospace desktop GUI (Tkinter) for the Folder Organizer Agent."""

import sys
import threading
from pathlib import Path
from typing import Callable, Optional

try:
    import tkinter as tk
    from tkinter import font as tkfont
    from tkinter import messagebox, ttk
except ImportError as exc:
    ver = f"{sys.version_info.major}.{sys.version_info.minor}"
    print(
        f"tkinter is not available in this python ({ver}) installation.\n"
        f"on macos with homebrew, install it with:\n"
        f"  brew install python-tk@{ver}\n"
        f"original error: {exc}",
        file=sys.stderr,
    )
    sys.exit(1)

from organizer.agent import PlanItem, run_agent
from organizer.executor import UNDO_LOG_NAME, execute_plan, undo_last_run

DEFAULT_MODEL = "qwen2.5:7b"
DUMMY_TAG = "__dummy__"

# Uniform flat dark-gray palette (no borders, no highlight bars)
BG = "#1E1E1E"
INPUT_BG = "#2A2A2A"
TEXT = "#E6E6E6"
MUTED = "#8A8A8A"
DISABLED_FG = "#505050"

FONT_CANDIDATES = (
    "JetBrains Mono",
    "SF Mono",
    "SFMono-Regular",
    "Menlo",
    "Monaco",
    "Courier",
)


def _pick_mono_family(root: tk.Tk) -> str:
    available = {f.lower(): f for f in tkfont.families(root)}
    for name in FONT_CANDIDATES:
        if name.lower() in available:
            return available[name.lower()]
    return "Menlo"


def _list_subdirs(path: Path) -> list[Path]:
    try:
        return sorted(
            (p for p in path.iterdir() if not p.name.startswith(".") and p.is_dir()),
            key=lambda p: p.name.lower(),
        )
    except OSError:
        return []


def _has_subdirs(path: Path) -> bool:
    try:
        return any(not p.name.startswith(".") and p.is_dir() for p in path.iterdir())
    except OSError:
        return False


class FlatButton(tk.Label):
    """Borderless flat text button with no background highlight."""

    def __init__(
        self,
        parent: tk.Widget,
        text: str,
        command: Callable[[], None],
        font: tuple[str, int],
        padx: int = 10,
        pady: int = 4,
    ) -> None:
        self._command = command
        self._enabled = True

        super().__init__(
            parent,
            text=text.lower(),
            bg=BG,
            fg=TEXT,
            font=font,
            padx=padx,
            pady=pady,
            cursor="hand2",
        )
        self.bind("<Button-1>", self._on_click)

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = enabled
        if enabled:
            self.configure(fg=TEXT, cursor="hand2")
        else:
            self.configure(fg=DISABLED_FG, cursor="arrow")

    def _on_click(self, _event: tk.Event) -> None:
        if self._enabled:
            self._command()


class OrganizerApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("folder organizer")
        self.geometry("840x580")
        self.minsize(640, 440)
        self.configure(bg=BG)

        family = _pick_mono_family(self)
        self.font_ui = (family, 12)
        self.font_small = (family, 11)

        self.selected_dir: Path = Path.home()
        self.plan: list[PlanItem] = []
        self.checked: list[bool] = []
        self._busy = False
        self._node_paths: dict[str, Path] = {}

        self._configure_flat_styles()
        self._build_tabs_header()

        self.body = tk.Frame(self, bg=BG)
        self.body.pack(fill=tk.BOTH, expand=True, padx=18, pady=(10, 18))

        self.browse_tab = tk.Frame(self.body, bg=BG)
        self.plan_tab = tk.Frame(self.body, bg=BG)

        self._build_browse_tab()
        self._build_plan_tab()
        self._show_tab("browse")

    def _configure_flat_styles(self) -> None:
        style = ttk.Style(self)
        style.theme_use("clam")

        # Folder tree: no highlight bar or border, selected folder turns bright text
        style.configure(
            "Folder.Treeview",
            background=BG,
            fieldbackground=BG,
            foreground=MUTED,
            borderwidth=0,
            bordercolor=BG,
            lightcolor=BG,
            darkcolor=BG,
            focuscolor=BG,
            relief="flat",
            rowheight=26,
            font=self.font_ui,
        )
        style.map(
            "Folder.Treeview",
            background=[("selected", BG)],
            foreground=[("selected", TEXT)],
            bordercolor=[("focus", BG)],
            lightcolor=[("focus", BG)],
            darkcolor=[("focus", BG)],
        )
        style.layout("Folder.Treeview", [("Treeview.treearea", {"sticky": "nswe"})])
        style.layout(
            "Folder.Treeview.Item",
            [
                (
                    "Treeitem.padding",
                    {
                        "sticky": "nswe",
                        "children": [
                            ("Treeitem.indicator", {"side": "left", "sticky": ""}),
                            ("Treeitem.image", {"side": "left", "sticky": ""}),
                            ("Treeitem.text", {"side": "left", "sticky": ""}),
                        ],
                    },
                )
            ],
        )

        # Plan tree: no highlight bar or border at all, only [x] / [ ] toggles
        style.configure(
            "Plan.Treeview",
            background=BG,
            fieldbackground=BG,
            foreground=TEXT,
            borderwidth=0,
            bordercolor=BG,
            lightcolor=BG,
            darkcolor=BG,
            focuscolor=BG,
            relief="flat",
            rowheight=26,
            font=self.font_ui,
        )
        style.map(
            "Plan.Treeview",
            background=[("selected", BG)],
            foreground=[("selected", TEXT)],
            bordercolor=[("focus", BG)],
            lightcolor=[("focus", BG)],
            darkcolor=[("focus", BG)],
        )
        style.configure(
            "Plan.Treeview.Heading",
            background=BG,
            foreground=MUTED,
            borderwidth=0,
            relief="flat",
            font=self.font_small,
            padding=(4, 6),
        )
        style.map(
            "Plan.Treeview.Heading",
            background=[("active", BG)],
            foreground=[("active", MUTED)],
        )
        style.layout("Plan.Treeview", [("Treeview.treearea", {"sticky": "nswe"})])

    def _build_tabs_header(self) -> None:
        bar = tk.Frame(self, bg=BG)
        bar.pack(fill=tk.X, padx=18, pady=(16, 4))

        self._tab_labels: dict[str, tk.Label] = {}

        for key, title in [("browse", "select folder"), ("plan", "plan")]:
            lbl = tk.Label(
                bar,
                text=title,
                bg=BG,
                fg=MUTED,
                font=self.font_ui,
                pady=4,
                cursor="hand2",
            )
            lbl.pack(side=tk.LEFT, padx=(0, 22))
            lbl.bind("<Button-1>", lambda _e, k=key: self._show_tab(k))
            self._tab_labels[key] = lbl

    def _show_tab(self, key: str) -> None:
        self.browse_tab.pack_forget()
        self.plan_tab.pack_forget()

        if key == "browse":
            self.browse_tab.pack(fill=tk.BOTH, expand=True)
        else:
            self.plan_tab.pack(fill=tk.BOTH, expand=True)

        for k in ("browse", "plan"):
            self._tab_labels[k].configure(fg=TEXT if k == key else MUTED)

    # ------------------------------------------------------------------
    # Tab 1: Folder Tree starting in Path.home()
    # ------------------------------------------------------------------

    def _build_browse_tab(self) -> None:
        self.highlighted_var = tk.StringVar(value=str(Path.home()))

        self.folder_tree = ttk.Treeview(
            self.browse_tab,
            show="tree",
            selectmode="none",
            style="Folder.Treeview",
            takefocus=False,
        )
        self.folder_tree.tag_configure("active", foreground=TEXT, background=BG)
        self.folder_tree.pack(fill=tk.BOTH, expand=True, pady=(6, 0))

        self.folder_tree.bind("<Button-1>", self._on_folder_click)

        self._selected_node_id: Optional[str] = None
        home = Path.home()
        root_id = self._insert_folder("", home, open_node=True)
        self._populate_children(root_id)
        self._set_selected_node(root_id)

        footer = tk.Frame(self.browse_tab, bg=BG)
        footer.pack(fill=tk.X, pady=(12, 0))

        tk.Label(
            footer,
            textvariable=self.highlighted_var,
            bg=BG,
            fg=MUTED,
            font=self.font_small,
            anchor=tk.W,
        ).pack(side=tk.LEFT, fill=tk.X, expand=True)

        self.select_btn = FlatButton(footer, text="select", command=self._select_folder, font=self.font_ui)
        self.select_btn.pack(side=tk.RIGHT)

    def _insert_folder(self, parent_id: str, path: Path, open_node: bool = False) -> str:
        label = str(path) if not parent_id else path.name
        node_id = self.folder_tree.insert(parent_id, tk.END, text=label, open=open_node)
        self._node_paths[node_id] = path
        if not open_node and _has_subdirs(path):
            self.folder_tree.insert(node_id, tk.END, text="...", tags=(DUMMY_TAG,))
        return node_id

    def _populate_children(self, node_id: str) -> None:
        children = self.folder_tree.get_children(node_id)
        if children and DUMMY_TAG in self.folder_tree.item(children[0], "tags"):
            self.folder_tree.delete(children[0])
        elif children:
            return

        path = self._node_paths.get(node_id)
        if path is None:
            return
        for subdir in _list_subdirs(path):
            self._insert_folder(node_id, subdir)

    def _set_selected_node(self, node_id: str) -> None:
        if self._selected_node_id and self.folder_tree.exists(self._selected_node_id):
            old_tags = tuple(
                t for t in self.folder_tree.item(self._selected_node_id, "tags") if t != "active"
            )
            self.folder_tree.item(self._selected_node_id, tags=old_tags)

        self._selected_node_id = node_id
        cur_tags = tuple(self.folder_tree.item(node_id, "tags"))
        if "active" not in cur_tags:
            self.folder_tree.item(node_id, tags=cur_tags + ("active",))
        if node_id in self._node_paths:
            self.highlighted_var.set(str(self._node_paths[node_id]))

    def _on_folder_click(self, event: tk.Event) -> str:
        row_id = self.folder_tree.identify_row(event.y)
        if not row_id or row_id not in self._node_paths:
            return "break"

        element = self.folder_tree.identify_element(event.x, event.y)
        if "indicator" in element:
            is_open = bool(self.folder_tree.item(row_id, "open"))
            if not is_open:
                self._populate_children(row_id)
            self.folder_tree.item(row_id, open=not is_open)
        else:
            self._set_selected_node(row_id)

        self.folder_tree.focus("")
        return "break"

    def _select_folder(self) -> None:
        node_id = self._selected_node_id
        if not node_id or node_id not in self._node_paths:
            return
        self.selected_dir = self._node_paths[node_id]
        self.selected_label_var.set(str(self.selected_dir))
        self._show_tab("plan")
        self._refresh_undo_button()
        self._start_plan()

    # ------------------------------------------------------------------
    # Tab 2: Plan, Tool Trace, Apply, and Undo
    # ------------------------------------------------------------------

    def _build_plan_tab(self) -> None:
        self.selected_label_var = tk.StringVar(value=str(self.selected_dir))
        self.instruction_var = tk.StringVar()
        self.status_var = tk.StringVar(value="select a folder to generate a plan.")

        top = tk.Frame(self.plan_tab, bg=BG)
        top.pack(fill=tk.X, pady=(6, 12))
        top.columnconfigure(1, weight=1)

        tk.Label(top, text="folder", bg=BG, fg=MUTED, font=self.font_small).grid(
            row=0, column=0, sticky=tk.W, padx=(0, 12), pady=4
        )
        tk.Label(
            top,
            textvariable=self.selected_label_var,
            bg=BG,
            fg=TEXT,
            font=self.font_small,
            anchor=tk.W,
        ).grid(row=0, column=1, sticky=tk.EW, pady=4)

        self.rerun_btn = FlatButton(
            top, text="re-run", command=self._start_plan, font=self.font_small, padx=8, pady=4
        )
        self.rerun_btn.grid(row=0, column=2, padx=(10, 0), pady=4)

        tk.Label(top, text="custom rule", bg=BG, fg=MUTED, font=self.font_small).grid(
            row=1, column=0, sticky=tk.W, padx=(0, 12), pady=4
        )
        entry_box = tk.Frame(top, bg=INPUT_BG, bd=0, highlightthickness=0)
        entry_box.grid(row=1, column=1, columnspan=2, sticky=tk.EW, pady=4)
        tk.Entry(
            entry_box,
            textvariable=self.instruction_var,
            bg=INPUT_BG,
            fg=TEXT,
            insertbackground=TEXT,
            selectbackground="#3A3A3A",
            selectforeground=TEXT,
            relief=tk.FLAT,
            bd=0,
            highlightthickness=0,
            font=self.font_ui,
        ).pack(fill=tk.X, padx=8, pady=5)

        # Plan table
        tk.Label(
            self.plan_tab,
            text="proposed plan",
            bg=BG,
            fg=MUTED,
            font=self.font_small,
            anchor=tk.W,
        ).pack(fill=tk.X, pady=(6, 4))

        columns = ("keep", "source", "destination", "reason")
        self.plan_tree = ttk.Treeview(
            self.plan_tab,
            columns=columns,
            show="headings",
            selectmode="none",
            style="Plan.Treeview",
            takefocus=False,
        )
        self.plan_tree.heading("keep", text="keep")
        self.plan_tree.heading("source", text="source")
        self.plan_tree.heading("destination", text="destination")
        self.plan_tree.heading("reason", text="reason")

        self.plan_tree.column("keep", width=55, anchor=tk.CENTER, stretch=False)
        self.plan_tree.column("source", width=190, anchor=tk.W)
        self.plan_tree.column("destination", width=230, anchor=tk.W)
        self.plan_tree.column("reason", width=260, anchor=tk.W)
        self.plan_tree.pack(fill=tk.BOTH, expand=True)
        self.plan_tree.bind("<Button-1>", self._on_plan_row_click)

        # Live tool trace
        tk.Label(
            self.plan_tab,
            text="agent tool trace",
            bg=BG,
            fg=MUTED,
            font=self.font_small,
            anchor=tk.W,
        ).pack(fill=tk.X, pady=(14, 4))

        self.trace_text = tk.Text(
            self.plan_tab,
            height=5,
            wrap=tk.WORD,
            state=tk.DISABLED,
            bg=BG,
            fg=MUTED,
            relief=tk.FLAT,
            bd=0,
            highlightthickness=0,
            font=self.font_small,
            padx=0,
            pady=2,
        )
        self.trace_text.pack(fill=tk.X)

        # Bottom bar
        bottom = tk.Frame(self.plan_tab, bg=BG)
        bottom.pack(fill=tk.X, pady=(12, 0))

        tk.Label(
            bottom,
            textvariable=self.status_var,
            bg=BG,
            fg=MUTED,
            font=self.font_small,
            anchor=tk.W,
        ).pack(side=tk.LEFT, fill=tk.X, expand=True)

        self.undo_btn = FlatButton(bottom, text="undo", command=self._undo_last_run, font=self.font_ui)
        self.undo_btn.set_enabled(False)
        self.undo_btn.pack(side=tk.RIGHT)

        self.apply_btn = FlatButton(
            bottom, text="apply selected", command=self._apply_selected, font=self.font_ui
        )
        self.apply_btn.set_enabled(False)
        self.apply_btn.pack(side=tk.RIGHT, padx=(0, 12))

    # ------------------------------------------------------------------
    # Plan Helpers & Actions
    # ------------------------------------------------------------------

    def _set_busy(self, busy: bool, status: str) -> None:
        self._busy = busy
        self.select_btn.set_enabled(not busy)
        self.rerun_btn.set_enabled(not busy)
        if busy:
            self.apply_btn.set_enabled(False)
            self.undo_btn.set_enabled(False)
        else:
            self._refresh_apply_button()
            self._refresh_undo_button()
        self.status_var.set(status.lower())

    def _refresh_apply_button(self) -> None:
        self.apply_btn.set_enabled(any(self.checked) and not self._busy)

    def _refresh_undo_button(self) -> None:
        has_undo = not self._busy and (self.selected_dir / UNDO_LOG_NAME).exists()
        self.undo_btn.set_enabled(has_undo)

    def _clear_trace(self) -> None:
        self.trace_text.configure(state=tk.NORMAL)
        self.trace_text.delete("1.0", tk.END)
        self.trace_text.configure(state=tk.DISABLED)

    def _append_trace(self, line: str) -> None:
        self.trace_text.configure(state=tk.NORMAL)
        self.trace_text.insert(tk.END, line.lower() + "\n")
        self.trace_text.see(tk.END)
        self.trace_text.configure(state=tk.DISABLED)

    def _render_plan(self) -> None:
        self.plan_tree.delete(*self.plan_tree.get_children())
        for idx, (item, keep) in enumerate(zip(self.plan, self.checked)):
            mark = "[x]" if keep else "[ ]"
            self.plan_tree.insert(
                "",
                tk.END,
                iid=str(idx),
                values=(mark, item.source, item.destination, item.reason),
            )
        self._refresh_apply_button()

    def _on_plan_row_click(self, event: tk.Event) -> str:
        row_id = self.plan_tree.identify_row(event.y)
        if not row_id:
            return "break"
        idx = int(row_id)
        self.checked[idx] = not self.checked[idx]
        item = self.plan[idx]
        mark = "[x]" if self.checked[idx] else "[ ]"
        self.plan_tree.item(row_id, values=(mark, item.source, item.destination, item.reason))
        self.plan_tree.focus("")
        self._refresh_apply_button()
        self.status_var.set(f"{sum(self.checked)} of {len(self.plan)} moves selected.")
        return "break"

    def _start_plan(self) -> None:
        if self._busy:
            return
        target = self.selected_dir
        instruction: Optional[str] = self.instruction_var.get().strip() or None

        self.plan = []
        self.checked = []
        self._render_plan()
        self._clear_trace()
        self._set_busy(True, f"running {DEFAULT_MODEL} on {target.name}...")

        def worker() -> None:
            try:
                plan = run_agent(
                    target_dir=target,
                    model=DEFAULT_MODEL,
                    instruction=instruction,
                    on_trace=lambda line: self.after(0, lambda msg=line: self._append_trace(msg)),
                )
                self.after(0, lambda: self._on_plan_ready(plan))
            except Exception as exc:
                self.after(0, lambda err=exc: self._on_plan_error(err))

        threading.Thread(target=worker, daemon=True).start()

    def _on_plan_ready(self, plan: list[PlanItem]) -> None:
        self.plan = plan
        self.checked = [True] * len(plan)
        self._render_plan()
        msg = (
            f"proposed {len(plan)} move(s). click rows to toggle, then apply selected."
            if plan
            else "no file changes proposed."
        )
        self._set_busy(False, msg)

    def _on_plan_error(self, exc: Exception) -> None:
        self._set_busy(False, f"error: {exc}")
        messagebox.showerror("agent error", str(exc).lower())

    def _apply_selected(self) -> None:
        approved = [item for item, keep in zip(self.plan, self.checked) if keep]
        if not approved:
            return
        if not messagebox.askyesno(
            "confirm moves",
            f"move/rename {len(approved)} file(s) inside:\n{self.selected_dir}?",
        ):
            return
        try:
            executed = execute_plan(self.selected_dir, approved)
        except Exception as exc:
            messagebox.showerror("execution error", str(exc).lower())
            self.status_var.set(f"execution failed: {exc}".lower())
            return

        self.plan = []
        self.checked = []
        self._render_plan()
        self._refresh_undo_button()
        self.status_var.set(f"moved {len(executed)} file(s).")

    def _undo_last_run(self) -> None:
        if not (self.selected_dir / UNDO_LOG_NAME).exists():
            self._refresh_undo_button()
            return
        if not messagebox.askyesno(
            "confirm undo",
            f"revert the last organization run in:\n{self.selected_dir}?",
        ):
            return
        try:
            undo_last_run(self.selected_dir)
        except Exception as exc:
            messagebox.showerror("undo error", str(exc).lower())
            self.status_var.set(f"undo failed: {exc}".lower())
            return

        self._refresh_undo_button()
        self.status_var.set("reverted the last run.")


def main() -> None:
    app = OrganizerApp()
    app.mainloop()


if __name__ == "__main__":
    main()
