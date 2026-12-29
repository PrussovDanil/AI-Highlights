"""Descriptive features of a short mono 16 kHz reaction, without emotion labels."""
from collections.abc import Sequence


def acoustics(samples: Sequence[float]) -> list[float]:
    """Return activity, envelope spread, burst rate, periodicity and pitch spread."""
    import numpy as np

    x = np.asarray(samples, dtype=float)
    if x.ndim != 1 or not 8000 <= len(x) <= 80000 or not np.isfinite(x).all():
        raise ValueError("Expected 0.5 to 5 seconds of finite mono samples at 16 kHz")
    frames = np.lib.stride_tricks.sliding_window_view(x, 640)[::160]
    frames = frames - frames.mean(axis=1, keepdims=True)
    rms = np.sqrt(np.mean(frames ** 2, axis=1))
    reference = np.percentile(rms, 95)
    if reference < 1e-6:
        return [0.] * 5
    envelope = 20 * np.log10(np.maximum(rms / reference, .001))
    active = envelope >= -18
    # Suppress isolated excursions by smoothing over five 10 ms hops.
    mask = np.convolve(active.astype(int), np.ones(5), mode="same") >= 3
    bursts = int(mask[0]) + int(np.count_nonzero(mask[1:] & ~mask[:-1]))
    spectrum = np.fft.rfft(frames[active], n=2048, axis=1)
    ac = np.fft.irfft(np.abs(spectrum) ** 2, n=2048, axis=1)
    # Uncorrected autocorrelation estimates periodicity. Ignore unvoiced frames.
    corr = ac[:, 36:201] / np.maximum(ac[:, :1], 1e-16)
    strength = corr.max(axis=1)
    lags = corr.argmax(axis=1)[strength >= .45] + 36
    spread = 0.
    if len(lags) >= 5:
        spread = float(np.diff(np.percentile(12 * np.log2(16000 / lags), [25, 75]))[0])
    return [float(active.mean()), float(np.std(envelope)), bursts * 16000 / len(x),
            float(np.median(strength)), spread]
