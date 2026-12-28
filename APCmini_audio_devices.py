# APCmini_audio_devices.py
import sounddevice as sd

def _get_asio_channel_pairs(channel_key, direction_label):
    result = []
    try:
        devices = sd.query_devices()
        hostapis = sd.query_hostapis()
    except Exception:
        return result

    for device_index, device in enumerate(devices):
        try:
            hostapi_name = hostapis[device["hostapi"]]["name"]
            max_channels = int(device[channel_key])
        except (KeyError, TypeError, ValueError, IndexError):
            continue

        if "asio" not in str(hostapi_name).lower() or max_channels < 1:
            continue

        for first_ch in range(1, max_channels + 1, 2):
            last_ch = first_ch + 1
            if last_ch > max_channels:
                continue
            result.append({
                "device_index": device_index,
                "name": f"{device['name']} — {direction_label} {first_ch}-{last_ch} — ASIO",
                "hostapi": "ASIO",
                "channels": (first_ch, last_ch),
                "max_channels": max_channels,
                "default_samplerate": int(device.get("default_samplerate", 44100)),
            })
    return result

def _get_wasapi_devices(channel_key, mono=False):
    """Retourne les périphériques Windows WASAPI standards (secours sans ASIO)."""
    result = []
    try:
        devices = sd.query_devices()
        hostapis = sd.query_hostapis()
    except Exception:
        return result

    for device_index, device in enumerate(devices):
        try:
            hostapi_name = hostapis[device["hostapi"]]["name"]
            max_channels = int(device[channel_key])
        except (KeyError, TypeError, ValueError, IndexError):
            continue

        if "wasapi" not in str(hostapi_name).lower() or max_channels < 1:
            continue

        ch_tuple = (1,) if mono else (1, min(2, max_channels))
        result.append({
            "device_index": device_index,
            "name": f"{device['name']} — WASAPI",
            "hostapi": "WASAPI",
            "channels": ch_tuple,
            "max_channels": max_channels,
            "default_samplerate": int(device.get("default_samplerate", 44100)),
        })
    return result

def get_asio_output_ports():
    return _get_asio_channel_pairs("max_output_channels", "sortie") + _get_wasapi_devices("max_output_channels")

def get_asio_input_ports():
    return _get_asio_channel_pairs("max_input_channels", "entrée") + _get_wasapi_devices("max_input_channels", mono=False)

def get_asio_mono_input_ports():
    result = []
    try:
        devices = sd.query_devices()
        hostapis = sd.query_hostapis()
    except Exception:
        return result

    for device_index, device in enumerate(devices):
        try:
            hostapi_name = hostapis[device["hostapi"]]["name"]
            max_channels = int(device["max_input_channels"])
        except (KeyError, TypeError, ValueError, IndexError):
            continue

        if "asio" not in str(hostapi_name).lower() or max_channels < 1:
            continue

        for ch in range(1, max_channels + 1):
            result.append({
                "device_index": device_index,
                "name": f"{device['name']} — entrée {ch} — ASIO",
                "hostapi": "ASIO",
                "channels": (ch,),
                "max_channels": max_channels,
                "default_samplerate": int(device.get("default_samplerate", 44100)),
            })
    return result + _get_wasapi_devices("max_input_channels", mono=True)
