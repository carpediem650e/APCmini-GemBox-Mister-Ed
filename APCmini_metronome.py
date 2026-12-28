from tempo_clock_link import TempoClockMaster
# ==============================================================================
# Programme          : APCmini_metronome.py
# Chef de Projet     : Mister Ed'
# Assistant en chef  : Gemini
# Rôle               : Arbitre temporel unique (horloge absolue perf_counter,
#                      clics harmoniques métronome & décompte, quantification
#                      de lancement, REC + Scène synchronisé au COUNT-IN,
#                      propagation BPM manuel aux scènes libres, Follow Actions
#                      4 pages et MIDI Clock Out).
# ==============================================================================

import tkinter as tk
import time
import numpy as np
from APCmini_config import WHITE, BLUE, GREY, RED

def _init_metronome_output(self, device_index=None):
    """Prépare les clics stéréo float32 du métronome et du décompte pour AudioEngine."""
    sample_rate = self.audio_engine.samplerate
    click_frames = int(sample_rate * 0.035)
    cd_frames = int(sample_rate * 0.055)

    def make_sample(frequency, amplitude, frames=click_frames, harmonic=0.0):
        t = np.arange(frames, dtype=np.float32)
        envelope = (1.0 - t / frames) ** 1.5
        wave = np.sin(2.0 * np.pi * frequency * t / sample_rate)
        if harmonic > 0.0:
            wave += harmonic * np.sin(4.0 * np.pi * frequency * t / sample_rate)
        wave = (amplitude * envelope * wave).astype(np.float32)
        return np.ascontiguousarray(np.column_stack((wave, wave)))

    # Métronome standard (son sec)
    self._metro_click = make_sample(1000.0, 0.30)
    self._metro_bar_click = make_sample(1500.0, 0.60)

    # Décompte d'enregistrement (son type "bip sampler" plus aigu et perçant)
    self._countdown_click = make_sample(
        1850.0, 0.55, frames=cd_frames, harmonic=0.35
    )
    self._countdown_bar_click = make_sample(
        2450.0, 0.85, frames=cd_frames, harmonic=0.45
    )

    if hasattr(self, "metro_volume"):
        self.set_metronome_volume(self.metro_volume.get())

def set_metronome_volume(self, value):
    if self.audio_engine is not None:
        self.audio_engine.set_metronome_volume(float(value) / 100.0)

def _publish_tempo_link(self, running=None, reset_bar=False):
    try:
        master = getattr(self, '_clock_master', None)
        try:
            cur_bpm = float(self.bpm.get())
        except Exception:
            cur_bpm = 120.0
        if master is None:
            master = TempoClockMaster(bpm=cur_bpm, signature='4/4', mute_slave_click=True)
            self._clock_master = master
        if running is not None:
            master.running = bool(running)
        master.set_tempo(cur_bpm, reset_bar=bool(reset_bar))
    except Exception:
        pass

def _play_metronome_click(self, is_bar=False, is_countdown=False):
    _publish_tempo_link(self, running=True, reset_bar=bool(is_bar and not is_countdown))
    if self.audio_engine is None:
        return
    if is_countdown:
        sample = (
            getattr(self, "_countdown_bar_click", self._metro_bar_click)
            if is_bar
            else getattr(self, "_countdown_click", self._metro_click)
        )
    else:
        sample = self._metro_bar_click if is_bar else self._metro_click
    self.audio_engine.play_metronome_click(sample)

def _has_active_clips(self):
    """Renvoie True si au moins un clip joue, est en attente, ou est en enregistrement/décompte."""
    active = any(s is not None for s in getattr(self, "active_scene", []))
    pending = any(s is not None for s in getattr(self, "pending_scene", []))
    recording = getattr(self, "recording", False)
    countdown = getattr(self, "recording_countdown", False)
    return active or pending or recording or countdown

def _ensure_master_loop_running(self):
    """Démarre l'arbitre temporel unique uniquement s'il est à l'arrêt."""
    if getattr(self, "_master_timer_id", None) is not None:
        return
    now = time.perf_counter()
    self._clock_origin = now
    self._clock_step = 0
    self.next_beat_time = now
    self._grid_beat = getattr(self, "_metronome_beat", 0)
    metronome_tick(self)

def _stop_master_loop_if_unused(self):
    """Arrête l'arbitre dès que rien ne joue."""
    if getattr(self, "clock_running", False) or _has_active_clips(self):
        return
    timer_id = getattr(self, "_master_timer_id", None)
    if timer_id is not None:
        try:
            self.root.after_cancel(timer_id)
        except Exception:
            pass
        self._master_timer_id = None
    self.next_beat_time = None
    self._clock_origin = None

