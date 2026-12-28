# tempo_clock_link.py
import os, struct, subprocess, sys, tempfile, time
from pathlib import Path

CLOCK_FILE = Path(tempfile.gettempdir()) / "gembox_mister_ed_clock.bin"
_FMT = "<QqqdIIIIII8x"
_SIZE = struct.calcsize(_FMT)
STALE_TIMEOUT_NS = 10_000_000_000

def beat_duration_ns(bpm: float, beats_per_bar: int = 4, beat_unit: int = 4) -> int:
    safe_bpm = max(40.0, min(240.0, float(bpm)))
    unit_factor = 0.5 if int(beat_unit) == 8 else 1.0
    return max(1_000_000, int(round((60_000_000_000.0 / safe_bpm) * unit_factor)))

def parse_signature(signature: str):
    try:
        num, den = str(signature).strip().split("/", 1)
        return max(1, min(16, int(num))), (8 if int(den) == 8 else 4)
    except Exception:
        return 4, 4

def _read_vals():
    if not CLOCK_FILE.is_file():
        return None
    try:
        raw = CLOCK_FILE.read_bytes()
        if len(raw) >= _SIZE:
            return list(struct.unpack(_FMT, raw[:_SIZE]))
    except OSError:
        return None
    return None

class TempoClockMaster:
    def __init__(self, bpm: float = 120.0, signature: str = "4/4", mute_slave_click: bool = True):
        self._seq = 0
        self.bpm = max(40.0, min(240.0, float(bpm)))
        self.beats_per_bar, self.beat_unit = parse_signature(signature)
        self.running = False
        self.mute_slave_click = bool(mute_slave_click)
        self.anchor_ns = time.perf_counter_ns()
        self.publish(reset_bar=True, push_bpm=False)

    def _write_raw(self, payload: bytes):
        with open(CLOCK_FILE, "r+b" if CLOCK_FILE.exists() else "w+b") as f:
            f.seek(0)
            f.write(payload)
            f.flush()

    def consume_restart_active(self) -> int:
        prev = _read_vals()
        raw = int(prev[9]) if prev else 0
        seq, bars = raw >> 4, raw & 15
        last = getattr(self, "_last_restart_seq", None)
        if last is None:
            self._last_restart_seq = seq
            return 0
        if seq > last:
            self._last_restart_seq = seq
            return max(1, bars) if bars > 0 else 1
        return 0

    def set_tempo(self, bpm: float, signature: str = None, reset_bar: bool = False):
        now = time.perf_counter_ns()
        if not reset_bar and self.running:
            old_bns = beat_duration_ns(self.bpm, self.beats_per_bar, self.beat_unit)
            elapsed = (now - self.anchor_ns) / float(old_bns)
            self.bpm = max(40.0, min(240.0, float(bpm)))
            if signature is not None:
                self.beats_per_bar, self.beat_unit = parse_signature(signature)
            new_bns = beat_duration_ns(self.bpm, self.beats_per_bar, self.beat_unit)
            self.anchor_ns = int(round(now - elapsed * new_bns))
        else:
            self.bpm = max(40.0, min(240.0, float(bpm)))
            if signature is not None:
                self.beats_per_bar, self.beat_unit = parse_signature(signature)
        self.publish(reset_bar=reset_bar, push_bpm=False)

    def set_running(self, running: bool, reset_bar: bool = True):
        self.running = bool(running)
        self.publish(reset_bar=reset_bar, push_bpm=False)

    def publish(self, reset_bar: bool = False, push_bpm: bool = False):
        now = time.perf_counter_ns()
        if reset_bar:
            self.anchor_ns = now
        prev = _read_vals()
        bpm_seq = int(prev[8]) if prev else 0
        if push_bpm:
            bpm_seq += 1
        self._seq = (self._seq | 1) + 1
        payload = struct.pack(_FMT, int(self._seq), int(self.anchor_ns), int(now), float(self.bpm), int(self.beats_per_bar), int(self.beat_unit), 1 if self.running else 0, 1 if self.mute_slave_click else 0, int(bpm_seq), int(prev[9]) if prev else 0)
        self._write_raw(payload)

    def close(self):
        try:
            self.running = False
            prev = _read_vals()
            bpm_seq = int(prev[8]) if prev else 0
            self._seq = (self._seq | 1) + 1
            self._write_raw(struct.pack(_FMT, int(self._seq), 0, 0, float(self.bpm), int(self.beats_per_bar), int(self.beat_unit), 0, 0, int(bpm_seq), int(prev[9]) if prev else 0))
        except Exception:
            pass

