# APCmini_scale.py
"""Mise à l'échelle proportionnelle globale de l'interface (MAX-Auto, 100 %, 87.5 %, 75 %)."""

import ctypes
from ctypes import wintypes
import json
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

import APCmini_config

AUTO_SCALE_KEY = "max_auto"

SCALE_CHOICES = (
    ("MAX-Auto", AUTO_SCALE_KEY),
    ("100%", 1.0),
    ("87.5%", 0.875),
    ("75%", 0.75),
)

FIXED_FACTORS = (1.0, 0.875, 0.75)
VALID_FACTORS = (AUTO_SCALE_KEY, *FIXED_FACTORS)

BASE_WIN_W = 1120
BASE_WIN_H = 980


class _RECT(ctypes.Structure):
    _fields_ = [
        ("left", wintypes.LONG),
        ("top", wintypes.LONG),
        ("right", wintypes.LONG),
        ("bottom", wintypes.LONG),
    ]


class _MONITORINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", _RECT),
        ("rcWork", _RECT),
        ("dwFlags", wintypes.DWORD),
    ]


def _get_monitor_work_area(root):
    """Retourne (left, top, right, bottom) de la zone utile (hors barre des tâches) de l'écran actif."""
    try:
        user32 = ctypes.windll.user32
        hwnd = wintypes.HWND(root.winfo_id())
        monitor = user32.MonitorFromWindow(hwnd, 2)  # MONITOR_DEFAULTTONEAREST
        if monitor:
            info = _MONITORINFO()
            info.cbSize = ctypes.sizeof(_MONITORINFO)
            if user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
                r = info.rcWork
                if (r.right - r.left) >= 320 and (r.bottom - r.top) >= 240:
                    return int(r.left), int(r.top), int(r.right), int(r.bottom)
    except Exception:
        pass
    return 0, 0, int(root.winfo_screenwidth()), max(240, int(root.winfo_screenheight()) - 48)


def _get_window_chrome_size(root):
    """Mesure les bordures système Windows (barre de titre + menu + contours)."""
    try:
        chrome_top = int(root.winfo_rooty()) - int(root.winfo_y())
        chrome_left = int(root.winfo_rootx()) - int(root.winfo_x())
        if 18 <= chrome_top <= 120 and 0 <= chrome_left <= 32:
            return chrome_left * 2, chrome_top + chrome_left
    except Exception:
        pass
    return 16, 58


def _is_auto_choice(val) -> bool:
    return isinstance(val, str) and val.strip().lower() in (AUTO_SCALE_KEY, "max-auto", "auto")


def _normalize_choice(val):
    if _is_auto_choice(val):
        return AUTO_SCALE_KEY
    try:
        num = float(val)
    except (TypeError, ValueError):
        return 1.0
    return min(FIXED_FACTORS, key=lambda x: abs(x - num))


def _format_scale_label(choice, applied_factor=None) -> str:
    if choice == AUTO_SCALE_KEY:
        if applied_factor is not None:
            return f"MAX-Auto ({applied_factor * 100.0:.1f}%)"
        return "MAX-Auto"
    for lbl, fac in SCALE_CHOICES:
        if fac != AUTO_SCALE_KEY and abs(float(fac) - float(choice)) < 0.002:
            return lbl
    pct = float(choice) * 100.0
    return f"{int(round(pct))}%" if abs(pct - round(pct)) < 0.05 else f"{pct:g}%"


def _capture_widget_baseline(widget):
    """Enregistre une seule fois les dimensions d'origine (100 %) d'un widget et de sa géométrie."""
    if hasattr(widget, "_scale_base"):
        return widget._scale_base

    base = {
        "opts": {},
        "font": None,
        "canvas_items": {},
        "pad_size": getattr(widget, "_pad_size", None),
        "mgr": None,
        "mgr_info": None,
    }

    for opt in ("font", "width", "height", "length", "padx", "pady", "bd", "highlightthickness"):
        try:
            val = widget.cget(opt)
        except tk.TclError:
            continue
        if opt == "font" and val:
            try:
                f = tkfont.Font(root=widget, font=val)
                base["font"] = {
                    "family": f.actual("family"),
                    "size": int(f.actual("size")),
                    "weight": f.actual("weight"),
                    "slant": f.actual("slant"),
                }
            except tk.TclError:
                pass
        elif opt in ("width", "height", "length", "padx", "pady", "bd", "highlightthickness"):
            try:
                num = float(str(val))
                if num > 0:
                    base["opts"][opt] = num
            except (TypeError, ValueError):
                pass

    if isinstance(widget, tk.Canvas):
        for item_id in widget.find_all():
            item_type = widget.type(item_id)
            item_data = {
                "type": item_type,
                "coords": list(widget.coords(item_id)),
                "font": None,
                "width": None,
            }
            if item_type == "text":
                try:
                    raw_f = widget.itemcget(item_id, "font")
                    if raw_f:
                        f = tkfont.Font(root=widget, font=raw_f)
                        item_data["font"] = {
                            "family": f.actual("family"),
                            "size": int(f.actual("size")),
                            "weight": f.actual("weight"),
                            "slant": f.actual("slant"),
                        }
                except tk.TclError:
                    pass
                try:
                    tw = float(widget.itemcget(item_id, "width") or 0)
                    if tw > 0:
                        item_data["width"] = tw
                except (TypeError, ValueError, tk.TclError):
                    pass
            base["canvas_items"][item_id] = item_data

    mgr = widget.winfo_manager()
    if mgr in ("pack", "grid"):
        base["mgr"] = mgr
        info = widget.pack_info() if mgr == "pack" else widget.grid_info()
        base["mgr_info"] = {
            "padx": info.get("padx", 0),
            "pady": info.get("pady", 0),
            "ipadx": info.get("ipadx", 0),
            "ipady": info.get("ipady", 0),
        }

    widget._scale_base = base
    return base