def _ensure_clock_started(self):
    _publish_tempo_link(self, running=True, reset_bar=False)
    """Démarre l'horloge maître sans casser la phase si elle tourne déjà."""
    if getattr(self, "clock_running", False):
        return

    if getattr(self, "_master_timer_id", None) is not None:
        self.clock_running = True
        self._scene_started_beat = getattr(self, "_metronome_beat", 0)
        import APCmini_midi

        APCmini_midi.send_midi_clock_start(self)
        return

    self.clock_running = True
    self._metronome_beat = 0
    self._grid_beat = 0
    self._scene_started_beat = 0
    self._clock_origin = None
    self._clock_step = 0
    _ensure_master_loop_running(self)

    import APCmini_midi

    APCmini_midi.send_midi_clock_start(self)

def _stop_clock_if_idle(self):
    _publish_tempo_link(self, running=False, reset_bar=False)
    """Met le transport en pause dès qu'aucun clip ni décompte n'est actif."""
    if _has_active_clips(self):
        return
    if not getattr(self, "clock_running", False):
        return
    self.clock_running = False
    import APCmini_midi

    APCmini_midi.send_midi_clock_stop(self)
    _stop_master_loop_if_unused(self)

def reset_clock_counter(self, _event=None):
    """Double-clic sur le compteur : remet à zéro uniquement si aucun clip ne joue."""
    if _has_active_clips(self):
        self.status.config(
            text="Impossible de remettre le compteur à zéro pendant la lecture.",
            fg="#fbbf24",
        )
        return
    self._metronome_beat = 0
    self._grid_beat = 0
    self._scene_started_beat = None
    if hasattr(self, "reset_beat_display"):
        self.reset_beat_display()
    self.status.config(text="Compteur remis à zéro (1 | 1).", fg="#86efac")

def toggle_metronome(self):
    """Contacteur On/Off : arme ou désarme le son du métronome sans jamais démarrer seul."""
    self.metronome_on = not getattr(self, "metronome_on", False)
    if self.metronome_on:
        self.metronome_button.config(text="🔊 MÉTRO On", fg=RED, bg=GREY)
    else:
        self.metronome_button.config(text="🔇 MÉTRO Off", fg=WHITE, bg=BLUE)
        if self.audio_engine is not None:
            self.audio_engine.stop_metronome()

def on_bpm_changed(self, *args):
    """Adapte l'horloge maître, propage le BPM manuel aux scènes libres, restaure le cache et met à jour [⚡ WARP]."""
    import APCmini_pages
    import APCmini_clips
    import APCmini_pads
    from APCmini_pads import refresh_pad

    try:
        bpm_val = int(self.bpm.get())
    except (ValueError, tk.TclError):
        return

    if bpm_val < 40 or bpm_val > 240:
        return
    _publish_tempo_link(self, running=None, reset_bar=False)

    new_dur = self.beat_duration()
    old_dur = getattr(self, "_last_beat_dur", None)
    if old_dur == new_dur:
        return

    self._last_beat_dur = new_dur

    if getattr(self, "_master_timer_id", None) is not None:
        now = time.perf_counter()
        if old_dur and self.next_beat_time is not None:
            remaining_ratio = max(
                0.0, min(1.0, (self.next_beat_time - now) / old_dur)
            )
        else:
            remaining_ratio = 0.0

        try:
            self.root.after_cancel(self._master_timer_id)
        except Exception:
            pass

        self._clock_origin = now
        self._clock_step = 0
        next_delay_sec = remaining_ratio * new_dur
        self.next_beat_time = now + next_delay_sec

        delay_ms = max(1, int(round(next_delay_sec * 1000)))
        self._master_timer_id = self.root.after(
            delay_ms, lambda: metronome_tick(self)
        )

    APCmini_pages.ensure_pages_initialized(self)
    APCmini_pages._save_current_bank_scalars(self)

    target_bpm = float(bpm_val)
    cur_p = int(getattr(self, "current_page", 0))
    playing_pages = getattr(
        self, "active_page_track", [None] * len(self.active_scene)
    )

    # Propagation aux scènes libres UNIQUEMENT si le BPM a été modifié manuellement (pas par le lancement d'une scène)
    if not getattr(self, "_scene_driven_bpm_change", False):
        for p_idx in range(APCmini_pages.NUM_PAGES):
            bank = self.page_banks[p_idx]
            p_sounds = bank["sounds"]
            p_raw = bank.get("raw_sounds", p_sounds)
            bpms_list = APCmini_pads.ensure_scene_bpms(self, p_idx)
            nb_tracks = len(p_sounds)
            for s_idx in range(len(bpms_list)):
                is_scene_free = all(
                    p_sounds[t][s_idx] is None and p_raw[t][s_idx] is None
                    for t in range(nb_tracks)
                )
                if is_scene_free:
                    bpms_list[s_idx] = bpm_val

        APCmini_pads.sync_scene_bpm_widgets(self)

    unsynced_cur = 0
    unsynced_all = 0

    for p_idx in range(APCmini_pages.NUM_PAGES):
        bank = self.page_banks[p_idx]
        p_warped = bank.get("warped_pads", set())
        cache = bank.get("_warped_cache", {})
        applied = bank.get("applied_warp_bpms", {})
        clip_bpms = bank.get("clip_bpms", {})
        p_sounds = bank["sounds"]

        for t, s in p_warped:
            if p_sounds[t][s] is None:
                continue
            key = (t, s)
            cached = cache.get(key)
            src_bpm = clip_bpms.get(key)
            if (
                cached is not None
                and src_bpm is not None
                and abs(cached[0] - src_bpm) < 0.05
                and abs(cached[1] - target_bpm) < 0.1
            ):
                applied[key] = target_bpm
                p_sounds[t][s] = cached[2]
                is_trk_here = self.active_scene[t] == s and (
                    playing_pages[t] is None or int(playing_pages[t]) == p_idx
                )
                if is_trk_here and self.audio_engine is not None:
                    with self.audio_engine._lock:
                        trk = self.audio_engine._tracks[t]
                        if trk["audio"] is not None and len(cached[2]) > 0:
                            rel_pos = trk["pos"] / float(
                                max(1, len(trk["audio"]))
                            )
                            trk["audio"] = cached[2]
                            trk["pos"] = int(rel_pos * len(cached[2])) % len(
                                cached[2]
                            )
            else:
                if (
                    applied.get(key) is None
                    or abs(
                        float(applied[key])
                        - APCmini_pads.get_scene_target_bpm(
                            self, key[1], p_idx
                        )
                    )
                    >= 0.2
                ):
                    unsynced_all += 1
                    if p_idx == cur_p:
                        unsynced_cur += 1

            if p_idx == cur_p:
                refresh_pad(self, t, s)

    APCmini_clips.update_warp_buttons_state(self)

    if hasattr(self, "status"):
        if unsynced_cur > 0:
            self.status.config(
                text=f"BPM à {bpm_val} - Clique sur [⚡ WARP !] ({unsynced_cur} ici) ou [⚡ WARP ALL !] ({unsynced_all} au total).",
                fg="#fbbf24",
            )
        elif unsynced_all > 0:
            self.status.config(
                text=f"BPM à {bpm_val} - {unsynced_all} clip(s) W rouge sur les autres pages : clique sur [⚡ WARP ALL !].",
                fg="#fbbf24",
            )
        elif any(len(b.get("warped_pads", set())) > 0 for b in self.page_banks):
            self.status.config(
                text=f"BPM à {bpm_val} - Tous les clips warpés (4 pages) sont synchronisés.",
                fg="#86efac",
            )

