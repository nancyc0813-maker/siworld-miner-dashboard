"""SIP issuance and reward split, implemented from the SIWORLD whitepaper section 6
("Monetary policy and governance") and the mining page. Integer atoms (1 SIP = 1e8 atoms).
Amounts exclude transfer fees. Testnet values; confirm against siworld.io before relying on them."""

ATOMS = 10 ** 8
R0 = 3_394_524_515
EPOCH_BLOCKS = 4032
DECAY_NUM = 4_268_204_354
TAIL = 10 ** 8
MATURITY_BLOCKS = 24
HOLDER_UNLOCK_OFFSETS = (52_560, 105_120, 157_680, 210_240)


def subsidy(height):
    """Block subsidy in atoms at height h (issuance begins at height 1)."""
    if height < 1:
        return 0
    e = (height - 1) // EPOCH_BLOCKS
    r = R0
    for _ in range(e):
        nr = max(TAIL, (r * DECAY_NUM) >> 32)
        if nr == r:
            break
        r = nr
    return r


def split(height):
    s = subsidy(height)
    fund = 12 * s // 100
    pool = 3 * s // 100
    miner = s - fund - pool
    return {"subsidy": s, "dev_fund": fund, "holder_pool": pool, "miner_base": miner}


def voyager(height):
    """Voyager: 5% of miner base burned, 20% to the Holder pool, remainder (~75%) available after 24 blocks."""
    sp = split(height)
    m = sp["miner_base"]
    burn = 5 * m // 100
    to_pool = 20 * m // 100
    return dict(sp, burn=burn, voyager_to_pool=to_pool, available=m - burn - to_pool,
                available_at=height + MATURITY_BLOCKS)


def holder(height, opening_pool_atoms=0):
    sp = split(height)
    m = sp["miner_base"]
    locked_each = m * 10 // 100
    draw = opening_pool_atoms // 4032
    return dict(sp, pool_draw=draw, locked_each=locked_each,
                available=m - 4 * locked_each + draw, available_at=height + MATURITY_BLOCKS,
                unlock_heights=[height + o for o in HOLDER_UNLOCK_OFFSETS])


def next_subsidy_change(height):
    """Height where the next subsidy decrease applies, and the new subsidy."""
    h = max(height, 1)
    nxt = ((h - 1) // EPOCH_BLOCKS + 1) * EPOCH_BLOCKS + 1
    return {"height": nxt, "blocks_left": nxt - h, "subsidy": subsidy(nxt)}


def estimate(my_hps, expected_hashes_per_block, height, block_seconds=None, mode="voyager"):
    """Expected blocks for a hashrate given the network target. Statistical estimate only."""
    if not my_hps or my_hps <= 0 or not expected_hashes_per_block:
        return None
    eta = expected_hashes_per_block / my_hps
    per_day = 86400.0 / eta
    v = voyager(max(height or 1, 1))
    if str(mode or "").lower() == "holder":
        v = dict(holder(max(height or 1, 1)), burn=0, voyager_to_pool=0)
    out = {
        "seconds_per_block": eta,
        "blocks_per_day": per_day,
        "sip_per_day_available": per_day * v["available"] / ATOMS,
        "sip_per_day_burn": per_day * v["burn"] / ATOMS,
        "sip_per_day_to_pool": per_day * v["voyager_to_pool"] / ATOMS,
        "sip_per_block_available": v["available"] / ATOMS,
    }
    if block_seconds:
        out["network_share"] = min(1.0, block_seconds / eta)
    return out

# hot update test on the owner PC
