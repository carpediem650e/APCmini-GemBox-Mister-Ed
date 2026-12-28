def beat_duration(self):
    try:
        denominator = int(self.time_signature.get().split("/")[1])
    except (ValueError, IndexError):
        denominator = 4
    return 60.0 / max(1, self.bpm.get()) * 4.0 / denominator


def beats_per_bar(self):
    try:
        numerator = int(self.time_signature.get().split("/")[0])
    except (ValueError, IndexError):
        numerator = 4
    return max(1, numerator)