def _start_scene_alongside_recording(self, rec_track: int, rec_scene: int, current_beat: int):
    """Démarre simultanément les clips de la scène cible au début de l'enregistrement (option REC + Scène)."""
    import APCmini_pages
    from APCmini_clips import is_clip_oneshot

    if self.audio_engine is None:
        return

    APCmini_pages.ensure_pages_initialized(self)
    target_page = int(
        getattr(self, "recording_page", getattr(self, "current_page", 0))
    )
    is_visible = int(getattr(self, "current_page", 0)) == target_page
    page_sounds = self.page_banks[target_page]["sounds"]
    nb_tracks = len(self.active_scene)
    touched_pads = set()

    for t in range(nb_tracks):
        if t == rec_track:
            continue
        snd = page_sounds[t][rec_scene]
        prev = self.active_scene[t]
        if snd is not None:
            self.stop_track(t)
            self.active_scene[t] = rec_scene
            APCmini_pages.set_track_playing_page(self, t, target_page)
            self.update_track_output(t)
            self.audio_engine.play_track(
                t,
                snd,
                delay_ms=self.track_delay_ms[t],
                send_amount=self.track_send[t],
                loop=not is_clip_oneshot(self, t, rec_scene),
            )
            if is_visible:
                if prev is not None and prev != rec_scene:
                    touched_pads.add((t, prev))
                touched_pads.add((t, rec_scene))
        elif prev is not None:
            self.stop_track(t)
            self.active_scene[t] = None
            APCmini_pages.set_track_playing_page(self, t, None)
            if is_visible:
                touched_pads.add((t, prev))

    self._last_launched_scene = rec_scene
    self._scene_started_page = target_page
    self._scene_started_beat = current_beat

    if is_visible:
        for t_pad, s_pad in touched_pads:
            self.refresh_pad(t_pad, s_pad)
        if hasattr(self, "sync_hardware_leds"):
            self.sync_hardware_leds()

