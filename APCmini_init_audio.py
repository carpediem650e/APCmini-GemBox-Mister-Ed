# APCmini_init_audio.py

import soundfile as sf
from collections import deque
from threading import Lock
import numpy as np
import sounddevice as sd

from APCmini_audio_devices import get_asio_input_ports, get_asio_output_ports
from APCmini_config import TRACKS

def _resolve_saved_port(saved_name, saved_index, ports, label):
    if not saved_name and saved_index is None:
        raise ValueError(f"Aucun périphérique configuré pour {label}.")
    if saved_name:
        for port in ports:
            if port.get("name") == saved_name:
                return port
    if saved_index is not None:
        try:
            index = int(saved_index)
        except (TypeError, ValueError):
            index = None
        matches = [
            port for port in ports
            if index is not None and int(port["device_index"]) == index
        ]
        if len(matches) == 1:
            return matches[0]
        if len(matches) > 1:
            raise ValueError(
                f"La sélection de {label} ne distingue pas les paires ASIO "
                f"de l'index {index}. Rouvre le setup."
            )
    raise ValueError(f"Port introuvable pour {label} : {saved_name!r}")

def _asio_zero_based_channels(port, label, expected_len=None):
    try:
        pair = tuple(int(ch) for ch in port["channels"])
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError(f"Canaux invalides pour {label}.") from exc
    if not pair or pair[0] < 1 or (expected_len and len(pair) != expected_len):
        raise ValueError(f"Sélection de canaux invalide pour {label} : {pair!r}")
    return tuple(ch - 1 for ch in pair)

def _resolve_audio_config(config):
    config = config if isinstance(config, dict) else {}
    outputs = get_asio_output_ports()

    try:
        in_count = int(config.get("audio_input_channels", 1))
    except (TypeError, ValueError):
        in_count = 1
    in_count = 1 if in_count not in (1, 2) else in_count

    from APCmini_audio_devices import get_asio_mono_input_ports
    inputs = get_asio_mono_input_ports() if in_count == 1 else get_asio_input_ports()

    clips_port = _resolve_saved_port(
        config.get("audio_device"),
        config.get("audio_device_index"),
        outputs,
        "la sortie des clips",
    )
    metro_port = _resolve_saved_port(
        config.get("metro_audio_device"),
        config.get("metro_audio_device_index"),
        outputs,
        "la sortie du métronome",
    )
    input_port = _resolve_saved_port(
        config.get("audio_input_device"),
        config.get("audio_input_device_index"),
        inputs,
        "l'entrée d'enregistrement",
    )

    is_asio = (clips_port.get("hostapi") == "ASIO")

    if is_asio:
        clips_pair = _asio_zero_based_channels(clips_port, "la sortie des clips", expected_len=2)
        metro_pair = _asio_zero_based_channels(metro_port, "la sortie du métronome", expected_len=2)
        selected_in = _asio_zero_based_channels(input_port, "l'entrée d'enregistrement")

        idx = int(clips_port["device_index"])
        if idx != int(metro_port["device_index"]) or idx != int(input_port["device_index"]):
            raise ValueError("En mode ASIO, entrées et sorties doivent appartenir au même périphérique.")

        output_channels = tuple(sorted(set(clips_pair + metro_pair)))
        return {
            "is_asio": True,
            "in_device_index": idx,
            "out_device_index": idx,
            "input_channels": selected_in,
            "output_channels": output_channels,
            "clips_pair": clips_pair,
            "metro_pair": metro_pair,
            "input_channel_count": in_count,
            "clips_name": clips_port["name"],
            "metro_name": metro_port["name"],
            "input_name": input_port["name"],
            "default_samplerate": int(clips_port.get("default_samplerate", 44100)),
        }

    # Mode WASAPI standard (PC sans ASIO : sortie stéréo 0-1 partagée)
    return {
        "is_asio": False,
        "in_device_index": int(input_port["device_index"]),
        "out_device_index": int(clips_port["device_index"]),
        "input_channels": (0,) if in_count == 1 else (0, 1),
        "output_channels": (0, 1),
        "clips_pair": (0, 1),
        "metro_pair": (0, 1),
        "input_channel_count": in_count,
        "clips_name": clips_port["name"],
        "metro_name": metro_port["name"],
        "input_name": input_port["name"],
        "default_samplerate": int(clips_port.get("default_samplerate", 44100)),
    }

