# APCmini_warp.py
import re
import numpy as np

def detect_clip_bpm(audio, samplerate, filename=""):
    """Détecte le BPM réel d'un clip en croisant les métadonnées du nom, la durée exacte et les transitoires."""
    duration_sec = (len(audio) / float(samplerate)) if (audio is not None and samplerate > 0) else 0.0

    named_bpm = None
    beats_from_name = None

    if filename:
        # Nettoie les préfixes internes (ex: P2_S1+T3_221_lead_110_Dm.wav -> lead_110_Dm)
        clean_name = re.sub(r"^(?:(?:P\d+_)?S\d+\+T\d+_)+", "", str(filename), flags=re.IGNORECASE)
        clean_name = re.sub(r"^\d+_", "", clean_name)

        # 1a. Recherche explicite "110bpm" ou "110.5 bpm"
        match_bpm = re.search(r"(\d{2,3}(?:\.\d+)?)\s*bpm", clean_name, re.IGNORECASE)
        if match_bpm:
            val = float(match_bpm.group(1))
            if 45.0 <= val <= 240.0:
                named_bpm = round(val, 2)
        else:
            # 1b. Recherche d'un tempo isolé entre séparateurs (ex: lead_110_Dm.wav, bass-125-Am.wav)
            for m in re.finditer(r"(?:^|[_\-\s\(\[])(\d{2,3}(?:\.\d+)?)(?=[_\-\s\)\]\.]|$)", clean_name):
                val = float(m.group(1))
                if 60.0 <= val <= 200.0:
                    named_bpm = round(val, 2)
                    break

        match_beats = re.search(r"(\d{1,3})\s*beats?", str(filename), re.IGNORECASE)
        if match_beats:
            b_cnt = int(match_beats.group(1))
            if b_cnt >= 1:
                beats_from_name = b_cnt
        else:
            match_bars = re.search(r"(\d{1,2})\s*(?:bars?|mes(?:ures?)?)", str(filename), re.IGNORECASE)
            if match_bars:
                bars_cnt = int(match_bars.group(1))
                if bars_cnt >= 1:
                    beats_from_name = bars_cnt * 4

    # 1. Si le nombre de temps/mesures est connu (ex: "16 Beats") ET la durée audio est valide :
    if beats_from_name is not None and duration_sec > 0.2:
        exact_bpm_from_len = (beats_from_name * 60.0) / duration_sec
        if 45.0 <= exact_bpm_from_len <= 240.0:
            if named_bpm is None:
                return round(exact_bpm_from_len, 2)
            if abs(exact_bpm_from_len - named_bpm) > 1.5:
                return round(exact_bpm_from_len, 2)
            return named_bpm

    if named_bpm is not None:
        return named_bpm

    if audio is None or len(audio) < samplerate // 2:
        return 120.0

    # 2. Analyse des transitoires par autocorrélation d'enveloppe
    max_samples = min(len(audio), int(samplerate * 30))
    mono = np.mean(audio[:max_samples], axis=1).astype(np.float32)

    hop = max(1, int(samplerate * 0.01))
    n_frames = len(mono) // hop
    if n_frames < 50:
        return 120.0

    frames = mono[: n_frames * hop].reshape(n_frames, hop)
    energy = np.sqrt(np.mean(frames * frames, axis=1))

    onset = np.maximum(0.0, np.diff(energy, prepend=energy[0]))
    onset -= np.mean(onset)
    if np.max(np.abs(onset)) < 1e-6:
        return 120.0

    env_rate = samplerate / float(hop)
    min_lag = max(1, int(round(env_rate * 60.0 / 175.0)))
    max_lag = min(len(onset) // 2, int(round(env_rate * 60.0 / 72.0)))
    if max_lag <= min_lag:
        return 120.0

    corr = np.correlate(onset, onset, mode="full")[len(onset) - 1 :]
    lags = np.arange(min_lag, max_lag + 1)
    scores = corr[lags].astype(np.float64)

    bpms = 60.0 * env_rate / lags
    weight = np.exp(-0.5 * ((np.log2(bpms / 120.0)) / 0.55) ** 2)
    best_idx = int(np.argmax(scores * weight))
    raw_bpm = float(bpms[best_idx])

    # 3. Affinage par grille musicale sur les boucles courtes (<= 20 s)
    if duration_sec <= 20.0:
        est_beats = duration_sec * (raw_bpm / 60.0)
        snapped_beats = round(est_beats)
        if snapped_beats >= 1 and abs(est_beats - snapped_beats) <= 0.25:
            snapped_bpm = snapped_beats * 60.0 / duration_sec
            if 55.0 <= snapped_bpm <= 220.0:
                return round(snapped_bpm, 2)

    return round(raw_bpm, 2)

def time_stretch_wsola(audio, samplerate, stretch_ratio, source_bpm=None, target_bpm=None):
    """
    Étire ou compresse un buffer audio stéréo sans changer le pitch (WSOLA vectorisé NumPy),
    en conservant exactement le même nombre de temps/mesures au tempo cible.
    """
    if audio is None or len(audio) == 0:
        return audio

    ratio = float(stretch_ratio)
    n_in, n_ch = audio.shape
    n_out = max(1, int(round(n_in * ratio)))

    if source_bpm and target_bpm and source_bpm > 0 and target_bpm > 0:
        src_beat_samples = (60.0 / float(source_bpm)) * float(samplerate)
        exact_beats = n_in / src_beat_samples
        nearest_beats = round(exact_beats)
        if nearest_beats >= 1 and abs(exact_beats - nearest_beats) < 0.08:
            tgt_beat_samples = (60.0 / float(target_bpm)) * float(samplerate)
            n_out = max(1, int(round(nearest_beats * tgt_beat_samples)))
            ratio = float(n_out) / float(n_in)

    if abs(ratio - 1.0) < 0.001 and n_out == n_in:
        return np.ascontiguousarray(audio, dtype=np.float32)

    win_size = int(round(samplerate * 0.055))
    if win_size % 2 != 0:
        win_size += 1
    half_win = win_size // 2
    search_radius = max(16, int(round(samplerate * 0.012)))

    if n_in <= win_size + search_radius * 2 or n_out <= win_size:
        old_idx = np.linspace(0, n_in - 1, num=n_in)
        new_idx = np.linspace(0, n_in - 1, num=n_out)
        out = np.column_stack([np.interp(new_idx, old_idx, audio[:, c]) for c in range(n_ch)])
        return np.ascontiguousarray(out, dtype=np.float32)

    window = np.hanning(win_size).astype(np.float32)[:, None]
    out = np.zeros((n_out + win_size * 2, n_ch), dtype=np.float32)

    # Premier demi-grain non atténué pour préserver l'attaque franche du temps 1
    first_win = window.copy()
    first_win[:half_win] = 1.0
    out[:win_size] += audio[:win_size] * first_win

    mono = np.ascontiguousarray(np.mean(audio, axis=1), dtype=np.float32)
    offsets = np.arange(half_win, dtype=np.intp)[None, :]
    step = 4

    out_pos = half_win
    prev_in_pos = 0
    scale_factor = float(n_in) / float(n_out)

    while out_pos < n_out:
        ideal_in = int(round(out_pos * scale_factor))
        ideal_in = max(0, min(n_in - win_size, ideal_in))

        expected_cont = prev_in_pos + half_win
        if 0 <= expected_cont <= n_in - half_win:
            ref = mono[expected_cont : expected_cont + half_win]
            s_min = max(0, ideal_in - search_radius)
            s_max = min(n_in - win_size, ideal_in + search_radius)

            cands = np.arange(s_min, s_max + 1, step, dtype=np.intp)
            if len(cands) > 1:
                segs = mono[cands[:, None] + offsets]
                norms = np.linalg.norm(segs, axis=1) + 1e-8
                scores = (segs @ ref) / norms
                best_pos = int(cands[int(np.argmax(scores))])
            else:
                best_pos = ideal_in
        else:
            best_pos = ideal_in

        out[out_pos : out_pos + win_size] += audio[best_pos : best_pos + win_size] * window
        prev_in_pos = best_pos
        out_pos += half_win

    result = np.ascontiguousarray(out[:n_out], dtype=np.float32)

    xfade = min(int(round(samplerate * 0.002)), n_out // 16)
    if xfade > 1:
        ramp_out = np.linspace(1.0, 0.0, xfade, dtype=np.float32)[:, None]
        result[-xfade:] *= ramp_out

    return result
