# Machine observation contract 1

This is the first experimental Platform contract and Linux provider. It answers
one narrow need from MNCS-Alpine: obtain a bounded, structured snapshot of the
host operating system, architecture, runtime libc, schedulable processors,
memory and enforced cgroup-v1/v2 limits. The Linux-specific reads stay inside
the provider. The emitted schema contains platform-neutral facts and stable
source identifiers rather than Linux paths.

## Record and execution

The provider is `src/mncs_platform/linux_observe.py`. Run it with
`PYTHONPATH=src python3 -m mncs_platform.linux_observe`. It writes one compact
JSON record to stdout and no diagnostics to stdout. The record is capped at
1024 bytes for the current MNCS application input contract. It exits without
truncating if that bound would be exceeded.

The provider reads a fixed allowlist: `/etc/os-release`, `/proc/meminfo`,
`/proc/self/cgroup`, `/proc/self/mountinfo` for cgroup-v1 mount mapping,
`/sys/fs/cgroup/{cpu.max,memory.max,memory.current}` for v2, and the v1 CPU
quota and memory limit/current files for the mapped controller mounts. It also
reads the runtime's libc report and process CPU affinity. Each file read has a
strict byte cap. The provider does not run a shell or subprocess, access the
network, write files, enumerate devices, or collect CPU model strings, serial
numbers, keys, or credential files.

The Environment declaration resolves this file as a `python` invocation with
a 10-second timeout and read-only effects. The `linux-machine-observation-live`
verification capability runs the same file once and returns its JSON output.
Environment's `executable-present` availability result is a substrate check;
it does not certify provider readiness or integrity. The live check has been
demonstrated on the local Fedora 44 development host. The pushed-main provider
and MNCS consumer have also run together on a disposable Alpine guest. That
direct pinned-SSH run did not invoke the guest through Environment; an
Environment-bound guest invocation and registered Alpine consumer check remain
separate pending steps. See
[`evidence/2026-12-21-mx-20261220-1-platform-observation-current-main-recheck.json`](../evidence/2026-12-21-mx-20261220-1-platform-observation-current-main-recheck.json).

## Facts and authority

- `schema_version` is `mncs.platform.machine-observation/1` and `provider`
  identifies the experimental Linux implementation.
- `captured_at_unix_ms` is wall-clock time for the snapshot; it is not a
  monotonic deadline or proof of freshness.
- `machine_identity` reports a non-secret `--instance-id` as configured when
  the operator supplies one. Otherwise the Linux provider reads a regular,
  non-symlink `/etc/machine-id`, accepts 32 hexadecimal digits with an optional
  trailing newline, and reports the first 128 bits of its SHA-256 digest.
  Missing or all-zero values remain unknown; malformed, unreadable, or
  symlinked inputs are unavailable. The fingerprint does not reveal the raw
  machine ID, but it is stable and correlatable. It does not prove uniqueness,
  attestation, or authenticity. Cloned guests must rotate their machine ID
  before boot.
- `operating_system` comes from the distribution ID and version in
  `/etc/os-release`; it omits the potentially long display name to preserve
  the bounded application-input contract. `architecture` is normalized from
  the runtime's architecture report.
  `libc` is unknown unless the runtime reports GNU libc or musl; the provider
  does not infer libc from a distribution name.
- `schedulable_logical_count` is the process affinity set size; its status is
  `processors.status`. The record omits a duplicate per-count status to stay
  inside the MNCS application's 1024-byte input bound.
  `quota_millicores` reports cgroup-v2 quota when present, or cgroup-v1 quota
  when the v2 CPU controller file is absent. `quota_status` is `observed`,
  `unlimited`, `unsupported`, or `unavailable`. It does not promise CPU time
  against host contention.
- `total_bytes` and `available_bytes` are observations from Linux memory
  information and each has a companion status. Cgroup limit and current values
  are separate facts with their own statuses; they are not allocations and do
  not promise that an allocation will succeed.
- Each fact records `observed`, `configured`, `unknown`, `unavailable`,
  `unsupported`, or `unlimited` as applicable. Group-level `source` identifiers
  distinguish the OS release, runtime, affinity, procfs and cgroup inputs. An
  identity's status and source distinguish an explicitly configured ID from
  the Linux machine-ID fingerprint. No field claims `verified`.
  `collection_status` is `complete` only when every declared dimension has an
  acceptable observation; otherwise it is `partial`. It is not machine
  readiness or policy approval.

Environment owns freshness policy, capability selection, delegation, health
classification, recovery and projections. This provider does not publish an
Environment projection and does not grant authority to read or modify the
reported resources.

## Limits and failure behavior

- Input reads are limited to 64 KiB each (cgroup files to 4 KiB); output is
  limited to 1024 bytes. Reads that exceed a limit fail with a bounded reason
  code. No values are silently truncated.
