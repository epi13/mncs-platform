"""Defensive bounds at the raw device boundary, including standalone calls."""


def layout(p):
    if len(p) < 3:
        raise SystemExit(64)
    n, width, mode = p[:3]
    if not 1 <= n <= 32 or not width or n % width or mode > 2:
        raise SystemExit(64)
    groups = n // width
    end = 3 + 4 * n
    if len(p) != end + groups or sorted(p[end:]) != list(range(groups)):
        raise SystemExit(64)
    if max(p[5:end:4] + p[6:end:4]) >= n:
        raise SystemExit(64)
    return groups
