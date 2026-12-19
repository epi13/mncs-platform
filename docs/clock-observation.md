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

## Consumer limits

This provider has not yet been consumed by an MNCS-Alpine workload. A consumer
must state whether its duration should include suspension, must use one
provider and one boot scope for a monotonic difference, and must not treat
resolution as accuracy. Timer delivery, wake-from-suspend behavior,
cross-machine synchronization and durable time authority remain outside this
contract.
