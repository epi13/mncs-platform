# Capability contract design

No capability interface is yet stabilized. This document defines **how to specify and test one**, rather than introducing an API prematurely.

## Contract record

Every proposed capability should describe:

| Field | Required question |
| --- | --- |
| Identity and version | Which capability and contract revision? |
| Consumer need | What real MNCS workload requires it? |
| Semantic operations | What is requested and what observable result must occur? |
| Authority | Who can acquire, delegate, or revoke it, and what does enforcement guarantee? |
| Preconditions | What resources and state must exist first? |
| Safety/correctness | What invariants must never be violated? |
| Failure behavior | What happens on cancellation, crash, partial success, or resource exhaustion? |
| Concurrency and ordering | What ordering, visibility, and atomicity guarantees apply? |
| Resource limits | What are the memory, CPU, storage, and latency bounds? |
| Evidence | What can independently verify claims and detect degradation? |
| Portability | Which requirements are universal and which are explicitly optional? |
| Version evolution | How can providers and consumers negotiate change safely? |

## Candidate capability families

These are a **discovery inventory**, not an approved API surface:

| Family | Example contract concerns |
| --- | --- |
| Execution | Workload lifecycle, cancellation, completion, isolation, output capture |
| Memory | Allocation, protection, sharing, bounds, revocation |
| Time | Monotonic duration, wall clock, uncertainty, timer behavior |
| Persistence | Durable objects/bytes, atomic operations, crash consistency |
| Events / streams | Notifications, backpressure, subscriptions, delivery guarantees |
| Network transport | Addressing, connectivity, stream/datagram semantics |
| Device access | Enumeration, ownership, interrupts, DMA constraints |
| Isolation / virtualization | Resource separation, virtual CPU/memory, guest capabilities |

Domain models, project identity, environmental scheduling *policy*, and presentation/compatibility projections are not automatically Platform contracts.

## Provider declaration

A provider must declare supported contract versions and limits as **facts**, not optimistic promises. Discovery should include unsupported features and explain relevant constraints. A consumer must be able to require a guarantee and receive an explicit refusal if it cannot be met.

The experimental Linux machine-observation/1 provider reports machine_identity as configured when the caller supplies --instance-id. Otherwise it observes a regular, non-symlink /etc/machine-id and emits the first 128 bits of its SHA-256 digest with source machine-id-sha256-128. A missing or uninitialized file remains unknown; malformed, unreadable, or symlinked input is unavailable. This fingerprint avoids returning the raw machine ID, but it is still stable and correlatable. It does not prove uniqueness or attestation, and cloned guests must rotate their machine ID before boot.

The same provider reads cgroup v2 resource files first and uses a mapped cgroup
v1 controller when the corresponding v2 file is missing. V1 membership and
mount roots must resolve to one controller mount below the fixed cgroup root;
ambiguous or escaping mounts remain unavailable. CPU quota and memory limit are
reported as observations, `unlimited`, `unsupported`, or `unavailable`; they
are not reservations or readiness approvals.

Two providers that expose the same method names but differ in cancellation, write durability, clock semantics, security enforcement, or error handling are **not interchangeable** without contract reconciliation.

## Conformance strategy

For each capability:

1. Specify a portable reference behavior and negative/failure cases.
2. Validate a provider against both ordinary and adversarial inputs.
3. Re-run the same tests through a second implementation or constrained/fault-injected provider.
4. Verify that consuming services rely on the contract, not provider-specific side effects.
5. Report behavioral gaps, resource costs, and uncovered requirements as evidence.

A mock provider may test consumer behavior, but it does not establish host portability or satisfy security guarantees. Conformance must include real provider tests and fault-injection where feasible.

## Experimental contract: clock observation

`clock-observation/1` is the first experimental contract beyond machine
inventory. It provides one bounded read-only wall and monotonic sample. It does
not provide timers, deadlines, sleeps, synchronization, or authority to set a
clock. Environment coordinates freshness policy, capability selection and
projection; the provider returns observations.

The portable record keeps these concerns separate:

- Wall time has an explicit epoch and unit, reports resolution separately from
  accuracy, and describes whether its source may be adjusted.
- Monotonic time has no portable epoch, carries a provider-declared scope and
  suspend behavior, and must not go backwards within one sample.
- A monotonic bracket shows when the wall sample was taken without implying
  exact simultaneity or a bound on wall-clock accuracy.
- Unsupported, unavailable, and inconsistent readings remain explicit; a
  provider must not substitute wall time for a missing monotonic source.

Linux is the only current provider. Its clock identifiers and OS-specific
behavior stay inside that provider; other providers may report different
suspend and adjustment behavior under the same experimental contract. See
[clock observation](clock-observation.md) for the record and current Linux
realization.