def _scale_pad_tuple(val, factor: float):
    if isinstance(val, tuple):
        return tuple(max(0, int(round(float(v) * factor))) for v in val)
    text = str(val).strip()
    if not text:
        return 0
    parts = text.split()
    if len(parts) == 2:
        return (
            max(0, int(round(float(parts[0]) * factor))),
            max(0, int(round(float(parts[1]) * factor))),
        )
    try:
        return max(0, int(round(float(parts[0]) * factor)))
    except ValueError:
        return 0


def _rescale_header_logos(app, factor: float):
    """Redimensionne proprement les deux logos d'en-tête selon le facteur choisi."""
    try:
        from PIL import Image, ImageTk
    except Exception:
        return

    logo_path = APCmini_config.BASE_DIR / "logo.png"
    if logo_path.exists() and hasattr(app, "_logo_img"):
        try:
            im = Image.open(logo_path).convert("RGBA")
            target = max(24, int(round(48 * factor)))
            im.thumbnail((target, target), Image.Resampling.LANCZOS)
            new_img = ImageTk.PhotoImage(im)
            app._logo_img = new_img
            if hasattr(app, "_logo_label") and app._logo_label.winfo_exists():
                app._logo_label.configure(image=new_img)
        except Exception:
            pass

    med_path = APCmini_config.BASE_DIR / "mister_ed_logo.png"
    if med_path.exists() and hasattr(app, "_mister_ed_logo_img"):
        try:
            im = Image.open(med_path).convert("RGBA")
            bbox = im.getbbox()
            if bbox:
                im = im.crop(bbox)
            arr = im.load()
            w, h = im.size
            for y in range(h):
                for x in range(w):
                    r, g, b, a = arr[x, y]
                    if a > 20 and r < 90 and g < 90 and b < 90:
                        arr[x, y] = (248, 250, 252, a)
            target_h = max(16, int(round(26 * factor)))
            target_w = max(1, int(round(w * (target_h / float(h)))))
            im = im.resize((target_w, target_h), Image.Resampling.LANCZOS)
            new_med = ImageTk.PhotoImage(im)
            app._mister_ed_logo_img = new_med
            if hasattr(app, "_mister_ed_label") and app._mister_ed_label.winfo_exists():
                app._mister_ed_label.configure(image=new_med)
        except Exception:
            pass


def _iter_widgets(root):
    stack = [root]
    while stack:
        w = stack.pop()
        yield w
        try:
            stack.extend(w.winfo_children())
        except tk.TclError:
            pass


