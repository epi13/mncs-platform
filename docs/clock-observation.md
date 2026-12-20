# Clock observation contract 1

`clock-observation/1` is an experimental, bounded, read-only snapshot contract
for consumers that need both civil time and elapsed-time observations. It does
not provide timers, deadline scheduling, sleep, synchronization, or permission
to change a clock. Environment owns freshness policy, delegation and
projection; the provider only returns observations.

## Record and semantics

The provider is `src/mncs_platform/clock_observe.py`. Run it with
`PYTHONPATH=src python3 -m mncs_platform.clock_observe`. It emits one compact
JSON record to stdout, emits no diagnostics on stderr on success, and stays
within 1024 bytes including its final newline. It fails instead of truncating
an oversized record.

The record has schema `mncs.platform.clock-observation/1` and identifies the
provider. It contains two separate clock facts:

- `wall_clock.unix_time_ns` is a signed nanosecond count from the Unix epoch.
  `resolution_ns` describes the source's reported granularity. It is not an
  accuracy or synchronization guarantee: `accuracy_status` stays `unknown`
  and `accuracy_ns` stays null. The source may step or slew.
- `monotonic_clock.sample_start_ns` and `sample_end_ns` are reads from one
  monotonic source immediately before and after the wall-clock read.
  `elapsed_between_reads_ns` is the observed difference. This brackets the
  wall sample in the monotonic domain but does not claim the reads were
  simultaneous or bound wall-clock accuracy. The monotonic origin is local to
  the current boot; values must not be compared across restarts.
- Each clock reports resolution separately from its reading status. A failed
  resolution query leaves a valid clock reading visible while marking the
  collection `partial`.
- A non-monotonic pair is returned as unavailable with a bounded reason code.
  Failed, invalid, and unsupported host behavior never causes substitution of
  wall time for monotonic time.

`collection_status: complete` means both clock values, their ordering and both
resolution observations were returned. It does not mean the wall clock is
correct, synchronized, trusted, or suitable for a consumer's policy. A
`partial` record retains independent facts that were still collected.

## Linux realization

The experimental Linux provider reads `CLOCK_REALTIME`, brackets it with two
`CLOCK_MONOTONIC` reads, and reports each clock's resolution converted from
the runtime's seconds-valued resolution query into integer nanoseconds. These
Linux clock semantics are local to this provider: `CLOCK_MONOTONIC` is not
affected by discontinuous wall-clock changes, can be rate-adjusted, is
nondecreasing, and does not include time spent suspended. [Linux man-pages:
`clock_gettime(2)`](https://man7.org/linux/man-pages/man2/clock_gettime.2.html)
Python's nanosecond API avoids the precision loss of converting clock values
through floating point. [Python `time`
documentation](https://docs.python.org/3/library/time.html#time.clock_gettime_ns)

The provider reads no files, starts no subprocesses, accesses no network, does
not alter system time, and exposes no machine identity. On a non-Linux host it
exits with a bounded `provider-unavailable:linux-required` diagnostic.
`linux-clock-observation-live` demonstrates one real host sample;
`linux-clock-observation-conformance` covers the contract and injected
failures. Both are provider evidence, not proof of clock accuracy or
cross-OS portability.

## MNCS-Alpine evidence

On 2026-12-19, the provider from `mncs-platform` commit
`8f4db82879d911f75fed04e248090579cb063c0f` ran under Python 3.14.11 in
disposable Alpine 3.25.1 x86_64 guest `mx-20261219-4` and emitted a complete
649-byte record with
SHA-256 `cfc0a892b85f2dc28ab6ff933379db904a79c4e2a0b4cd1959d68f899dce10f0`.
The guest invocation used pinned SSH directly; Environment did not invoke the
provider inside the guest. The record reports unknown wall-clock accuracy, as
required by the contract.

The MNCS-Alpine consumer passed an Environment-hosted verification against
that retained record, accepting one valid input and rejecting seven invalid
variants. On 2026-12-20, the consumer application also ran inside identity-
rotated Alpine clone `mx-20261220-1` through the MNCS Language VM, both before
and after a guest-only reboot. Each run accepted the same valid record and
rejected all seven invalid variants. The guest used a host-built glibc CLI
through `gcompat`; this establishes application execution in the Language VM
inside Alpine, not native musl execution or a standalone Platform service.
The provider result was captured earlier on `mx-20261219-4`; the guest run did
not perform a live Environment-directed provider invocation. Its application
descriptor, MNCS source, captured provider receipt, and verifier were
transferred into a clone that already had six hash-verified Stdlib modules.
No Stdlib archive or module files were transferred for this consumer run.

A later run copied the guest-built native musl Language CLI from
`mx-20261219-4` into the separate `mx-20261220-1` clone under a distinct
filename. Its SHA-256 matched the source; `ldd` resolved the musl loader and
`libgcc_s.so.1`, and Language inventory reported profile `0.19`. The consumer
again accepted one valid record and rejected seven invalid variants, both
before and after reboot. The boot ID changed while the saved SSH host key
remained stable. The clone already contained six individually hash-verified
modules, so no application files, module files, or full Stdlib archive were
transferred for this run. Detailed evidence is maintained in the local,
non-Git `mncs-alpine/evidence/2026-12-20-mx-20261220-1-native-musl-platform-clock-consumer.json`.

The detailed guest-side records are maintained by the local, non-Git
`mncs-alpine` project in `evidence/2026-12-20-mx-20261220-1-platform-clock-consumer.json`
and `evidence/2026-12-20-mx-20261220-1-guest-verification.json`.

## Consumer limits

The consumer has run inside Alpine as an application through the Language VM,
including through a guest-built native musl CLI; it is not a standalone
Platform service and the provider remains Python. A consumer must state
whether its duration should include suspension, use one provider and one boot
scope for a monotonic difference, and avoid treating resolution as accuracy.
Timer delivery, wake-from-suspend behavior, cross-machine synchronization and
durable time authority remain outside this contract.
