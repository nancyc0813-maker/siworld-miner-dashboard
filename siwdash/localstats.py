"""Network numbers from this PC's own node, for when siworld.io cannot be reached (2.0.6).

The node's service-status.json carries `cumulative_work` (sum of each block's work = 2^256 / (target + 1),
the same `work` the public explorer lists per block). Two readings at different heights give the average
work per block over that stretch, which is the expected number of hashes for one block. Block times come
from the node's own accepted-block events. Nothing is sent anywhere; this only reads local files.
"""

MIN_BLOCKS = 3      # fewer blocks than this is too noisy to show
MAX_BLOCKS = 36     # about three hours of blocks: follows difficulty changes, still smooth


def add_sample(samples, height, work, ts_ms, keep=80):
    """Append (height, cumulative_work, ts_ms) when the height is new. Returns True if added.
    A lower height (reorganisation or a reset chain) starts the list again."""
    try:
        height, work, ts_ms = int(height), int(work), int(ts_ms)
    except (TypeError, ValueError):
        return False
    if height <= 0 or work <= 0:
        return False
    if samples:
        h0, w0 = samples[-1][0], samples[-1][1]
        if height == h0:
            return False
        if height < h0 or work <= w0:
            del samples[:]
    samples.append([height, work, ts_ms])
    if len(samples) > keep:
        del samples[:len(samples) - keep]
    return True


def estimate(samples, block_times=None, interval=300, now_ms=None):
    """-> stats dict shaped like parsers.parse_mining_stats(), or None when there is not enough data.
    block_times: {height: accepted_unix_ms} from the node's events (better times than when we saw the height)."""
    if not samples or len(samples) < 2:
        return None
    last = samples[-1]
    first = None
    for s in samples:
        if last[0] - s[0] <= MAX_BLOCKS:
            first = s
            break
    if first is None or last[0] - first[0] < MIN_BLOCKS:
        return None
    dh = last[0] - first[0]
    dw = last[1] - first[1]
    if dw <= 0:
        return None
    bt = block_times or {}
    t0, t1 = bt.get(first[0]), bt.get(last[0])
    if not (t0 and t1 and t1 > t0):
        t0, t1 = first[2], last[2]
    avg = (t1 - t0) / 1000.0 / dh if t1 > t0 else None
    exp = dw / float(dh)
    interval = interval or 300
    return {
        "height": last[0],
        "tip": None,
        "expected_hashes_per_block": exp,
        "network_hashrate": exp / interval,
        "network_hashrate_observed": exp / avg if avg else None,
        "target_interval_seconds": interval,
        "average_block_seconds": avg,
        "window_blocks": dh,
        "as_of": int((now_ms or last[2]) / 1000),
        "source": "local",
    }