class AudioEngine:
    def __init__(self, config, samplerate=None, blocksize=256):
        self.selection = _resolve_audio_config(config)
        self.samplerate = int(samplerate or self.selection["default_samplerate"])
        self.blocksize = int(blocksize)
        self._lock = Lock()
        self._stream = None

        # Durées des rampes Fade-In (15 ms) et Fade-Out (65 ms) anti-clics
        self._fade_in_samples = max(32, int(round(0.015 * self.samplerate)))
        self._fade_out_samples = max(64, int(round(0.065 * self.samplerate)))
        self._rec_latency_ms = int((config or {}).get("rec_latency_ms", 80))

        self._tracks = [
            {
                "audio": None,
                "pos": 0,
                "send_pos": 0,
                "send_delay_left": 0,
                "dry_gain": (0.8, 0.8),
                "send_gain": (0.0, 0.0),
                "reverb_gain": (0.0, 0.0),
                "reverb_active": False,
                "send_active": False,
                "delay_samples": int(0.180 * self.samplerate),
                "loop": True,
                "fade_in_pos": 0,
                "fade_out_left": 0,
                "fade_out_total": self._fade_out_samples,
            }
            for _ in range(TRACKS)
        ]
        self._metro_clicks = deque()
        self.finished_tracks = deque()
        self._metro_gain = 1.0
        self._recording = False
        self._rec_buffer = None
        self._recorded_frames = 0
        self._recording_limit_frames = None
        self._rec_target_frames = None
        self.auto_stop_requested = False
        self.input_peak = 0.0

        # Bus Reverb stéréo (Grande salle / Hall : délais longs + fort feedback)
        rev_delays_ms = (53.7, 67.3, 79.1, 93.7)
        self._rev_lines = []
        for idx, d_ms in enumerate(rev_delays_ms):
            d_len = max(64, int(round((d_ms / 1000.0) * self.samplerate)))
            d_len_r = d_len + (31 + idx * 11)
            self._rev_lines.append({
                "buf_l": np.zeros(d_len, dtype=np.float32),
                "buf_r": np.zeros(d_len_r, dtype=np.float32),
                "pos_l": 0,
                "pos_r": 0,
                "fb": 0.88 - idx * 0.015,
                "lp_l": 0.0,
                "lp_r": 0.0,
            })
        self._rev_tail_frames = 0

        out_ch = self.selection["output_channels"]
        self._clip_out_idx = tuple(out_ch.index(ch) for ch in self.selection["clips_pair"])
        self._metro_out_idx = tuple(out_ch.index(ch) for ch in self.selection["metro_pair"])

    def start(self):
        if self._stream is not None:
            return

        if self.selection["is_asio"]:
            in_set = sd.AsioSettings(channel_selectors=list(self.selection["input_channels"]))
            out_set = sd.AsioSettings(channel_selectors=list(self.selection["output_channels"]))
            extra = (in_set, out_set)
            asio_buf = int(self.blocksize) if self.blocksize in (256, 512) else 256
            stream_blocksize = asio_buf
            target_latency = asio_buf / float(self.samplerate)
        else:
            extra = None
            stream_blocksize = 1024
            target_latency = 0.06

        self._stream = sd.Stream(
            device=(self.selection["in_device_index"], self.selection["out_device_index"]),
            samplerate=self.samplerate,
            channels=(self.selection["input_channel_count"], len(self.selection["output_channels"])),
            dtype="float32",
            blocksize=stream_blocksize,
            latency=target_latency,
            extra_settings=extra,
            callback=self._callback,
        )
        self._stream.start()
        mode_tag = "ASIO" if self.selection["is_asio"] else "WASAPI"
        print(f"{mode_tag} actif ({self.samplerate} Hz, block={stream_blocksize}) | Clips: {self.selection['clips_name']}")
        print(f"{mode_tag} actif ({self.samplerate} Hz, block={self._stream.blocksize}, lat={self._stream.latency}) | Clips: {self.selection['clips_name']}")

    def close(self):
        stream = self._stream
        self._stream = None
        if stream is not None:
            try:
                if stream.active:
                    stream.stop()
                stream.close()
            except Exception:
                pass

    def get_track_progress(self, track):
        with self._lock:
            t = self._tracks[track]
            if t.get("fade_out_left", 0) > 0:
                return None
            audio = t.get("audio")
            if audio is None or len(audio) == 0:
                return None
            pos = t.get("pos", 0)
            return max(0.0, min(1.0, pos / float(len(audio))))

    def play_track(self, track, samples, delay_ms, send_amount, loop=True):
        if samples is None or len(samples) == 0:
            return
        delay_samples = int((delay_ms / 1000.0) * self.samplerate)
        with self._lock:
            t = self._tracks[track]
            t["audio"] = samples
            t["pos"] = 0
            t["loop"] = bool(loop)
            t["delay_samples"] = delay_samples
            t["send_active"] = send_amount > 0.001
            t["send_delay_left"] = delay_samples
            t["send_pos"] = 0
            t["fade_in_pos"] = 0
            t["fade_out_left"] = 0

    def stop_track(self, track):
        """Déclenche un Fade-Out doux de 65 ms avant de couper le clip (zéro clic)."""
        with self._lock:
            t = self._tracks[track]
            if t["audio"] is None:
                t["pos"] = 0
                t["send_active"] = False
                t["send_pos"] = 0
                t["send_delay_left"] = 0
                t["fade_out_left"] = 0
                return
            t["fade_out_total"] = self._fade_out_samples
            t["fade_out_left"] = self._fade_out_samples

    def set_track_gains(
        self,
        track,
        dry_l,
        dry_r,
        send_l,
        send_r,
        send_active,
        rev_l=0.0,
        rev_r=0.0,
        reverb_active=False,
    ):
        with self._lock:
            t = self._tracks[track]
            t["dry_gain"] = (float(dry_l), float(dry_r))
            t["send_gain"] = (float(send_l), float(send_r))
            t["reverb_gain"] = (float(rev_l), float(rev_r))
            t["reverb_active"] = bool(reverb_active)
            if send_active and not t["send_active"] and t["audio"] is not None:
                t["send_delay_left"] = t["delay_samples"]
                t["send_pos"] = 0
            t["send_active"] = bool(send_active)

    def set_track_delay(self, track, delay_ms):
        delay_samples = int((delay_ms / 1000.0) * self.samplerate)
        with self._lock:
            t = self._tracks[track]
            t["delay_samples"] = delay_samples
            if t["audio"] is not None and t["send_active"]:
                t["send_delay_left"] = delay_samples
                t["send_pos"] = 0

    def play_metronome_click(self, samples):
        if samples is not None and len(samples) > 0:
            with self._lock:
                self._metro_clicks.append(samples)

    def stop_metronome(self):
        with self._lock:
            self._metro_clicks.clear()

    def set_metronome_volume(self, gain):
        with self._lock:
            self._metro_gain = max(0.0, min(2.0, float(gain)))

    def get_record_progress(self):
        with self._lock:
            if not getattr(self, "_recording", False):
                return None
            limit = getattr(self, "_recording_limit_frames", None)
            if not limit or limit <= 0:
                return None
            rec = getattr(self, "_recorded_frames", 0)
            return max(0.0, min(1.0, rec / float(limit)))

    def get_track_duration_sec(self, track):
        with self._lock:
            t = self._tracks[track]
            audio = t.get("audio")
            if audio is None or len(audio) == 0:
                return None
            return len(audio) / float(self.samplerate)

    def get_record_duration_sec(self):
        with self._lock:
            limit = getattr(self, "_recording_limit_frames", None)
            if not limit or limit <= 0:
                return None
            return limit / float(self.samplerate)

    def set_rec_latency_ms(self, latency_ms):
        """Définit le nombre de millisecondes de vide à rogner au début de chaque prise."""
        with self._lock:
            self._rec_latency_ms = max(0, min(300, int(latency_ms)))

    def _get_latency_compensation_frames(self) -> int:
        ms = getattr(self, "_rec_latency_ms", None)
        if ms is None:
            try:
                import APCmini_config
                ms = int(APCmini_config.read_config().get("rec_latency_ms", 80))
            except Exception:
                ms = 80
        return int(round((float(ms) / 1000.0) * self.samplerate))

    def start_recording(self, limit_frames=None):
        comp_frames = self._get_latency_compensation_frames()
        with self._lock:
            self._rec_target_frames = int(limit_frames) if limit_frames is not None else None
            effective_limit = (int(limit_frames) + comp_frames) if limit_frames is not None else None
            alloc_frames = effective_limit if effective_limit is not None else self.samplerate * 600
            in_ch = self.selection["input_channel_count"]
            self._rec_buffer = np.zeros((alloc_frames, in_ch), dtype=np.float32)
            self._recorded_frames = 0
            self._recording_limit_frames = effective_limit
            self.auto_stop_requested = False
            self._recording = True

    def stop_recording(self):
        comp_frames = self._get_latency_compensation_frames()
        with self._lock:
            self._recording = False
            buf = self._rec_buffer
            n_frames = self._recorded_frames
            target_frames = self._rec_target_frames
            self._rec_buffer = None
            self._recorded_frames = 0
            self._rec_target_frames = None

        if buf is None or n_frames == 0:
            return np.zeros((0, self.selection["input_channel_count"]), dtype=np.float32)

        raw_take = buf[:n_frames].copy()

        # On coupe les skip_frames premières ms au début pour ramener l'attaque à t = 0
        start_idx = min(comp_frames, max(0, len(raw_take) - 1))
        trimmed = raw_take[start_idx:]

        # Calage exact sur la durée musicale demandée (LEN-REC)
        if target_frames is not None and target_frames > 0:
            if len(trimmed) > target_frames:
                trimmed = trimmed[:target_frames]
            elif len(trimmed) < target_frames:
                pad = np.zeros((target_frames - len(trimmed), trimmed.shape[1]), dtype=np.float32)
                trimmed = np.vstack((trimmed, pad))

        # Micro-fondu de 4 ms aux deux extrémités pour des boucles 100 % sans clic
        edge_len = min(len(trimmed) // 2, int(round(0.004 * self.samplerate)))
        if edge_len > 1:
            ramp_in = np.linspace(0.0, 1.0, edge_len, dtype=np.float32)[:, None]
            ramp_out = np.linspace(1.0, 0.0, edge_len, dtype=np.float32)[:, None]
            trimmed[:edge_len] *= ramp_in
            trimmed[-edge_len:] *= ramp_out

        return trimmed

    def start_mix_recording(self, wait_for_audio=True):
        """Arme la capture stéréo du bus Master (démarre dès qu'un son joue si wait_for_audio=True)."""
        with self._lock:
            self._mix_chunks = deque()
            self._mix_wait_audio = bool(wait_for_audio)
            self._mix_recording = True

    def _callback(self, indata, outdata, frames, time_info, status):
        outdata.fill(0.0)
        if len(indata) > 0:
            peak = min(1.0, float(np.max(np.abs(indata))))
            self.input_peak = max(peak, self.input_peak * 0.85)

        with self._lock:
            if self._recording and self._rec_buffer is not None:
                buf_cap = len(self._rec_buffer)
                limit = self._recording_limit_frames if self._recording_limit_frames is not None else buf_cap
                rem = min(limit, buf_cap) - self._recorded_frames
                n = max(0, min(frames, rem))
                if n > 0:
                    pos = self._recorded_frames
                    self._rec_buffer[pos:pos + n] = indata[:n]
                    self._recorded_frames += n
                if self._recorded_frames >= limit:
                    self._recording = False
                    self.auto_stop_requested = True

            # Mixe d'abord les clips + Delay + Reverb pour capturer le Master Mix sans métronome
            self._mix_tracks(outdata, frames)

            if getattr(self, "_mix_recording", False):
                out_l, out_r = self._clip_out_idx
                mix_block = np.column_stack((outdata[:, out_l], outdata[:, out_r])).copy()
                if getattr(self, "_mix_wait_audio", False):
                    if float(np.max(np.abs(mix_block))) > 1e-5:
                        self._mix_wait_audio = False
                if not getattr(self, "_mix_wait_audio", False):
                    np.clip(mix_block, -1.0, 1.0, out=mix_block)
                    self._mix_chunks.append(mix_block)

            self._mix_metro(outdata, frames)

        np.clip(outdata, -1.0, 1.0, out=outdata)

    def stop_mix_recording(self):
        """Arrête la capture Master et retourne un tableau NumPy stéréo float32."""
        with self._lock:
            self._mix_recording = False
            chunks = list(getattr(self, "_mix_chunks", []))
            self._mix_chunks = deque()
        if not chunks:
            return np.zeros((0, 2), dtype=np.float32)
        return np.vstack(chunks)

    def _mix_metro(self, outdata, frames):
        out_l, out_r = self._metro_out_idx
        gain = self._metro_gain
        offset = 0
        while offset < frames and self._metro_clicks:
            click = self._metro_clicks[0]
            count = min(frames - offset, len(click))
            if gain > 0.0:
                outdata[offset:offset + count, out_l] += click[:count, 0] * gain
                outdata[offset:offset + count, out_r] += click[:count, 1] * gain
            if count >= len(click):
                self._metro_clicks.popleft()
            else:
                self._metro_clicks[0] = click[count:]
            offset += count

    def _process_reverb_bus(self, rev_in_l, rev_in_r, outdata, frames):
        """Applique la réverbération stéréo sur le bus auxiliaire."""
        out_l, out_r = self._clip_out_idx
        wet_l = np.zeros(frames, dtype=np.float32)
        wet_r = np.zeros(frames, dtype=np.float32)

        for line in self._rev_lines:
            buf_l = line["buf_l"]
            len_l = len(buf_l)
            pos_l = line["pos_l"]
            fb = line["fb"]
            lp_l = line["lp_l"]

            idx_l = (pos_l + np.arange(frames)) % len_l
            delayed_l = buf_l[idx_l]
            damped_l = 0.72 * delayed_l + 0.28 * lp_l
            line["lp_l"] = float(damped_l[-1]) if frames > 0 else lp_l
            buf_l[idx_l] = rev_in_l + damped_l * fb
            line["pos_l"] = (pos_l + frames) % len_l
            wet_l += delayed_l

            buf_r = line["buf_r"]
            len_r = len(buf_r)
            pos_r = line["pos_r"]
            lp_r = line["lp_r"]

            idx_r = (pos_r + np.arange(frames)) % len_r
            delayed_r = buf_r[idx_r]
            damped_r = 0.72 * delayed_r + 0.28 * lp_r
            line["lp_r"] = float(damped_r[-1]) if frames > 0 else lp_r
            buf_r[idx_r] = rev_in_r + damped_r * fb
            line["pos_r"] = (pos_r + frames) % len_r
            wet_r += delayed_r

        outdata[:, out_l] += (wet_l * 0.26 + wet_r * 0.09)
        outdata[:, out_r] += (wet_r * 0.26 + wet_l * 0.09)

    def toggle_pause(self) -> bool:
        self._paused = not bool(getattr(self, "_paused", False))
        return self._paused

    def _mix_tracks(self, outdata, frames):
        if getattr(self, "_paused", False):
            return
        out_l, out_r = self._clip_out_idx
        rev_in_l = np.zeros(frames, dtype=np.float32)
        rev_in_r = np.zeros(frames, dtype=np.float32)
        has_rev_input = False

        fade_in_total = self._fade_in_samples

        for track_idx, t in enumerate(self._tracks):
            audio = t["audio"]
            if audio is None or len(audio) == 0:
                continue
            n_samples = len(audio)
            is_loop = t.get("loop", True)
            gl, gr = t["dry_gain"]
            rl, rr = t.get("reverb_gain", (0.0, 0.0))
            rev_active = t.get("reverb_active", False) and (rl > 0.0 or rr > 0.0)

            fi_pos = t.get("fade_in_pos", fade_in_total)
            fi_env = None
            if fi_pos < fade_in_total:
                fi_idx = np.minimum(fade_in_total, fi_pos + np.arange(frames))
                fi_env = (fi_idx / float(fade_in_total)).astype(np.float32)
                t["fade_in_pos"] = min(fade_in_total, fi_pos + frames)

            fo_left = t.get("fade_out_left", 0)
            fo_env = None
            stop_after_block = False
            if fo_left > 0:
                fo_total = max(1, t.get("fade_out_total", self._fade_out_samples))
                fo_idx = np.maximum(0, fo_left - np.arange(frames))
                fo_env = (fo_idx / float(fo_total)).astype(np.float32)
                new_fo = fo_left - frames
                if new_fo <= 0:
                    t["fade_out_left"] = 0
                    stop_after_block = True
                else:
                    t["fade_out_left"] = new_fo

            pos = t["pos"]
            written = 0
            finished = False
            while written < frames:
                chunk = min(frames - written, n_samples - pos)
                seg_l = audio[pos:pos + chunk, 0]
                seg_r = audio[pos:pos + chunk, 1]

                if fi_env is not None or fo_env is not None:
                    env = np.ones(chunk, dtype=np.float32)
                    if fi_env is not None:
                        env *= fi_env[written:written + chunk]
                    if fo_env is not None:
                        env *= fo_env[written:written + chunk]
                    seg_l = seg_l * env
                    seg_r = seg_r * env

                if gl > 0.0 or gr > 0.0:
                    outdata[written:written + chunk, out_l] += seg_l * gl
                    outdata[written:written + chunk, out_r] += seg_r * gr

                if rev_active:
                    rev_in_l[written:written + chunk] += seg_l * rl
                    rev_in_r[written:written + chunk] += seg_r * rr
                    has_rev_input = True

                pos += chunk
                written += chunk
                if pos >= n_samples:
                    if is_loop:
                        pos = 0
                    else:
                        finished = True
                        break
            t["pos"] = pos

            if t["send_active"] and not stop_after_block:
                sl, sr = t["send_gain"]
                if sl > 0.0 or sr > 0.0:
                    swritten = 0
                    if t["send_delay_left"] > 0:
                        skip = min(frames, t["send_delay_left"])
                        t["send_delay_left"] -= skip
                        swritten += skip
                    spos = t["send_pos"]
                    while swritten < frames:
                        if not is_loop and spos >= n_samples:
                            break
                        chunk = min(frames - swritten, n_samples - spos)
                        outdata[swritten:swritten + chunk, out_l] += audio[spos:spos + chunk, 0] * sl
                        outdata[swritten:swritten + chunk, out_r] += audio[spos:spos + chunk, 1] * sr
                        spos += chunk
                        swritten += chunk
                        if spos >= n_samples and is_loop:
                            spos = 0
                    t["send_pos"] = spos

            if stop_after_block:
                t["audio"] = None
                t["pos"] = 0
                t["send_active"] = False
                t["send_pos"] = 0
                t["send_delay_left"] = 0
            elif finished:
                t["audio"] = None
                t["pos"] = 0
                t["send_active"] = False
                self.finished_tracks.append(track_idx)

        if has_rev_input:
            self._rev_tail_frames = int(self.samplerate * 2.8)
        if self._rev_tail_frames > 0:
            self._process_reverb_bus(rev_in_l, rev_in_r, outdata, frames)
            self._rev_tail_frames = max(0, self._rev_tail_frames - frames)

def init_audio(config, samplerate=None, blocksize=256, start=True):
    engine = AudioEngine(config, samplerate=samplerate, blocksize=blocksize)
    if start:
        engine.start()
    return engine
