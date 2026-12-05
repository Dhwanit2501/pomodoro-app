"""Generate an original two-note sine-wave cue, not a sampled recording."""
import math
from pathlib import Path
import struct
import wave

rate = 24000
with wave.open(str(Path(__file__).resolve().parents[1] / "pomodoro-chime.wav"), "wb") as out:
    out.setparams((1, 2, rate, 0, "NONE", "not compressed"))
    samples = []
    for freq in (660, 880):
        for n in range(rate // 4):
            t = n / rate
            envelope = min(1, t / .01) * (1 - t / .25) ** 2
            samples.append(struct.pack("<h", round(6000 * envelope * math.sin(2 * math.pi * freq * t))))
    out.writeframes(b"".join(samples))
