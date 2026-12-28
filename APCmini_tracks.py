# APCmini_tracks.py

from APCmini_config import TRACKS

def set_track_pan(self, track, pan):
    self.track_pan[track] = max(-1.0, min(1.0, pan))
    self.update_track_output(track)

def set_track_send(self, track, amount):
    self.track_send[track] = max(0.0, min(1.0, amount))
    self.update_track_output(track)

def set_track_delay(self, track, delay_ms):
    self.track_delay_ms[track] = max(40, min(500, int(delay_ms)))
    if self.audio_engine is not None:
        self.audio_engine.set_track_delay(track, self.track_delay_ms[track])

def set_track_reverb(self, track, amount):
    if not hasattr(self, "track_reverb"):
        self.track_reverb = [0.0] * TRACKS
    self.track_reverb[track] = max(0.0, min(1.0, float(amount)))
    #print(f"[DEBUG REVERB] Piste {track + 1} -> {self.track_reverb[track]:.2f}")
    update_track_output(self, track)

def toggle_track_mute_old(self, track):
    self.track_muted[track] = not self.track_muted[track]
    self.update_all_volumes()
    if hasattr(self, "refresh_track_headers"):
        self.refresh_track_headers()
    if hasattr(self, "update_hardware_track_leds"):
        self.update_hardware_track_leds()

def toggle_track_solo_old(self, track):
    self.track_solo[track] = not self.track_solo[track]
    self.update_all_volumes()
    if hasattr(self, "refresh_track_headers"):
        self.refresh_track_headers()
    if hasattr(self, "update_hardware_track_leds"):
        self.update_hardware_track_leds()

def toggle_track_mute(self, track):
    self.track_muted[track] = not self.track_muted[track]
    if self.track_muted[track]:
        self.track_solo[track] = False
    self.update_all_volumes()
    if hasattr(self, "refresh_track_headers"):
        self.refresh_track_headers()
    if hasattr(self, "update_hardware_track_leds"):
        self.update_hardware_track_leds()

def toggle_track_solo(self, track):
    self.track_solo[track] = not self.track_solo[track]
    if self.track_solo[track]:
        self.track_muted[track] = False
    self.update_all_volumes()
    if hasattr(self, "refresh_track_headers"):
        self.refresh_track_headers()
    if hasattr(self, "update_hardware_track_leds"):
        self.update_hardware_track_leds()

def update_track_output(self, track):
    if self.audio_engine is None:
        return

    any_solo = any(self.track_solo)
    is_audible = (
        self.track_solo[track]
        if any_solo
        else not self.track_muted[track]
    )

    if not is_audible:
        self.audio_engine.set_track_gains(
            track,
            dry_l=0.0,
            dry_r=0.0,
            send_l=0.0,
            send_r=0.0,
            send_active=False,
            rev_l=0.0,
            rev_r=0.0,
            reverb_active=False,
        )
        return

    pan = self.track_pan[track]
    if pan < 0:
        left_pan, right_pan = 1.0, 1.0 + pan
    else:
        left_pan, right_pan = 1.0 - pan, 1.0

    dry_level = self.track_volume[track] * self.master_volume
    send_amount = self.track_send[track]
    send_level = dry_level * send_amount

    reverb_list = getattr(self, "track_reverb", [0.0] * TRACKS)
    reverb_amount = reverb_list[track]
    reverb_level = dry_level * reverb_amount

    self.audio_engine.set_track_gains(
        track,
        dry_l=dry_level * left_pan,
        dry_r=dry_level * right_pan,
        send_l=send_level * left_pan,
        send_r=send_level * right_pan,
        send_active=send_amount > 0.001,
        rev_l=reverb_level * left_pan,
        rev_r=reverb_level * right_pan,
        reverb_active=reverb_amount > 0.001,
    )


def update_all_volumes(self):
    for track in range(TRACKS):
        self.update_track_output(track)

def stop_track(self, track):
    if self.audio_engine is not None:
        self.audio_engine.stop_track(track)
