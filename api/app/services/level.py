"""题目等级（难度）定义与「按比例取题」的通用工具。

5 档：容易 / 较易 / 中等 / 较难 / 困难。

比例由后台「系统设置 → 每日任务量与积分 → 难度」按学科配置：5 个数，合计 100，
``weights()`` 把它折成归一化权重。``RATIOS`` = 10/40/30/15/5 只是没配时的兜底。

三条铁律：

- 比例只作用在**新题**上（到期复习、错题重练不按比例——该复习的必须复习）；
- 配成 0 的档**整档不出**，补题时也不会拿它顶数；
- 某个档的题库空了，配额自动让给其它允许的档，不会少题。
"""

from __future__ import annotations

LEVELS = ("容易", "较易", "中等", "较难", "困难")
RATIOS = (0.10, 0.40, 0.30, 0.15, 0.05)
DEFAULT_LEVEL = "中等"

# 教材年级 → 等级。数据包里的 grade 原本是「几年级」，导入时按这张表折算难度。
GRADE_LEVEL = {1: "容易", 2: "容易", 3: "较易", 4: "中等", 5: "较难", 6: "困难"}


def normalize(value) -> str:
    """把任意输入收敛到 5 档之一，认不出来就当「中等」。"""
    text = str(value or "").strip()
    return text if text in LEVELS else DEFAULT_LEVEL


def from_grade(grade) -> str:
    try:
        return GRADE_LEVEL.get(int(grade), DEFAULT_LEVEL)
    except (TypeError, ValueError):
        return DEFAULT_LEVEL


def weights(raw) -> tuple[float, ...]:
    """把后台配的 5 个数（合计 100）折成和为 1 的权重；脏值回落 ``RATIOS``。"""
    if not isinstance(raw, (list, tuple)) or len(raw) != len(LEVELS):
        return RATIOS
    nums = []
    for value in raw:
        try:
            nums.append(max(0.0, float(value)))
        except (TypeError, ValueError):
            return RATIOS
    total = sum(nums)
    if total <= 0:
        return RATIOS
    return tuple(x / total for x in nums)


def allowed_levels(weights=None) -> tuple[str, ...]:
    """权重 > 0 的档：这些档今天可以出题。"""
    w = tuple(weights or RATIOS)
    return tuple(lv for lv, x in zip(LEVELS, w) if x > 0)


def allowed_only(pool, weights=None, attr: str = "level") -> list:
    """丢掉权重为 0 的档——配成 0 的难度当天一道都不出。"""
    keep = set(allowed_levels(weights))
    return [row for row in (pool or []) if normalize(getattr(row, attr, "")) in keep]


def allocate(n: int, weights=None) -> dict[str, int]:
    """把 n 道题按权重拆到 5 档；最大余数法保证合计正好是 n。"""
    n = int(n or 0)
    if n <= 0:
        return {lv: 0 for lv in LEVELS}
    weights = tuple(weights or RATIOS)
    raw = [n * r for r in weights]
    counts = [int(x) for x in raw]
    rest = n - sum(counts)
    # 余数大的先补；余数相同按档位靠前的先补
    order = sorted(range(len(LEVELS)), key=lambda i: (raw[i] - counts[i], -i), reverse=True)
    for i in order[:rest]:
        counts[i] += 1
    return {lv: counts[i] for i, lv in enumerate(LEVELS)}


def split(pool, n: int, rng, attr: str = "level", weights=None) -> list:
    """按比例从 pool 里挑 n 条。

    某一个档不够时，用剩下的（不含权重为 0 的档）补足，保证挑出来的条数不变。
    """
    weights = tuple(weights or RATIOS)
    pool = allowed_only(list(pool or []), weights, attr)
    n = int(n or 0)
    if n <= 0 or not pool:
        return []

    buckets: dict[str, list] = {lv: [] for lv in LEVELS}
    for row in pool:
        buckets[normalize(getattr(row, attr, ""))].append(row)

    picked: list = []
    used: set[int] = set()
    quotas = allocate(n, weights)
    for lv in LEVELS:
        rows = buckets[lv][:]
        rng.shuffle(rows)
        for row in rows[: quotas[lv]]:
            picked.append(row)
            used.add(id(row))

    if len(picked) < n:
        rest = [r for r in pool if id(r) not in used]
        rng.shuffle(rest)
        picked.extend(rest[: n - len(picked)])
    return picked[:n]


def choose(rng, weights=None) -> str:
    """按权重随机选一个等级，用于每天只出 1 道的题（古诗、句子）。"""
    w = tuple(weights or RATIOS)
    if sum(w) <= 0:
        w = RATIOS
    return rng.choices(LEVELS, weights=w, k=1)[0]


def pick_one(pool, rng, attr: str = "level", weights=None):
    """先按比例定档，再从该档里随机挑一条；该档为空就全池随机。"""
    weights = tuple(weights or RATIOS)
    pool = allowed_only(list(pool or []), weights, attr)
    if not pool:
        return None
    want = choose(rng, weights)
    rows = [r for r in pool if normalize(getattr(r, attr, "")) == want]
    return rng.choice(rows or pool)


def take_by_quota(candidates, n: int, weights=None, level_of=None, attr: str = "level") -> list:
    """从**已按优先级排好序**的候选里按比例取 n 条。

    每档先按配额取（配额内保持候选原有顺序，所以「先教后练」不被比例打乱），
    某档配额取不满时用剩下允许的档按顺序补足；权重为 0 的档整档跳过。

    ``level_of(item)`` 用于候选不是题库行的情况（比如 (字, 词, 答案) 三元组）。
    """
    n = int(n or 0)
    rows = list(candidates or [])
    if n <= 0 or not rows:
        return []
    w = tuple(weights or RATIOS)
    if level_of is None:
        def level_of(row):
            return getattr(row, attr, "")

    quotas = allocate(n, w)
    taken = {lv: 0 for lv in LEVELS}
    picked: list = []
    rest: list = []
    for row in rows:
        lv = normalize(level_of(row))
        if w[LEVELS.index(lv)] <= 0:
            continue
        if taken[lv] < quotas[lv]:
            taken[lv] += 1
            picked.append(row)
            if len(picked) >= n:
                break
        else:
            rest.append(row)
    if len(picked) < n:
        picked.extend(rest[: n - len(picked)])
    return picked[:n]