def _apply_factor_to_widgets(app, factor: float):
    """Applique un facteur numérique à tous les widgets internes de l'interface."""
    root = app.root
    scroll_canvas = getattr(app, "_scroll_canvas", None)

    for widget in _iter_widgets(root):
        if widget is root or isinstance(widget, tk.Toplevel) or isinstance(widget, tk.Menu):
            continue
        _capture_widget_baseline(widget)

    char_width_factor = (factor ** 0.50) if factor < 1.0 else factor

    for widget in _iter_widgets(root):
        if (
            widget is root
            or widget is scroll_canvas
            or isinstance(widget, tk.Toplevel)
            or isinstance(widget, tk.Menu)
        ):
            continue
        base = getattr(widget, "_scale_base", None)
        if base is None:
            continue

        if base["font"] is not None:
            finfo = base["font"]
            abs_size = abs(finfo["size"])
            scaled_size = max(6, int(round(abs_size * factor)))
            if finfo["size"] < 0:
                scaled_size = -scaled_size
            try:
                widget.configure(
                    font=(finfo["family"], scaled_size, f"{finfo['weight']} {finfo['slant']}".strip())
                )
            except tk.TclError:
                pass

        is_pixel_widget = isinstance(widget, (tk.Canvas, tk.Scale, ttk.Scale, ttk.Progressbar, tk.Frame))
        for opt, orig_val in base["opts"].items():
            if opt == "width" and not is_pixel_widget:
                new_val = max(2, int(round(orig_val * char_width_factor)))
            elif opt == "height" and not is_pixel_widget:
                new_val = max(1, int(round(orig_val * factor)))
            else:
                new_val = max(1 if opt in ("width", "height", "length", "bd") else 0, int(round(orig_val * factor)))
            try:
                widget.configure(**{opt: new_val})
            except tk.TclError:
                pass

        if base["pad_size"] is not None:
            bw, bh = base["pad_size"]
            widget._pad_size = (
                max(28, int(round(bw * factor))),
                max(22, int(round(bh * factor))),
            )

        if isinstance(widget, tk.Canvas) and base["canvas_items"]:
            for item_id, idata in base["canvas_items"].items():
                if not widget.find_withtag(item_id):
                    continue
                if idata["coords"]:
                    scaled_coords = [c * factor for c in idata["coords"]]
                    try:
                        widget.coords(item_id, *scaled_coords)
                    except tk.TclError:
                        pass
                if idata["font"] is not None:
                    fi = idata["font"]
                    sz = max(6, int(round(abs(fi["size"]) * factor)))
                    try:
                        widget.itemconfigure(
                            item_id,
                            font=(fi["family"], sz, f"{fi['weight']} {fi['slant']}".strip()),
                        )
                    except tk.TclError:
                        pass
                if idata["width"] is not None:
                    try:
                        widget.itemconfigure(item_id, width=max(18, int(round(idata["width"] * factor))))
                    except tk.TclError:
                        pass

        if base["mgr"] == "pack" and base["mgr_info"] is not None:
            try:
                widget.pack_configure(
                    padx=_scale_pad_tuple(base["mgr_info"]["padx"], factor),
                    pady=_scale_pad_tuple(base["mgr_info"]["pady"], factor),
                    ipadx=_scale_pad_tuple(base["mgr_info"]["ipadx"], factor),
                    ipady=_scale_pad_tuple(base["mgr_info"]["ipady"], factor),
                )
            except tk.TclError:
                pass
        elif base["mgr"] == "grid" and base["mgr_info"] is not None:
            try:
                widget.grid_configure(
                    padx=_scale_pad_tuple(base["mgr_info"]["padx"], factor),
                    pady=_scale_pad_tuple(base["mgr_info"]["pady"], factor),
                    ipadx=_scale_pad_tuple(base["mgr_info"]["ipadx"], factor),
                    ipady=_scale_pad_tuple(base["mgr_info"]["ipady"], factor),
                )
            except tk.TclError:
                pass

    _rescale_header_logos(app, factor)

    if hasattr(app, "pad_buttons"):
        for (t, s) in list(app.pad_buttons.keys()):
            try:
                app.refresh_pad(t, s)
            except Exception:
                pass

    app._last_applied_factor = factor


def _measure_required_client_size(app, factor: float):
    """Retourne (inner_w, inner_h, extra_w, extra_h) pour le facteur courant."""
    root = app.root
    content_box = getattr(app, "content_box", None)
    root.update_idletasks()
    box_w = content_box.winfo_reqwidth() if content_box is not None else int(round(BASE_WIN_W * factor))
    box_h = content_box.winfo_reqheight() if content_box is not None else int(round(BASE_WIN_H * factor))

    pad_x = max(4, int(round(16 * factor))) * 2
    pad_y = max(2, int(round(4 * factor))) * 2
    inner_w = box_w + pad_x
    inner_h = box_h + pad_y

    sb_w = 0
    if hasattr(app, "_v_scrollbar") and app._v_scrollbar.winfo_exists():
        sb_w = max(16, app._v_scrollbar.winfo_reqwidth())

    try:
        root_border = int(float(root.cget("highlightthickness") or 0)) * 2
    except (TypeError, ValueError, tk.TclError):
        root_border = 10

    return inner_w, inner_h, sb_w + root_border, root_border


