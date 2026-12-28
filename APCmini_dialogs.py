# APCmini_dialogs.py

import tkinter as tk
from tkinter import messagebox, simpledialog, ttk
from APCmini_config import BACKGROUND, PANEL, WHITE, MUTED, BLUE


def center_on_parent(win, parent):
    """Centre n'importe quelle fenêtre Toplevel pile au milieu de la fenêtre principale."""
    win.update_idletasks()
    if parent is None:
        return
    try:
        parent.update_idletasks()
        pw = parent.winfo_width()
        ph = parent.winfo_height()
        px = parent.winfo_rootx()
        py = parent.winfo_rooty()

        ww = win.winfo_reqwidth()
        wh = win.winfo_reqheight()

        x = px + (pw - ww) // 2
        y = py + (ph - wh) // 2
        win.geometry(f"+{max(0, x)}+{max(0, y)}")
    except tk.TclError:
        pass


def _custom_modal(parent, title, message, buttons, icon_color="#38bdf8", icon_text="ℹ", input_mode=None, initialvalue="", minvalue=None, maxvalue=None):
    root = parent or tk._default_root
    dlg = tk.Toplevel(root)
    dlg.title(title)
    dlg.configure(bg=PANEL, padx=20, pady=16, highlightthickness=2, highlightbackground=icon_color)
    dlg.resizable(False, False)
    if root is not None:
        dlg.transient(root)

    result = {"value": None}

    header = tk.Frame(dlg, bg=PANEL)
    header.pack(fill="x", pady=(0, 12))

    tk.Label(
        header, text=icon_text, bg=PANEL, fg=icon_color,
        font=("Segoe UI", 18, "bold"), width=2
    ).pack(side="left", padx=(0, 10))

    tk.Label(
        header, text=message, bg=PANEL, fg=WHITE,
        font=("Segoe UI", 10), justify="left", wraplength=380
    ).pack(side="left", fill="x", expand=True)

    entry_var = tk.StringVar(value="" if initialvalue is None else str(initialvalue))
    entry = None
    if input_mode is not None:
        entry = tk.Entry(
            dlg, textvariable=entry_var, font=("Segoe UI", 11, "bold"),
            bg="#111827", fg=WHITE, insertbackground=WHITE, relief="solid", bd=1, width=32
        )
        entry.pack(fill="x", pady=(0, 14))

    btn_frame = tk.Frame(dlg, bg=PANEL)
    btn_frame.pack(fill="x")

    def close_with(val):
        result["value"] = val
        dlg.destroy()

    def on_validate(_event=None):
        if input_mode is None:
            close_with(True)
            return
        raw = entry_var.get().strip()
        if input_mode == "int":
            try:
                num = int(raw)
                if (minvalue is not None and num < minvalue) or (maxvalue is not None and num > maxvalue):
                    return
                close_with(num)
            except ValueError:
                return
        else:
            close_with(raw)

    for label, val, bg_col in reversed(buttons):
        cmd = on_validate if val == "__SUBMIT__" else (lambda v=val: close_with(v))
        tk.Button(
            btn_frame, text=label, command=cmd,
            bg=bg_col, fg=WHITE, font=("Segoe UI", 10, "bold"),
            padx=14, pady=4, relief="raised", cursor="hand2"
        ).pack(side="right", padx=(6, 0))

    dlg.bind("<Return>", on_validate)
    dlg.bind("<Escape>", lambda _e: close_with(None if input_mode else False))
    dlg.protocol("WM_DELETE_WINDOW", lambda: close_with(None if input_mode else False))

    center_on_parent(dlg, root)
    dlg.grab_set()
    if entry is not None:
        entry.focus_set()
        entry.select_range(0, tk.END)
    else:
        dlg.focus_set()
    dlg.wait_window()
    return result["value"]


def install_centered_dialogs():
    """Remplace messagebox et simpledialog par des boîtes centrées sur la fenêtre principale."""
    messagebox.showinfo = lambda title, message, parent=None, **kw: _custom_modal(
        parent, title, message, [("OK", True, BLUE)], "#38bdf8", "ℹ"
    )
    messagebox.showwarning = lambda title, message, parent=None, **kw: _custom_modal(
        parent, title, message, [("OK", True, "#d97706")], "#fbbf24", "⚠"
    )
    messagebox.showerror = lambda title, message, parent=None, **kw: _custom_modal(
        parent, title, message, [("OK", True, "#dc2626")], "#f87171", "✖"
    )
    messagebox.askyesno = lambda title, message, parent=None, **kw: bool(_custom_modal(
        parent, title, message, [("Oui", True, "#16a34a"), ("Non", False, "#374151")], "#38bdf8", "?"
    ))
    messagebox.askokcancel = lambda title, message, parent=None, **kw: bool(_custom_modal(
        parent, title, message, [("OK", True, BLUE), ("Annuler", False, "#374151")], "#38bdf8", "?"
    ))
    simpledialog.askstring = lambda title, prompt, initialvalue="", parent=None, **kw: _custom_modal(
        parent, title, prompt, [("Valider", "__SUBMIT__", "#16a34a"), ("Annuler", None, "#374151")],
        "#38bdf8", "✎", input_mode="str", initialvalue=initialvalue
    )
    simpledialog.askinteger = lambda title, prompt, initialvalue=None, minvalue=None, maxvalue=None, parent=None, **kw: _custom_modal(
        parent, title, prompt, [("Valider", "__SUBMIT__", "#16a34a"), ("Annuler", None, "#374151")],
        "#38bdf8", "#", input_mode="int", initialvalue=initialvalue, minvalue=minvalue, maxvalue=maxvalue
    )
