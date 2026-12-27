# Gen-10 Native Operational Capability Convergence

This document records the Gen-10 operational capability convergence work anchored in `mncs-platform`, establishing real OS-level external effects from pure MNCS (`0.19`) without permanent host-language adapters, and documenting the exact authoritative capability boundary across `mncs-language`, `mncs-compiler`, `mncs-vm`, `mncs-stdlib`, and `mncs-platform`.

## 1. Authoritative Capability Coverage Matrix (`mncs-gen10` Profile `0.19`)

Verified directly from `mncs-gen10 language-inventory`:

| Capability Family | Authoritative Effects (`0.19`) | `mncs-gen10` Bytecode Executor (`call` / `run-app`) | `mncs-compiler` C11 / Native Backends |
| --- | --- | --- | --- |
| Filesystem observation & metadata | `fs_list`, `fs_read` (`--grant-fs`) | **LIVE** (14 intrinsics, sorted snapshots, `O_NOFOLLOW`, SHA-256 provenance) | Refused (`c11_backend_policy.mncs` `HostCall` refusal) |
| Durable filesystem mutation & barriers | `fs_write` (`--grant-fs`) | **LIVE** (`fs_create_file`, `fs_write_bytes_at`, `fs_append_bytes_at`, `fs_mkdir`, `fs_delete_at`, `fs_rename_at`, `fs_sync_at`) | Refused (`HostCall` refusal) |
| Typed structured artifacts | `structured_read`, `structured_write`, `structured_digest` (`--grant-structured`) | **LIVE** (atomic JSON envelope + nominal identity check) | Refused (`HostCall` refusal) |
| Process lifecycle & containment | `process_run` (`--grant-process`) | **LIVE** (`process_start`, `process_observe`, `process_cancel`, `process_reap`, `process_run`, explicit argv, deadlines) | Refused (`HostCall` refusal) |
| Bounded application stdio (`run-app`) | `ApplicationContext` -> `ApplicationExit` | **LIVE** (single-batch stdin/argv/env -> stdout/stderr/exit_code) | Pure logic only |
| Clock & host read/write | `clock_read`, `host_read`, `host_write` | **LIVE** (`--grant-time`, `--grant-read`) | Refused (`HostCall` refusal) |
| Incremental streaming stdio & event polling | *None in Profile `0.19`* | **BLOCKED** (no `stdio_read`/`stdio_write`/`event_poll` intrinsics) | **BLOCKED** |
| TCP / Unix domain sockets & replaceable TLS | *None in Profile `0.19`* | **BLOCKED** (no `net_socket`/`tls_transport` intrinsics) | Linux embedded C11 provider verified |

## 2. Milestone A — Native Durable Filesystem & Persistence (COMPLETE — LIVE OS EFFECTS)

- **`src/platform/fs_durable.mncs`** (`mncs.platform.fs_durable.v1`): capability-authorized lookup, regular-file guarded reads (`kind == 0`, symlink `kind == 2` refused), exclusive create+sync, crash-safe atomic durable replacement (`fs_create_file` temp -> read-back verify -> `fs_sync_at` -> `fs_rename_at` -> dir-edge `fs_sync_at` -> read-back verify), append-only durable journal persistence, and cold-process journal recovery with crash-truncation detection.
- **Live Consumer 1 — `mncs-doc` projection regeneration** (`programs/mncs_doc_project_live.mncs`):
  - Read real `project.json` (37 B), replaced stale `project-view.json` with fresh canonical JSON (62 B), `sync_barriers=2`, `verified_readback=true`, zero `.tmp` residue, unrelated `README.md` preserved (`readme_preserved=true`), `413 ms`, 33 real `fs_*` effects.
- **Live Consumer 2 — `mncs-doctor` repair** (`programs/mncs_doctor_repair_live.mncs`):
  - Observed real missing `provider.bound` (`before_health=2`, `ProviderUnbound`), executed authorized durable replacement (`sync_barriers=2`, `verified_readback=true`, `369 ms`), transitioned to `after_health=0` (`Healthy`), and verified `diagnose_health() == 0` in a separate cold OS process.
