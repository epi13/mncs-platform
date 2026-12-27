# Gen-10 Native MNCS Platform Bootstrap and Integration

`mncs-platform` is implemented in pure MNCS (`src/platform/*.mncs`) with zero maintained host-language source files.

## Native Modules

- `src/platform/contract.mncs` — platform-neutral status model (`observed`, `configured`, `unknown`, `unavailable`, `unsupported`, `unlimited`, `denied`, `malformed`), 11 capability families, heterogeneous target profiles (Fedora x86-64, Alpine x86-64, Alpine RPi Zero 2 W AArch64, FreeBSD Worker-04, Windows NVIDIA/AMD, RISC-V SBC, ESP32-S3), and fail-closed requirement matching.
- `src/platform/identity.mncs` — `mncs-platform.machine-identity-value/1` classification, SHA-256 128-bit fingerprinting via `mncs.std.sha256.v1`, and canonical JSON emission via `mncs.std.json_emit.v1`.
- `src/platform/clock.mncs` — `mncs.platform.clock-observation/1` wall/monotonic separation, unknown accuracy invariant, and non-monotonic bracket refusal.
- `src/platform/observation.mncs` — `mncs.platform.machine-observation/1` architecture/libc normalization (no distro inference), cgroup v2/v1 CPU quota and memory limit classification (`unlimited` sentinels), `..` path traversal refusal, and overflow-safe KiB->bytes conversion.
- `src/platform/surface.mncs` — display-list bounds (`<= 4096`), interactive delta clamping (`<= 100 ms`), checkpoint word framing (`1..128` words, dated `-1`, live UTC `-2`), and retained tree bounds (`<= 1 MiB`, `<= 64` levels).
- `src/platform/provider.mncs` — `ProviderRegistry` and direct fail-closed binding into pure-MNCS `mncs-vm` (`mncs.vm.types.v1` and `mncs.vm.authority.v1`).

## Reproducible Bootstrap

1. Compile `src/platform/*.mncs` (with `mncs-stdlib` and `mncs-vm/src/vm/{types,authority}.mncs`) using `mncs-compiler/.build/gen10/stage3.elf` targeting `mncs:0.2:function:mncs.platform.provider.v1::observe_and_admit`.
2. Lower the sealed VM artifact via the compiler's transitional ISO C11 target and `gcc -std=c11 -O2 ... -lm`.
3. The resulting standalone native ELF is 22,032 bytes (~2.0 MiB peak RSS, 0.51 ms/call) with zero maintained host-language source dependencies.