def _compute_max_auto_factor(app) -> float:
    """Calcule et met en cache par écran le facteur maximal tenant hors barre des tâches."""
    root = app.root
    work_l, work_t, work_r, work_b = _get_monitor_work_area(root)
    chrome_w, chrome_h = _get_window_chrome_size(root)
    avail_w = max(400, (work_r - work_l) - chrome_w - 4)
    avail_h = max(320, (work_b - work_t) - chrome_h - 4)

    cache = getattr(app, "_max_auto_cache", None)
    if cache is None:
        cache = {}
        app._max_auto_cache = cache
    mon_key = (avail_w, avail_h)
    if mon_key in cache:
        return cache[mon_key]

    base_dims = getattr(app, "_base_client_dims", None)
    if base_dims is None:
        if getattr(app, "_last_applied_factor", 1.0) != 1.0:
            _apply_factor_to_widgets(app, 1.0)
        base_dims = _measure_required_client_size(app, 1.0)
        app._base_client_dims = base_dims

    base_w, base_h, extra_w, extra_h = base_dims
    fit_w = avail_w / float(max(1, base_w + extra_w))
    fit_h = avail_h / float(max(1, base_h + extra_h))
    factor = round(max(0.65, min(1.35, min(fit_w, fit_h))), 3)

    _apply_factor_to_widgets(app, factor)
    cur_w, cur_h, cur_ew, cur_eh = _measure_required_client_size(app, factor)
    over_ratio = max((cur_w + cur_ew) / float(avail_w), (cur_h + cur_eh) / float(avail_h))
    if over_ratio > 1.0:
        factor = round(max(0.65, factor / (over_ratio * 1.005)), 3)

    cache[mon_key] = factor
    return factor


def _fit_window_to_content(app, factor: float):
    """Force la taille exacte de main_container, _scroll_canvas et root dans la zone utile de l'écran."""
    root = app.root
    if not root.winfo_exists():
        return
    scroll_canvas = getattr(app, "_scroll_canvas", None)
    main_container = getattr(app, "main_container", None)

    inner_w, inner_h, extra_w, extra_h = _measure_required_client_size(app, factor)

    if main_container is not None:
        main_container.pack_propagate(False)
        main_container.configure(width=inner_w, height=inner_h)

    if scroll_canvas is not None and hasattr(app, "_canvas_window"):
        scroll_canvas.bind("<Configure>", lambda _e: None)
        scroll_canvas.itemconfigure(app._canvas_window, width=inner_w, height=inner_h)
        scroll_canvas.configure(width=inner_w, height=inner_h, scrollregion=(0, 0, inner_w, inner_h))

    work_l, work_t, work_r, work_b = _get_monitor_work_area(root)
    chrome_w, chrome_h = _get_window_chrome_size(root)
    max_client_w = max(400, (work_r - work_l) - chrome_w)
    max_client_h = max(320, (work_b - work_t) - chrome_h)

    win_w = min(max_client_w, inner_w + extra_w)
    win_h = min(max_client_h, inner_h + extra_h)

    root.minsize(1, 1)
    root.maxsize(max_client_w, max_client_h)
    cur_x = max(work_l, min(root.winfo_x(), work_r - win_w - chrome_w))
    cur_y = work_t if getattr(app, "_ui_scale_choice", None) == AUTO_SCALE_KEY else max(
        work_t, min(root.winfo_y(), work_b - win_h - chrome_h)
    )
    root.geometry(f"{win_w}x{win_h}+{cur_x}+{cur_y}")
    root.minsize(win_w, min(win_h, int(round(520 * factor))))
    root.update_idletasks()


def apply_ui_scale(app, factor, save: bool = True, reveal: bool = True):
    """Applique MAX-Auto ou un palier fixe (1.0, 0.875, 0.75) fenêtre masquée, puis réaffiche d'un coup."""
    choice = _normalize_choice(factor)
    app._ui_scale_choice = choice
    root = app.root

    try:
        root.withdraw()
    except tk.TclError:
        pass

    try:
        if choice == AUTO_SCALE_KEY:
            numeric_factor = _compute_max_auto_factor(app)
        else:
            numeric_factor = float(choice)

        app._ui_scale = numeric_factor
        if getattr(app, "_last_applied_factor", None) != numeric_factor:
            _apply_factor_to_widgets(app, numeric_factor)

        menu_label = "MAX-Auto" if choice == AUTO_SCALE_KEY else _format_scale_label(choice)
        if hasattr(app, "ui_scale_var"):
            app.ui_scale_var.set(menu_label)

        status_label = _format_scale_label(choice, applied_factor=numeric_factor)
        if hasattr(app, "status"):
            app.status.config(text=f"Échelle d'affichage : {status_label}", fg="#38bdf8")

        _fit_window_to_content(app, numeric_factor)

        if save:
            try:
                cfg = APCmini_config.read_config()
                cfg["ui_scale"] = choice
                APCmini_config.CONFIG_FILE.write_text(
                    json.dumps(cfg, indent=2, ensure_ascii=False),
                    encoding="utf-8",
                )
            except Exception:
                pass
    finally:
        if reveal:
            try:
                root.deiconify()
                root.update_idletasks()
            except tk.TclError:
                pass