- **Live Consumer 3 — Durable Atlas / Commons / RAVEL journal** (`programs/mncs_durable_store_live.mncs`):
  - Process 1 (`334 ms`): durably appended two 16-byte framed records (`MN01:ATLAS:REC01`, `MN01:RAVEL:CHK02`) with `fs_sync_at` barriers, terminated.
  - Process 2 (cold recovery, `84 ms`): recovered `status=0`, `valid_records=2`, `total_bytes=32`, `trailing_partial_bytes=0`.
  - Process 3 (after 5-byte simulated crash truncation `TRUNC`): detected `status=3` (`CorruptOrTruncated`), `trailing_partial_bytes=5`.
- **Live Adversarial Refusals (5/5 PASS)**:
  1. Missing `--grant-fs` -> `unsupported` (`rc=3`).
  2. Symlink pointing to `/etc/hostname` -> `status=1`, zero `fs_read` effects.
  3. Path traversal `../escape` -> `invalid_request` (`rc=3`).
  4. Stale expected target length -> `status=3` (`StaleTarget`), original file preserved byte-for-byte.
  5. Invalid empty replacement -> `status=4` (`InvalidReplacement`), original file preserved byte-for-byte.

## 3. Milestone B — Native Process Lifecycle, `mncs-test`, and Framed `run-app` LSP/MCP (LIVE PROCESS & BATCH STDIO COMPLETE; RESIDENT LOOP BLOCKED)

- **`src/platform/process_live.mncs`** (`mncs.platform.process_live.v1`): explicit-argv process execution (`echo`: `exit_code=0`, `stdout="hello-native-process\n"`, `31 ms`), real deadline enforcement (`sleep 5` with `deadline_ms=150` -> `timed_out=true`, `197 ms`), real cancellation+reaping (`start -> cancel -> reap` -> `ProcessStatus::Cancelled`, `cleanup_complete=true`), and unauthorized executable refusal (`/usr/bin/id` when only `/usr/bin/echo` granted -> `invalid_request`).
- **Live `mncs-test` runner** (`programs/mncs_test_runner_live.mncs`): discovered real `sample_suite.mncs` via `--grant-fs`, spawned `mncs-gen10 test` via `--grant-process` (`exit_code=0`, `360 ms`, `stdout_len=1024`), verified assertions, and durably published `test-receipt.json` (`verdict=pass`, `sync_barriers=2`).
- **Live `mncs-lsp-app` (`run-app`)** (`programs/mncs_lsp_app_live.mncs`, `apps/mncs-lsp-app.json`): processed real `Content-Length`-framed LSP `initialize` on stdin, inspected real workspace `main.mncs` via `--grant-fs`, emitted `Content-Length: 97\r\n\r\n{...}` on stdout (`exit=0`); refused malformed frame with JSON-RPC `-32700` (`exit=2`).
- **Live `mncs-control-mcp-app` (`run-app`)** (`programs/mncs_control_mcp_app_live.mncs`, `apps/mncs-control-mcp-app.json`): handled real MCP `initialize` (`exit=0`), executed real authorized durable mutation writing `mcp-state.json` on disk (`sync_barriers=2`, `verified_readback=true`, `exit=0`), and refused unauthorized mutation with JSON-RPC `-32001` (`exit=1`).

## 4. Milestone C — Network Transport Contract & 4-Surface Physical Qualification (CONTRACT + 4-SURFACE QUALIFIED; PROFILE INTRINSICS BLOCKED)

