"""Short-range horizontal movement relative to the background in preview clips."""
import numpy as np

FPS = 15
WIDTH, HEIGHT = 256, 144
SIDE = 64


def shifts(frames: np.ndarray) -> np.ndarray:
    """Phase correlation on left, reticle and right regions outside fixed HUD."""
    if (frames.ndim != 3 or frames.shape[1:] != (HEIGHT, WIDTH)
            or frames.dtype != np.uint8 or not 2 <= len(frames) <= 32):
        raise ValueError("Expected 2 to 32 grayscale preview frames")
    tiles = np.stack([frames[:, 36:100, x:x+SIDE] for x in (22, 96, 170)], axis=1)
    taper = np.hanning(SIDE).astype(np.float32)
    data = tiles.astype(np.float32)
    data -= data.mean(axis=(-1, -2), keepdims=True)
    spectra = np.fft.rfft2(data * taper[:, None] * taper)
    cross = spectra[1:] * spectra[:-1].conj()
    corr = np.fft.irfft2(cross / np.maximum(np.abs(cross), 1e-5))
    flat = corr.reshape(len(frames)-1, 3, -1)
    y, x = np.divmod(flat.argmax(axis=-1), SIDE)
    xy = (np.stack([x, y], axis=-1)+SIDE//2) % SIDE - SIDE//2
    return np.concatenate([xy, flat.max(axis=-1)[..., None]], axis=-1)


def central_paths(flow: np.ndarray, markers: list[list[tuple[float, float]]]) -> list[list]:
    """Follow a central marker, without assuming its identity survives occlusion."""
    if (flow.shape != (len(markers)-1, 3, 3) or not np.isfinite(flow).all()
            or any(not (0 <= x < WIDTH and 0 <= y < HEIGHT) for row in markers for x, y in row)):
        raise ValueError("Misaligned flow or invalid coordinates")
    paths = []
    for i, points in enumerate(markers):
        candidates = [(x, y) for x, y in points if abs(x-WIDTH/2) <= 42]
        if not candidates:
            continue
        if paths:
            j, a, b = paths[-1][-1]
            x, y = min(candidates, key=lambda p: (p[0]-a)**2+(p[1]-b)**2)
            if i-j <= 3 and (x-a)**2+(y-b)**2 <= 24**2*(i-j):
                paths[-1].append((i, x, y))
                continue
        x, y = min(candidates, key=lambda p: abs(p[0]-WIDTH/2))
        paths.append([(i, x, y)])

    return paths


def tracks(flow: np.ndarray, markers: list[list[tuple[float, float]]]) -> list[dict]:
    paths = central_paths(flow, markers)
    results = []
    for path in paths:
        first, last = path[0][0], path[-1][0]
        length = (last-first)/FPS
        if length < 1.5 or len(path) < .7*(last-first+1):
            continue
        differences = []
        for (i, a, _), (j, b, _) in zip(path, path[1:]):
            if j != i+1:
                continue
            # Ignore reticle. Discard weak matches and contradictory side motion.
            sides = [dx for dx, dy, strength in flow[i, ::2]
                     if strength >= .16 and 3 <= abs(dx) <= 24 and abs(dy) <= 16]
            if not sides or max(sides)-min(sides) > 6:
                continue
            differences.append(abs(b-a-sum(sides)/len(sides)))
        support = int(sum(d >= 4 for d in differences))
        span = max(x for _, x, _ in path)-min(x for _, x, _ in path)
        results.append(dict(start=first/FPS, end=last/FPS, observations=len(path),
                            comparisons=len(differences), support=support,
                            candidate=bool(span >= 10 and support >= 5
                                           and support >= .5*len(differences))))
    return results
