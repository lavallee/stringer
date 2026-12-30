"""Rank statistics for figures.

| JavaScript       | Python             |
|------------------|--------------------|
| ``ranks``        | ``ranks``          |
| ``association``  | ``association``    |
| ``jointRankFit`` | ``joint_rank_fit`` |
| ``quantiles``    | ``quantiles``      |
| ``bin``          | ``bin``            |

The arithmetic follows the JavaScript's order of operations exactly (left-to-right sums from 0,
the same products and square roots), so results match to the last bit. Sorting reproduces V8:
with a consistent comparator any stable sort gives V8's order; where values make the comparator
inconsistent (NaN differences), the array is sorted by a port of V8's sort itself.
"""

from __future__ import annotations

import math
from typing import Any, Callable

from .js_compat import get, is_finite, js_max, js_min, js_pow, num, prop, strict_eq, to_number, truthy

__all__ = ["ranks", "association", "joint_rank_fit", "quantiles", "bin"]


def _v8_sort(items: list[Any], compare: Callable[[Any, Any], float]) -> list[Any]:
    """``Array.prototype.sort(compare)`` as V8 runs it: binary insertion below 8 elements, else
    its TimSort (run detection, binary insertion to the minimum run, merges with galloping)."""
    a = list(items)
    n = len(a)
    raw_compare = compare

    def compare(x: Any, y: Any) -> float:  # V8 reads a NaN comparison as 0
        r = raw_compare(x, y)
        return 0 if r != r else r

    if n < 2:
        return a

    def count_and_make_run(low_arg: int, high: int) -> int:
        low = low_arg + 1
        if low == high:
            return 1
        run = 2
        order = compare(a[low], a[low - 1])
        descending = order < 0
        previous = a[low]
        for idx in range(low + 1, high):
            current = a[idx]
            order = compare(current, previous)
            if descending:
                if order >= 0:
                    break
            elif order < 0:
                break
            previous = current
            run += 1
        if descending:
            a[low_arg : low_arg + run] = a[low_arg : low_arg + run][::-1]
        return run

    def binary_insertion(low: int, start: int, high: int) -> None:
        if low == start:
            start += 1
        while start < high:
            left, right = low, start
            pivot = a[start]
            while left < right:
                mid = left + ((right - left) >> 1)
                if compare(pivot, a[mid]) < 0:
                    right = mid
                else:
                    left = mid + 1
            a[left + 1 : start + 1] = a[left:start]
            a[left] = pivot
            start += 1

    if n < 8:
        binary_insertion(0, 0, n)
        return a

    def gallop_left(arr: list[Any], key: Any, base: int, length: int, hint: int) -> int:
        last, ofs = 0, 1
        if compare(arr[base + hint], key) < 0:
            max_ofs = length - hint
            while ofs < max_ofs:
                if compare(arr[base + hint + ofs], key) >= 0:
                    break
                last, ofs = ofs, (ofs << 1) + 1
            ofs = min(ofs, max_ofs)
            last, ofs = last + hint, ofs + hint
        else:
            max_ofs = hint + 1
            while ofs < max_ofs:
                if compare(arr[base + hint - ofs], key) < 0:
                    break
                last, ofs = ofs, (ofs << 1) + 1
            ofs = min(ofs, max_ofs)
            last, ofs = hint - ofs, hint - last
        last += 1
        while last < ofs:
            m = last + ((ofs - last) >> 1)
            if compare(arr[base + m], key) < 0:
                last = m + 1
            else:
                ofs = m
        return ofs

    def gallop_right(arr: list[Any], key: Any, base: int, length: int, hint: int) -> int:
        last, ofs = 0, 1
        if compare(key, arr[base + hint]) < 0:
            max_ofs = hint + 1
            while ofs < max_ofs:
                if compare(key, arr[base + hint - ofs]) >= 0:
                    break
                last, ofs = ofs, (ofs << 1) + 1
            ofs = min(ofs, max_ofs)
            last, ofs = hint - ofs, hint - last
        else:
            max_ofs = length - hint
            while ofs < max_ofs:
                if compare(key, arr[base + hint + ofs]) < 0:
                    break
                last, ofs = ofs, (ofs << 1) + 1
            ofs = min(ofs, max_ofs)
            last, ofs = last + hint, ofs + hint
        last += 1
        while last < ofs:
            m = last + ((ofs - last) >> 1)
            if compare(key, arr[base + m]) < 0:
                ofs = m
            else:
                last = m + 1
        return ofs

    state = {"min_gallop": 7}

    def merge_low(base_a: int, len_a: int, base_b: int, len_b: int) -> None:
        temp = a[base_a : base_a + len_a]
        dest, ct, cb = base_a, 0, base_b
        a[dest] = a[cb]
        dest += 1
        cb += 1
        len_b -= 1

        def copy_b() -> None:
            a[dest : dest + len_b] = a[cb : cb + len_b]
            a[dest + len_b] = temp[ct]

        if len_b == 0:
            a[dest : dest + len_a] = temp[ct : ct + len_a]
            return
        if len_a == 1:
            copy_b()
            return
        min_gallop = state["min_gallop"]
        while True:
            wins_a = wins_b = 0
            while True:
                if compare(a[cb], temp[ct]) < 0:
                    a[dest] = a[cb]
                    dest += 1
                    cb += 1
                    wins_b += 1
                    len_b -= 1
                    wins_a = 0
                    if len_b == 0:
                        a[dest : dest + len_a] = temp[ct : ct + len_a]
                        return
                    if wins_b >= min_gallop:
                        break
                else:
                    a[dest] = temp[ct]
                    dest += 1
                    ct += 1
                    wins_a += 1
                    len_a -= 1
                    wins_b = 0
                    if len_a == 1:
                        copy_b()
                        return
                    if wins_a >= min_gallop:
                        break
            min_gallop += 1
            first = True
            while wins_a >= 7 or wins_b >= 7 or first:
                first = False
                min_gallop = max(1, min_gallop - 1)
                state["min_gallop"] = min_gallop
                wins_a = gallop_right(temp, a[cb], ct, len_a, 0)
                if wins_a > 0:
                    a[dest : dest + wins_a] = temp[ct : ct + wins_a]
                    dest += wins_a
                    ct += wins_a
                    len_a -= wins_a
                    if len_a == 1:
                        copy_b()
                        return
                    if len_a == 0:
                        return
                a[dest] = a[cb]
                dest += 1
                cb += 1
                len_b -= 1
                if len_b == 0:
                    a[dest : dest + len_a] = temp[ct : ct + len_a]
                    return
                wins_b = gallop_left(a, temp[ct], cb, len_b, 0)
                if wins_b > 0:
                    a[dest : dest + wins_b] = a[cb : cb + wins_b]
                    dest += wins_b
                    cb += wins_b
                    len_b -= wins_b
                    if len_b == 0:
                        a[dest : dest + len_a] = temp[ct : ct + len_a]
                        return
                a[dest] = temp[ct]
                dest += 1
                ct += 1
                len_a -= 1
                if len_a == 1:
                    copy_b()
                    return
            min_gallop += 1
            state["min_gallop"] = min_gallop

    def merge_high(base_a: int, len_a: int, base_b: int, len_b: int) -> None:
        temp = a[base_b : base_b + len_b]
        dest, ct, ca = base_b + len_b - 1, len_b - 1, base_a + len_a - 1
        a[dest] = a[ca]
        dest -= 1
        ca -= 1
        len_a -= 1

        def succeed() -> None:
            if len_b > 0:
                a[dest - (len_b - 1) : dest + 1] = temp[0:len_b]

        def copy_a() -> None:
            d = dest - len_a
            c = ca - len_a
            a[d + 1 : d + 1 + len_a] = a[c + 1 : c + 1 + len_a]
            a[d] = temp[ct]

        if len_a == 0:
            succeed()
            return
        if len_b == 1:
            copy_a()
            return
        min_gallop = state["min_gallop"]
        while True:
            wins_a = wins_b = 0
            while True:
                if compare(temp[ct], a[ca]) < 0:
                    a[dest] = a[ca]
                    dest -= 1
                    ca -= 1
                    wins_a += 1
                    len_a -= 1
                    wins_b = 0
                    if len_a == 0:
                        succeed()
                        return
                    if wins_a >= min_gallop:
                        break
                else:
                    a[dest] = temp[ct]
                    dest -= 1
                    ct -= 1
                    wins_b += 1
                    len_b -= 1
                    wins_a = 0
                    if len_b == 1:
                        copy_a()
                        return
                    if wins_b >= min_gallop:
                        break
            min_gallop += 1
            first = True
            while wins_a >= 7 or wins_b >= 7 or first:
                first = False
                min_gallop = max(1, min_gallop - 1)
                state["min_gallop"] = min_gallop
                k = gallop_right(a, temp[ct], base_a, len_a, len_a - 1)
                wins_a = len_a - k
                if wins_a > 0:
                    dest -= wins_a
                    ca -= wins_a
                    a[dest + 1 : dest + 1 + wins_a] = a[ca + 1 : ca + 1 + wins_a]
                    len_a -= wins_a
                    if len_a == 0:
                        succeed()
                        return
                a[dest] = temp[ct]
                dest -= 1
                ct -= 1
                len_b -= 1
                if len_b == 1:
                    copy_a()
                    return
                k = gallop_left(temp, a[ca], 0, len_b, len_b - 1)
                wins_b = len_b - k
                if wins_b > 0:
                    dest -= wins_b
                    ct -= wins_b
                    a[dest + 1 : dest + 1 + wins_b] = temp[ct + 1 : ct + 1 + wins_b]
                    len_b -= wins_b
                    if len_b == 1:
                        copy_a()
                        return
                    if len_b == 0:
                        succeed()
                        return
                a[dest] = a[ca]
                dest -= 1
                ca -= 1
                len_a -= 1
                if len_a == 0:
                    succeed()
                    return
            min_gallop += 1
            state["min_gallop"] = min_gallop

    runs: list[list[int]] = []

    def merge_at(i: int) -> None:
        base_a, len_a = runs[i]
        base_b, len_b = runs[i + 1]
        runs[i] = [base_a, len_a + len_b]
        del runs[i + 1]
        k = gallop_right(a, a[base_b], base_a, len_a, 0)
        base_a += k
        len_a -= k
        if len_a == 0:
            return
        len_b = gallop_left(a, a[base_a + len_a - 1], base_b, len_b, len_b - 1)
        if len_b == 0:
            return
        if len_a <= len_b:
            merge_low(base_a, len_a, base_b, len_b)
        else:
            merge_high(base_a, len_a, base_b, len_b)

    def invariant(k: int) -> bool:  # k is a run count, as V8's RunInvariantEstablished(runs, n)
        if k < 2:
            return True
        return runs[k - 2][1] > runs[k - 1][1] + runs[k][1]

    def merge_collapse() -> None:
        while len(runs) > 1:
            m = len(runs) - 2
            if not invariant(m + 1) or not invariant(m):
                if runs[m - 1][1] < runs[m + 1][1]:
                    m -= 1
                merge_at(m)
            elif runs[m][1] <= runs[m + 1][1]:
                merge_at(m)
            else:
                break

    def merge_force_collapse() -> None:
        while len(runs) > 1:
            m = len(runs) - 2
            if m > 0 and runs[m - 1][1] < runs[m + 1][1]:
                m -= 1
            merge_at(m)

    r, nn = 0, n
    while nn >= 64:
        r |= nn & 1
        nn >>= 1
    min_run = nn + r
    low, remaining = 0, n
    while remaining != 0:
        run = count_and_make_run(low, low + remaining)
        if run < min_run:
            forced = min(min_run, remaining)
            binary_insertion(low, low + run, low + forced)
            run = forced
        runs.append([low, run])
        merge_collapse()
        low += run
        remaining -= run
    merge_force_collapse()
    return a