- **`src/platform/net_transport.mncs`** (`mncs.platform.net_transport.v1`): endpoint-scope bitmask enforcement, bounded buffer/timeout limits, mutual TLS enforcement, peer identity and CA trust verification, and fail-closed refusal of unauthenticated plaintext downgrade.
- **Standalone ELF (`mncs.platform.net_transport.v1::evaluate_connection`)**:
  - VM artifact `sha256:cd30c083a215ccbfeafaec1a8d22f1e904e8c43d18754af9e56ce1a82873c868` (`0.260 s`), generated C11 `25,054 B`, GCC `0.082 s`.
  - Standalone ELF: `13,088 B`, `2,024 KiB` peak RSS, `0.47 ms/call` (`2,118.2 calls/s` under `env -i PATH=/nonexistent`).
- **Live 4-Surface Physical Qualification**:
  - Fedora Linux (`x86_64`/glibc): **PASS** (`0.47 ms/call`, `2,024 KiB` RSS)
  - `collamore02-alpine` (`x86_64`/musl): **PASS**, receipt `873067814b66830ea8f3c7881d9f417cb33b69a201c98aeeb0a71185c5d60ecb` (`4,294.8 ms` e2e)
  - `worker-04` (FreeBSD `amd64`): **PASS**, receipt `f680b2788075af2ca77edf412530291e1d5effb20e831a46cf0b2713b27eb416` (`6,115.5 ms` e2e)
  - `raspberry-pi` (Raspberry Pi Zero 2 W `aarch64`): **PASS**, receipt `57ce47c8faf729b9e4e108b261516f5666b7f2cbc819519778d005499eeb8bca` (`6,361.0 ms` e2e)

## 5. Genuine External Blockers (Exact Boundaries & Responsible Surfaces)

1. **Incremental Streaming Stdio & Event Polling (`Milestone B` resident daemon loop)**:
   - *State*: `mncs-language` `0.19` exposes 13 effects (`clock_read`, `ed25519_verify`, `fs_list`, `fs_read`, `fs_write`, `host_read`, `host_write`, `process_run`, `provider_call`, `sha256_digest`, `structured_digest`, `structured_read`, `structured_write`) and single-batch `run-app` (`ApplicationContext` -> `ApplicationExit`). No `stdio_read`, `stdio_write`, or `event_poll` intrinsics exist yet.
   - *Responsible surfaces*: `mncs-language` (retired Rust runtime at `3ddafb4`), `mncs-compiler` (`src/compiler/c11_backend_policy.mncs` `HostCall` lowering).
   - *Affected consumers*: Resident multi-turn `mncs-language-service` LSP server, resident `mncs-control-mcp` stdio server.
2. **Native TCP/Unix Sockets & Replaceable TLS (`Milestone C` resident networked services)**:
   - *State*: Zero `net_*`, `socket_*`, or `tls_*` effects exist in `mncs-language` `0.19`; `mncs-compiler` refuses `HostCall`/effects at C11 lowering.
   - *Responsible surfaces*: `mncs-language` / `mncs-compiler` effect/lowering surface + replaceable OS socket/TLS provider binding.
   - *Affected consumers*: Resident native `mncs-fabric` controller/worker replacement (live controller remains Python `0.2.0a31`), resident `MNCS-Commons` Agent Node.
3. **Standalone Compiled Effect Lowering**:
   - *State*: `mncs-gen10` executes all 13 effects live on the research bytecode path, while `mncs-compiler` (`3d9a516`) refuses `HostCall`/effects in `c11_backend_policy.mncs` pending native machine-code emission and effect-provider ABI lowering.

## Embedded Linux socket qualification

The Gen-10 C11 embedded target executes the MNCS socket state machine through
the [Linux socket provider](https://github.com/epi13/mncs-compiler/blob/main/docs/embedded-sockets.md).
It supports numeric TCP endpoints with mutual TLS and exact peer pins, local
same-UID Unix sockets, socket activation, monotonic timeouts and bounded polling.
The provider owns system calls and opaque keys. The native entry directs
connect, accept, prefix, payload and completion commands. A zero command closes
the stream. The provider refuses phase or direction mismatches independently.
This path does not change the general profile 0.19 effect inventory.