def _process_countdown_beat(self, current_beat, bpb):
    """Suit l'arbitre du tempo pour compter les temps avant de lancer l'enregistrement (et la scène si REC + Scène)."""
    if getattr(self, "_countdown_waiting_bar", False):
        if (current_beat % bpb) != 0:
            if getattr(self, "metronome_on", False):
                _play_metronome_click(self, is_bar=False, is_countdown=False)
            if hasattr(self, "update_beat_display"):
                self.update_beat_display(current_beat, is_countdown=False)
            return True
        self._countdown_waiting_bar = False

    remaining = getattr(self, "_recording_count", 0)

    if remaining <= 0:
        self.recording_countdown = False
        self.recording = True
        if getattr(self, "metronome_on", False):
            _play_metronome_click(self, is_bar=True, is_countdown=False)
        if hasattr(self, "update_beat_display"):
            self.update_beat_display(current_beat, is_countdown=False)

        rec_target = getattr(self, "recording_target", None)
        self._begin_audio_recording()

        if (
            rec_target is not None
            and hasattr(self, "rec_with_scene")
            and bool(self.rec_with_scene.get())
        ):
            _start_scene_alongside_recording(
                self, rec_target[0], rec_target[1], current_beat
            )
        return True

    beat_in_bar = current_beat % bpb
    is_bar = beat_in_bar == 0

    _play_metronome_click(self, is_bar=is_bar, is_countdown=True)
    neg_bar = -((remaining - 1) // bpb + 1)
    if hasattr(self, "update_beat_display"):
        self.update_beat_display(
            current_beat,
            is_countdown=True,
            remaining=remaining,
            neg_bar=neg_bar,
        )
    if hasattr(self, "record_button"):
        self.record_button.config(text=f"Décompte : {remaining}")

    target = getattr(self, "recording_target", None)
    if target is not None and hasattr(self, "pad_buttons"):
        btn = self.pad_buttons.get(target)
        if btn is not None:
            btn.configure(bg="#ffffff" if is_bar else "#f59e0b")

    self._recording_count = remaining - 1
    return True
def _check_scene_follow_action(self, current_beat, bpb):
    """Déclenche l'enchaînement automatique de scène exactement après N mesures complètes."""
    if not bool(getattr(self, "scene_follow_enabled", False)):
        return
    if (current_beat % bpb) != 0:
        return

    import random
    import APCmini_pages
    import APCmini_pads
    from APCmini_clips import is_clip_oneshot

    APCmini_pages.ensure_pages_initialized(self)

    started_page = int(
        getattr(self, "_scene_started_page", getattr(self, "current_page", 0))
    )
    cur_displayed = int(getattr(self, "current_page", 0))

    if started_page == cur_displayed:
        follow_enabled = bool(getattr(self, "scene_follow_enabled", False))
        follow_actions = getattr(self, "scene_follow_actions", {})
        bank_sounds = self.sounds
    else:
        bank = self.page_banks[started_page]
        follow_enabled = bool(bank.get("scene_follow_enabled", False))
        follow_actions = bank.get("scene_follow_actions", {})
        bank_sounds = bank["sounds"]

    if not follow_enabled:
        return

    cur_scene = getattr(self, "_last_launched_scene", None)
    nb_tracks = len(self.active_scene)
    playing_pages = getattr(self, "active_page_track", [started_page] * nb_tracks)

    def _is_playing_on_started_page(t, s):
        return self.active_scene[t] == s and (
            playing_pages[t] is None or int(playing_pages[t]) == started_page
        )

    if cur_scene is None or not any(
        _is_playing_on_started_page(t, cur_scene) for t in range(nb_tracks)
    ):
        active_scenes = [
            self.active_scene[t]
            for t in range(nb_tracks)
            if self.active_scene[t] is not None
            and (
                playing_pages[t] is None
                or int(playing_pages[t]) == started_page
            )
        ]
        if not active_scenes:
            return
        cur_scene = max(set(active_scenes), key=active_scenes.count)
        self._last_launched_scene = cur_scene

    rule = follow_actions.get(cur_scene)
    if not rule or rule.get("action", "NONE") == "NONE":
        return

    start_beat = getattr(self, "_scene_started_beat", None)
    if start_beat is None:
        self._scene_started_beat = current_beat
        return

    aligned_start = start_beat - (start_beat % bpb)
    bars_target = int(rule.get("bars", 4))
    elapsed_bars = (current_beat - aligned_start) // bpb
    if elapsed_bars < bars_target:
        return

    act = rule["action"]
    nb_scenes = len(bank_sounds[0]) if bank_sounds else 8

    if act == "STOP":
        self._scene_started_beat = None
        panic_stop_all(self)
        return

    target_page = started_page

    if act == "NEXT":
        next_s = (cur_scene + 1) % nb_scenes
    elif act == "PREV":
        next_s = (cur_scene - 1) % nb_scenes
    elif act == "FIRST":
        next_s = 0
    elif act == "RANDOM":
        available = [
            s
            for s in range(nb_scenes)
            if any(bank_sounds[t][s] is not None for t in range(nb_tracks))
        ]
        if len(available) <= 1:
            next_s = available[0] if available else cur_scene
        else:
            history = getattr(self, "_random_scene_history", set())
            pool = [s for s in available if s != cur_scene and s not in history]
            if not pool:
                history.clear()
                pool = [s for s in available if s != cur_scene]
            next_s = random.choice(pool)
            history.add(next_s)
            self._random_scene_history = history
    elif act == "GOTO":
        next_s = max(0, min(nb_scenes - 1, int(rule.get("target", 0))))
        target_page = max(
            0,
            min(
                APCmini_pages.NUM_PAGES - 1,
                int(rule.get("target_page", started_page)),
            ),
        )
    else:
        return

    if hasattr(self, "_scheduled_actions"):
        self._scheduled_actions.clear()
    if hasattr(self, "pending_scene"):
        for t in range(nb_tracks):
            self.pending_scene[t] = None
    if hasattr(self, "pending_page"):
        for t in range(nb_tracks):
            self.pending_page[t] = None

    target_bank_sounds = self.page_banks[target_page]["sounds"]
    try:
        _fa_bpms = APCmini_pads.ensure_scene_bpms(self, target_page)
        if 0 <= next_s < len(_fa_bpms) and _fa_bpms[next_s] is not None:
            _fa_bpm = max(40, min(240, int(round(float(_fa_bpms[next_s])))))

            def _apply_follow_bpm(val=_fa_bpm):
                self._scene_driven_bpm_change = True
                try:
                    if int(round(float(self.bpm.get()))) != val:
                        self.bpm.set(val)
                except Exception:
                    self.bpm.set(val)
                finally:
                    self._scene_driven_bpm_change = False

            if hasattr(self, "root") and self.root is not None:
                self.root.after(0, _apply_follow_bpm)
            else:
                _apply_follow_bpm()
    except Exception:
        pass
    self._last_launched_scene = next_s
    self._scene_started_beat = current_beat
    self._scene_started_page = target_page

    started_count = 0
    for t in range(nb_tracks):
        snd = target_bank_sounds[t][next_s]
        if snd is not None:
            self.stop_track(t)
            self.active_scene[t] = next_s
            APCmini_pages.set_track_playing_page(self, t, target_page)
            self.update_track_output(t)
            self.audio_engine.play_track(
                t,
                snd,
                delay_ms=self.track_delay_ms[t],
                send_amount=self.track_send[t],
                loop=not is_clip_oneshot(self, t, next_s),
            )
            started_count += 1
        elif self.active_scene[t] is not None and (
            playing_pages[t] is None
            or int(playing_pages[t]) in (started_page, target_page)
        ):
            self.stop_track(t)
            self.active_scene[t] = None
            APCmini_pages.set_track_playing_page(self, t, None)

    if target_page != int(getattr(self, "current_page", 0)):
        APCmini_pages.switch_page(self, target_page, silent=True)
    else:
        for t in range(nb_tracks):
            for s in range(nb_scenes):
                self.refresh_pad(t, s)

    if hasattr(self, "status"):
        p_src = APCmini_pages.PAGE_LABELS[started_page]
        p_dst = APCmini_pages.PAGE_LABELS[target_page]
        route_txt = (
            f"{p_src}:S{cur_scene + 1} → {p_dst}:S{next_s + 1}"
            if p_src != p_dst
            else f"Page {p_src} : S{cur_scene + 1} → S{next_s + 1}"
        )
        self.status.config(
            text=f"⚡ Auto-Scène ({route_txt}) - {started_count} clip(s)",
            fg="#38bdf8",
        )

def _handle_ext_restart(self):
    _cm = getattr(self, "_clock_master", None)
    _req_bars = _cm.consume_restart_active() if _cm is not None else 0
    if _req_bars:
        _go = bool(self.rec_with_scene.get()) if hasattr(self, "rec_with_scene") else False
        _pairs = [(t, s) for t, s in enumerate(getattr(self, "active_scene", [])) if s is not None]
        if _go and _pairs:
            for _t, _s in _pairs:
                self.stop_track(_t)
            _bars = max(1, int(_req_bars))
            _bpb = max(1, int(getattr(_cm, "beats_per_bar", self.beats_per_bar())))
            _now_ns = time.perf_counter_ns()
            _anc_ns = int(getattr(_cm, "anchor_ns", _now_ns))
            _b_ns = max(1_000_000, int(round(self.beat_duration() * 1_000_000_000.0)))
            _elapsed = (_now_ns - _anc_ns) / float(_b_ns)
            _next_bar = int(_elapsed // _bpb) + 1
            if (_anc_ns + (_next_bar * _bpb) * _b_ns - _now_ns) < 15_000_000:
                _next_bar += 1
            _end_ns = _anc_ns + (_next_bar * _bpb + _bars * _bpb) * _b_ns
            _delay = max(0.001, (_end_ns - _now_ns) / 1_000_000_000.0)
            def _fire_ext_restart(pairs=_pairs):
                import APCmini_clips, APCmini_pages
                _ensure_clock_started(self)
                for _t, _s in pairs:
                    _snd = self.sounds[_t][_s]
                    if _snd is not None:
                        self.active_scene[_t] = _s
                        APCmini_pages.set_track_playing_page(self, _t)
                        self.update_track_output(_t)
                        self.audio_engine.play_track(_t, _snd, delay_ms=self.track_delay_ms[_t], send_amount=self.track_send[_t], loop=not APCmini_clips.is_clip_oneshot(self, _t, _s))
                        self.refresh_pad(_t, _s)
            self.root.after(max(1, int(round(_delay * 1000))), _fire_ext_restart)

def _poll_ext_restart(self):
    try:
        _handle_ext_restart(self)
    finally:
        if hasattr(self, "root") and self.root.winfo_exists():
            self._ext_restart_poll_id = self.root.after(25, lambda: _poll_ext_restart(self))

def metronome_tick(self):
    if getattr(self, "_ext_restart_poll_id", None) is None and hasattr(self, "root"):
        self._ext_restart_poll_id = self.root.after(25, lambda: _poll_ext_restart(self))
    _handle_ext_restart(self)
    """ARBITRE UNIQUE DU TEMPO : tourne uniquement quand des clips, un décompte ou un REC sont actifs."""
    import APCmini_pages

    self._master_timer_id = None

    bpb = self.beats_per_bar()
    current_beat = getattr(self, "_metronome_beat", 0)

    # 1. Exécute immédiatement toutes les actions quantifiées prévues pour ce beat exact
    scheduled = getattr(self, "_scheduled_actions", {})
    if scheduled:
        due_tracks = [
            t for t, item in scheduled.items() if current_beat >= item[0]
        ]
        for t in due_tracks:
            item = scheduled.pop(t)
            s = item[1]
            target_page = (
                item[2]
                if len(item) >= 3
                else int(getattr(self, "current_page", 0))
            )
            cur_p = int(getattr(self, "current_page", 0))

            if hasattr(self, "pending_scene"):
                self.pending_scene[t] = None
            if hasattr(self, "pending_page"):
                self.pending_page[t] = None

            APCmini_pages.ensure_pages_initialized(self)
            snd = self.page_banks[target_page]["sounds"][t][s]

            if snd is None:
                prev = self.active_scene[t]
                prev_page = getattr(
                    self, "active_page_track", [None] * len(self.active_scene)
                )[t]
                self.stop_track(t)
                self.active_scene[t] = None
                APCmini_pages.set_track_playing_page(self, t, None)
                if cur_p == target_page:
                    if prev is not None and (
                        prev_page is None or int(prev_page) == cur_p
                    ):
                        self.refresh_pad(t, prev)
                    self.refresh_pad(t, s)
            elif cur_p == target_page:
                self.launch_clip_now(t, s)
                self.refresh_pad(t, s)
            else:
                from APCmini_clips import is_clip_oneshot

                playing_pages = getattr(
                    self, "active_page_track", [None] * len(self.active_scene)
                )
                was_playing_there = (
                    self.active_scene[t] == s
                    and playing_pages[t] is not None
                    and int(playing_pages[t]) == target_page
                )
                self.stop_track(t)
                if was_playing_there:
                    self.active_scene[t] = None
                    APCmini_pages.set_track_playing_page(self, t, None)
                else:
                    self.active_scene[t] = s
                    APCmini_pages.set_track_playing_page(self, t, target_page)
                    self.update_track_output(t)
                    self.audio_engine.play_track(
                        t,
                        snd,
                        delay_ms=self.track_delay_ms[t],
                        send_amount=self.track_send[t],
                        loop=not is_clip_oneshot(self, t, s),
                    )
                APCmini_pages.refresh_page_buttons(self)

    # 2. Vérifie et exécute l'enchaînement automatique de scène (Follow Action) sur le début de mesure exact
    _check_scene_follow_action(self, current_beat, bpb)

    # 3. Si rien ne joue (aucun clip, aucun décompte, aucun enregistrement), on coupe tout immédiatement !
    if not getattr(self, "clock_running", False) or not _has_active_clips(
        self
    ):
        self.clock_running = False
        self.next_beat_time = None
        self._clock_origin = None
        if hasattr(self, "_scheduled_actions"):
            self._scheduled_actions.clear()
        import APCmini_midi

        APCmini_midi.send_midi_clock_stop(self)
        return

    now = time.perf_counter()
    beat_dur = self.beat_duration()

    if (
        getattr(self, "_last_beat_dur", None) != beat_dur
        or getattr(self, "_clock_origin", None) is None
    ):
        self._clock_origin = now
        self._clock_step = 0
        self._last_beat_dur = beat_dur

    handled_by_countdown = False
    if getattr(self, "recording_countdown", False):
        handled_by_countdown = _process_countdown_beat(
            self, current_beat, bpb
        )

    if not handled_by_countdown:
        is_bar = (current_beat % bpb) == 0
        if getattr(self, "metronome_on", False):
            _play_metronome_click(self, is_bar=is_bar, is_countdown=False)
        if hasattr(self, "update_beat_display"):
            self.update_beat_display(current_beat, is_countdown=False)

    self._metronome_beat = current_beat + 1
    self._grid_beat = self._metronome_beat

    # Calcul absolu du prochain temps (aucune accumulation d'erreur Tkinter)
    self._clock_step += 1
    target_time = self._clock_origin + (self._clock_step * beat_dur)
    if target_time <= now:
        missed = int((now - target_time) // beat_dur) + 1
        self._clock_step += missed
        target_time = self._clock_origin + (self._clock_step * beat_dur)

    self.next_beat_time = target_time
    delay_ms = max(1, int(round((target_time - time.perf_counter()) * 1000)))
    self._master_timer_id = self.root.after(
        delay_ms, lambda: metronome_tick(self)
    )

def _get_quantize_mode_normalized(self) -> str:
    """Lit la valeur normalisée du sélecteur de quantification."""
    raw_val = ""
    if hasattr(self, "quantize_mode"):
        try:
            raw_val = self.quantize_mode.get()
        except Exception:
            raw_val = ""
    if not raw_val and hasattr(self, "quantize_box"):
        try:
            raw_val = self.quantize_box.get()
        except Exception:
            raw_val = ""

    raw_q = str(raw_val or "1 MESURE").strip().upper()
    if raw_q in ("MESURE", "1 MESURE"):
        return "1 MESURE"
    if raw_q in ("BEAT", "TEMPS", "1 TEMPS"):
        return "1 TEMPS"
    return raw_q

def _compute_target_beat(self, q_mode: str) -> int:
    """Calcule l'index exact du prochain beat quantifié sur la grille de metronome_tick."""
    next_beat = int(getattr(self, "_metronome_beat", 1))
    bpb = self.beats_per_bar()

    if q_mode == "1 MESURE":
        rem = next_beat % bpb
        return next_beat if rem == 0 else next_beat + (bpb - rem)
    if q_mode == "2 MESURES":
        step = bpb * 2
        rem = next_beat % step
        return next_beat if rem == 0 else next_beat + (step - rem)
    if q_mode == "4 MESURES":
        step = bpb * 4
        rem = next_beat % step
        return next_beat if rem == 0 else next_beat + (step - rem)
    return next_beat

def _next_quantized_time(self):
    """Calcule l'instant horloge exact correspondant à _compute_target_beat."""
    now = time.perf_counter()
    beat_seconds = self.beat_duration()
    if self.next_beat_time is None:
        return now

    q_mode = _get_quantize_mode_normalized(self)
    if q_mode == "INSTANT":
        return now

    cur_next_beat = int(getattr(self, "_metronome_beat", 1))
    target_beat = _compute_target_beat(self, q_mode)
    delta_beats = max(0, target_beat - cur_next_beat)

    target = self.next_beat_time + (delta_beats * beat_seconds)
    while target <= now:
        target += beat_seconds
    return target

def launch_on_next_beat(self, track, scene):
    """Planifie le lancement ou l'arrêt quantifié du pad (track, scene) en mémorisant sa page d'origine."""
    import APCmini_pages
    import APCmini_pads

    target_page = int(getattr(self, "current_page", 0))
    is_empty = self.sounds[track][scene] is None

    if is_empty and self.active_scene[track] is None:
        return

    # Aligne le BPM maître sur celui de la scène du pad cliqué sans modifier les autres scènes
    _scene_bpms = APCmini_pads.ensure_scene_bpms(self, target_page)
    if 0 <= scene < len(_scene_bpms) and _scene_bpms[scene] is not None:
        _target_bpm = max(40, min(240, int(round(float(_scene_bpms[scene])))))
        self._scene_driven_bpm_change = True
        try:
            if int(round(float(self.bpm.get()))) != _target_bpm:
                self.bpm.set(_target_bpm)
        except Exception:
            self.bpm.set(_target_bpm)
        finally:
            self._scene_driven_bpm_change = False

    q_mode = _get_quantize_mode_normalized(self)
    is_grid_active = (
        getattr(self, "clock_running", False) and self.next_beat_time is not None
    )

    if not is_grid_active or q_mode == "INSTANT":
        if is_empty:
            prev = self.active_scene[track]
            prev_page = getattr(
                self, "active_page_track", [None] * len(self.active_scene)
            )[track]
            self.stop_track(track)
            self.active_scene[track] = None
            APCmini_pages.set_track_playing_page(self, track, None)
            if prev is not None and (
                prev_page is None or prev_page == target_page
            ):
                self.refresh_pad(track, prev)
            self.refresh_pad(track, scene)
        else:
            self.launch_clip_now(track, scene)
            self.refresh_pad(track, scene)

        if _has_active_clips(self):
            _ensure_clock_started(self)
        else:
            _stop_clock_if_idle(self)
        return

    if not hasattr(self, "_scheduled_actions"):
        self._scheduled_actions = {}
    if not hasattr(self, "pending_scene"):
        self.pending_scene = [None] * len(self.active_scene)
    if not hasattr(self, "pending_page"):
        self.pending_page = [None] * len(self.active_scene)

    old_job = self._scheduled_actions.pop(track, None)
    if old_job is not None:
        old_scene = old_job[1]
        old_page = old_job[2] if len(old_job) >= 3 else target_page
        self.pending_scene[track] = None
        self.pending_page[track] = None
        if old_page == target_page:
            self.refresh_pad(track, old_scene)

    target_beat = _compute_target_beat(self, q_mode)

    self.pending_scene[track] = scene
    self.pending_page[track] = target_page
    self.refresh_pad(track, scene)
    self._scheduled_actions[track] = (target_beat, scene, target_page)

def stop_all_quantized(self):
    """Arrête toutes les pistes immédiatement ou sur la prochaine quantification."""
    import APCmini_pages

    def _do_stop_all():
        if hasattr(self, "_scheduled_actions"):
            self._scheduled_actions.clear()
        if hasattr(self, "pending_scene"):
            for t in range(len(self.pending_scene)):
                self.pending_scene[t] = None
        if hasattr(self, "pending_page"):
            for t in range(len(self.pending_page)):
                self.pending_page[t] = None
        if hasattr(self, "active_page_track"):
            for t in range(len(self.active_page_track)):
                self.active_page_track[t] = None

        self.stop_all()
        _stop_clock_if_idle(self)
        APCmini_pages.refresh_page_buttons(self)
        if hasattr(self, "status"):
            self.status.config(text="⏹ Stop Q exécuté.", fg="#fbbf24")

    q_mode = _get_quantize_mode_normalized(self)
    if (
        not getattr(self, "clock_running", False)
        or self.next_beat_time is None
        or q_mode == "INSTANT"
    ):
        _do_stop_all()
        return

    target = _next_quantized_time(self)
    delay_ms = max(0, int(round((target - time.perf_counter()) * 1000)))
    self.root.after(delay_ms, _do_stop_all)

def panic_stop_all(self):
    """Arrêt d'urgence immédiat : coupe tous les clips, lancements en attente, enregistrements et le métronome."""
    import APCmini_pages

    if hasattr(self, "_scheduled_actions"):
        self._scheduled_actions.clear()

    pending = getattr(self, "_pending_launches", None)
    if isinstance(pending, dict):
        for track, job in list(pending.items()):
            after_id, _scene = job
            try:
                self.root.after_cancel(after_id)
            except Exception:
                pass
        pending.clear()

    if hasattr(self, "pending_scene"):
        for t in range(len(self.pending_scene)):
            self.pending_scene[t] = None
    if hasattr(self, "pending_page"):
        for t in range(len(self.pending_page)):
            self.pending_page[t] = None
    if hasattr(self, "active_page_track"):
        for t in range(len(self.active_page_track)):
            self.active_page_track[t] = None

    if (
        getattr(self, "recording", False)
        or getattr(self, "recording_countdown", False)
        or getattr(self, "recording_armed", False)
    ):
        self.stop_pad_recording()

    self.stop_all()
    if self.audio_engine is not None:
        self.audio_engine.stop_metronome()

    self.clock_running = False
    timer_id = getattr(self, "_master_timer_id", None)
    if timer_id is not None:
        try:
            self.root.after_cancel(timer_id)
        except Exception:
            pass
    self._master_timer_id = None
    self.next_beat_time = None
    self._clock_origin = None
    self._scene_started_beat = None

    import APCmini_midi

    APCmini_midi.send_midi_clock_stop(self)

    for t in range(len(self.active_scene)):
        for s in range(len(self.sounds[t])):
            self.refresh_pad(t, s)

    APCmini_pages.refresh_page_buttons(self)

    if hasattr(self, "status"):
        self.status.config(text="⏹ Arrêt total effectué.", fg="#f87171")

def tap_tempo(self):
    """Calcule le BPM moyen sur les 4 derniers appuis (souris, touche T ou Shift+6 MK2)."""
    now = time.perf_counter()
    taps = getattr(self, "_tap_times", [])
    if taps and (now - taps[-1]) > 2.0:
        taps = []
    taps.append(now)
    if len(taps) > 5:
        taps = taps[-5:]
    self._tap_times = taps

    if hasattr(self, "tap_btn") and self.tap_btn.winfo_exists():
        self.tap_btn.config(bg="#0284c7", fg="#ffffff")
        self.root.after(
            110,
            lambda: self.tap_btn.config(bg="#1f2937", fg="#38bdf8")
            if hasattr(self, "tap_btn") and self.tap_btn.winfo_exists()
            else None,
        )

    if len(taps) < 2:
        if hasattr(self, "status"):
            self.status.config(
                text="⏱ TAP Tempo : continue de battre la mesure (appui 1/2)...",
                fg="#38bdf8",
            )
        return

    intervals = [taps[i] - taps[i - 1] for i in range(1, len(taps))]
    avg_interval = sum(intervals) / len(intervals)
    if avg_interval <= 0:
        return

    detected_bpm = int(round(60.0 / avg_interval))
    detected_bpm = max(40, min(240, detected_bpm))
    self.bpm.set(detected_bpm)
    if hasattr(self, "on_bpm_changed"):
        self.on_bpm_changed()

    if hasattr(self, "status"):
        self.status.config(
            text=f"⏱ TAP Tempo : {detected_bpm} BPM (moyenne sur {len(intervals)} temps)",
            fg="#86efac",
        )