def ranks(values: list[Any]) -> list[float]:
    """Average ranks for ties. Inputs to these routines are finite, paired observations."""
    ordered = [{"value": v, "index": i} for i, v in enumerate(values)]
    keys = [to_number(v) for v in values]
    if all(math.isfinite(k) for k in keys):  # a consistent comparator: every stable sort agrees
        ordered.sort(key=lambda o: keys[o["index"]])
    else:
        ordered = _v8_sort(ordered, lambda p, q: to_number(p["value"]) - to_number(q["value"]))
    result: list[Any] = [None] * len(values)
    start = 0
    while start < len(ordered):
        end = start + 1
        while end < len(ordered) and strict_eq(ordered[end]["value"], ordered[start]["value"]):
            end += 1
        for i in range(start, end):
            result[ordered[i]["index"]] = (start + end + 1) / 2
        start = end
    return result


def _correlation(a: list[float], b: list[float]) -> float | None:
    def mean(vs: list[float]) -> float:
        s = 0.0
        for v in vs:
            s = s + v
        return s / len(vs) if len(vs) else math.nan

    ma, mb = mean(a), mean(b)
    aa = bb = ab = 0.0
    for i in range(len(a)):
        x = a[i] - ma
        y = b[i] - mb
        aa += x * x
        bb += y * y
        ab += x * y
    return ab / math.sqrt(aa * bb) if truthy(aa) and truthy(bb) else None