def trigger_bpm_sync_from_button(bpm: float, signature: str = "4/4", running: bool = False):
    m = TempoClockMaster(bpm=bpm, signature=signature, mute_slave_click=True)
    m.running = bool(running)
    m.publish(reset_bar=False, push_bpm=True)

class TempoClockFollower:
    def __init__(self):
        self._last_bpm_seq = -1

    def read(self):
        vals = _read_vals()
        if vals is None:
            return None
        seq1, anchor_ns, hb_ns, bpm, bpb, unit, running, mute_slave, bpm_seq, _ = vals
        if seq1 == 0 or (seq1 & 1):
            return None
        if hb_ns <= 0:
            return None
        now = time.perf_counter_ns()
        eff_running = bool(running) and (now - hb_ns) <= STALE_TIMEOUT_NS
        apply_bpm = int(bpm_seq) != self._last_bpm_seq
        if apply_bpm:
            self._last_bpm_seq = int(bpm_seq)
        bns = beat_duration_ns(bpm, bpb, unit)
        elapsed = max(0.0, (now - anchor_ns) / float(bns))
        return {"bpm": float(bpm), "beats_per_bar": int(bpb), "beat_unit": int(unit), "signature": f"{int(bpb)}/{int(unit)}", "running": eff_running, "mute_slave_click": bool(mute_slave), "apply_bpm": bool(apply_bpm), "beat_num": (int(elapsed) % max(1, int(bpb))) + 1, "beat_phase": float(elapsed - int(elapsed)), "anchor_ns": int(anchor_ns), "beat_ns": int(bns)}

    def request_restart_active(self, bars: int = 0) -> bool:
        snap = self.read()
        if snap is None:
            return False
        vals = _read_vals()
        if vals is None:
            return False
        cur_seq = int(vals[9]) >> 4
        b = max(0, min(15, int(bars)))
        vals[9] = ((cur_seq + 1) << 4) | b
        try:
            with open(CLOCK_FILE, "r+b") as f:
                f.seek(0)
                f.write(struct.pack(_FMT, *vals))
                f.flush()
            return True
        except OSError:
            return False

    def close(self):
        pass

def focus_existing_guit_amp() -> bool:
    if os.name != "nt":
        return False
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    found = []
    WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    buf = ctypes.create_unicode_buffer(256)
    def _cb(hwnd, _lp):
        if user32.IsWindowVisible(hwnd):
            n = user32.GetWindowTextW(hwnd, buf, 256)
            if n > 0 and "Guit" in buf.value and "Mister Ed" in buf.value:
                found.append(hwnd)
                return False
        return True
    user32.EnumWindows(WNDENUMPROC(_cb), 0)
    if not found:
        return False
    hwnd = found[0]
    user32.ShowWindow(hwnd, 9 if user32.IsIconic(hwnd) else 5)
    fg = user32.GetForegroundWindow()
    cur_tid = ctypes.windll.kernel32.GetCurrentThreadId()
    fg_tid = user32.GetWindowThreadProcessId(fg, None) if fg else 0
    if fg_tid and fg_tid != cur_tid:
        user32.AttachThreadInput(fg_tid, cur_tid, True)
    user32.BringWindowToTop(hwnd)
    user32.SetForegroundWindow(hwnd)
    if fg_tid and fg_tid != cur_tid:
        user32.AttachThreadInput(fg_tid, cur_tid, False)
    return True

def launch_guit_amp(target_path):
    if focus_existing_guit_amp():
        return None
    path = Path(target_path).expanduser().resolve()
    if not path.is_file():
        raise FileNotFoundError(str(path))
    cmd = [str(path)] if path.suffix.lower() == ".exe" else [sys.executable, str(path)]
    flags = (getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) | getattr(subprocess, "DETACHED_PROCESS", 0)) if os.name == "nt" else 0
    return subprocess.Popen(cmd, cwd=str(path.parent), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=flags, close_fds=True)
