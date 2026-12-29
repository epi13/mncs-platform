"""Bounded wire transport. Each invocation owns eight addressable cells."""


def upload(packet):
    if len(packet) < 4:
        raise ValueError("missing program header")
    width, lanes, fuel, n = packet[:4]
    end = 4 + 4 * n
    if (
        width not in (4, 8)
        or not 1 <= lanes <= 16
        or not 1 <= fuel <= 128
        or not 1 <= n <= 32
        or len(packet) != end + 8 * width * lanes
    ):
        raise ValueError("invalid program dimensions")
    for i in range(4, end, 4):
        op, d, x, y = packet[i : i + 4]
        if op > 11 or x >= 8 or y >= 8 or d >= (n if 6 <= op <= 8 else 8):
            raise ValueError("invalid instruction")
    if packet[end - 4] not in (0, 8):
        raise ValueError("program can fall through")
    words = [fuel, n, *packet[4:end]] + [0] * (128 - 4 * n)
    for i in range(lanes):
        base = end + i * 8 * width
        for j in range(8):
            pos = base + j * width
            words.extend(
                (
                    int.from_bytes(packet[pos : pos + 4], "little"),
                    int.from_bytes(packet[pos + 4 : pos + width], "little"),
                )
            )
        words.append(0)
    return words


def download(data, width, lanes):
    result = bytearray()
    for i in range(lanes):
        pos = 130 + i * 17
        if data[pos + 16] != 32:
            raise ValueError("device did not halt")
        raw = data[pos] | (data[pos + 1] << 32)
        result.extend(raw.to_bytes(8, "little")[:width])
    return bytes(result)