def association(rows: list[Any], x: Any, y: Any, control: Any = "") -> dict[str, Any]:
    keys = [x, y, *([control] if truthy(control) else [])]
    pairs = [r for r in rows if all(is_finite(get(get(r, "values"), k)) for k in keys)]
    n = len(pairs)
    result: dict[str, Any] = {"n": n, "raw": None, "adjusted": None, "xControl": None, "yControl": None}
    if n < 10:
        return result

    def ranked(k: Any) -> list[float]:
        return ranks([prop(get(r, "values"), k) for r in pairs])

    a = ranked(x)
    b = ranked(y)
    result["raw"] = _correlation(a, b)
    if not truthy(control) or result["raw"] is None:
        return result
    c = ranked(control)
    ac = _correlation(a, c)
    bc = _correlation(b, c)
    result["xControl"] = ac
    result["yControl"] = bc
    if ac is None or bc is None:
        return result
    denominator = math.sqrt((1 - ac * ac) * (1 - bc * bc))
    if denominator > 1e-10:
        result["adjusted"] = js_max(-1, js_min(1, (result["raw"] - ac * bc) / denominator))
    return result


def joint_rank_fit(score: Any) -> float | None:
    """Multiple R-squared from the three complete-case rank correlations."""
    xy, xz, yz = prop(score, "raw"), prop(score, "xControl"), prop(score, "yControl")
    if not all(is_finite(v) for v in (xy, xz, yz)):
        return None
    xy, xz, yz = num(xy), num(xz), num(yz)
    independent = 1 - xz * xz
    if independent < 1e-10:
        return None
    return js_max(0, js_min(1, xy * xy + js_pow(yz - xy * xz, 2) / independent))


def _at(xs: list[float], i: float) -> float:
    if i != i or math.isinf(i) or i != math.floor(i) or i < 0 or i >= len(xs):
        return math.nan
    return xs[int(i)]


def quantiles(values: list[Any], fractions: list[Any]) -> list[float]:
    ordered = sorted((num(v) for v in values if is_finite(v)))
    if not ordered:
        return []
    out = []
    for f in fractions:
        i = (len(ordered) - 1) * to_number(f)
        base = math.floor(i) if math.isfinite(i) else i
        ceil = math.ceil(i) if math.isfinite(i) else i
        lo = _at(ordered, base)
        out.append(lo + (_at(ordered, ceil) - lo) * (i - base))
    return out


def bin(value: Any, breaks: list[Any]) -> int:  # noqa: A001 - the JavaScript name
    if not is_finite(value):
        return -1
    v = num(value)
    i = 0
    for cut in breaks:
        i = i + (1 if v > to_number(cut) else 0)
    return i