- Unified cgroup v2 is preferred. When its resource file is missing, the
  provider can map that controller's v1 membership through `/proc/self/cgroup`
  and `/proc/self/mountinfo`. V1 CPU quota uses `cpu.cfs_quota_us` and
  `cpu.cfs_period_us`; v1 memory uses `memory.limit_in_bytes` and
  `memory.usage_in_bytes`. The large v1 memory limit sentinel and CPU quota
  `-1` are reported as `unlimited`, never as zero.
- Cgroup paths reject parent traversal and must map into one unambiguous
  controller mount below the fixed cgroup root. Mismatched roots, ambiguous
  mounts, missing controllers, and cgroup file symlink escapes remain explicit
  unavailable or unsupported facts.
- Malformed units, invalid counters and unknown architecture/libc values remain
  explicit. The provider does not guess or substitute a host-wide value for a
  failed constrained-process observation.

## Conformance and current limits

`tests/test_linux_machine_observation.py` exercises ordinary and constrained
v1/v2 fixtures, file and output bounds, malformed data, cgroup path and file
escapes, unlimited limits, missing and uninitialized identity, malformed and
symlinked machine IDs, stable bounded fingerprints, and unknown
architecture/libc. These tests establish behavior of this provider
implementation, not portability or independent host attestation.

The MNCS-Alpine consumer uses `mncs.std.json_cursor.v1`'s strict cursor for
JSON grammar, then checks the experimental provider prefix, required keys and
uniqueness across machine identity, operating system, architecture, libc,
processor, and memory facts. It validates recognized collection and fact
statuses and the positive processor and memory constraints it consumes. The
consumer receives the provider record as stdin under the standard application
context, bounded to 1024 bytes. It matches the current provider's compact
serialization prefix; it is not a general JSON schema validator.

The consumer has accepted and rejected controlled records through
`mncs run-app` with the Language CLI/VM and the canonical `mncs-stdlib`
library. The 975-byte Fedora 44 input recorded by the earlier consumer run came
from Platform revision `8ea4439f9020a96062a99838b531ec4ea376ffb0`; it reported
unknown machine identity and partial collection. On 2026-12-20, the exact
provider source from revision `2f3ac4f64a66c6941702d1c22fc19bee0f8ccd5a` was
run on the serial-pinned Alpine 3.25.1 guest. A filtered call returned an
observed machine-ID fingerprint and partial collection status; the normal CLI
failed because its full record exceeded 1024 bytes. This verified the guest
identity path, but did not produce a full record for the MNCS consumer.

The current provider worktree removes the duplicate per-count processor status
and keeps `processors.status` as that fact's status. Its 15 conformance tests
pass, including an Alpine-shaped fixture with an observed machine ID and
non-unified cgroups that renders within the 1024-byte bound. The pushed-main
source from Platform revision `c767c7971626bd1041733bfd891438647f194ea2` was
copied to Alpine guest `mx-20261220-1`; its 19,262-byte source matched SHA-256
`d8a34864d6574b4299133a9e2634ed657db5f43e3e4dec9de502b68b5c7dd672`. The
provider ran once and returned 1,007 bytes with SHA-256
`b78d506fd81a9e0a10755073c4e1c235e418db257babcdcf7fee2732b6661757`, within
the 1,024-byte consumer bound. The updated verifier exited 0, accepting two
valid records and rejecting 12 invalid inputs through the guest-built native
musl Language CLI. The raw provider record was not retained. The exact
source and consumer hashes, output digest, guest key pin, shutdown state, and
disk checks are recorded in
[`evidence/2026-12-21-mx-20261220-1-platform-observation-current-main-recheck.json`](../evidence/2026-12-21-mx-20261220-1-platform-observation-current-main-recheck.json).

The live Fedora 44 observation with identity observed and complete collection
is evidence for revision `2f3ac4f64a66c6941702d1c22fc19bee0f8ccd5a`.
Environment's current registered consumer check also passed two valid inputs
and rejected 12 invalid inputs on the Fedora host. That Environment binding
resolved its selected Platform checkout at revision
`8ea4439f9020a96062a99838b531ec4ea376ffb0`, so this is attributed to that
provider source; the current-main provider has the direct Alpine guest result
above. The MNCS-Alpine project records exact consumer inputs and outcomes in
its local evidence.

The Linux provider remains Python implementation code, not an MNCS-owned
Platform service. Replacing it requires the
same consumer and conformance behavior through an MNCS-owned provider
boundary, including the full machine-ID record through the Alpine consumer. Environment
can run the declared consumer test, but live capability discovery, delegation,
freshness policy, projections, and resource reservations remain unimplemented
here. The current Alpine pass used a direct pinned-SSH route and does not yet
exercise a guest provider through an Environment-bound Platform capability.

Not implemented here: monotonic timers, device inventory, process lifecycle,
network interfaces, filesystem mutation, durable machine identity, service
lifecycle, or hardware virtualization.
