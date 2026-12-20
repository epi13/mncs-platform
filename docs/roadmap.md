# Development direction

This is a **dependency-ordered exploration**, not a dated implementation commitment. The current focus remains maturation of MNCS Language, Compiler, Environment, and native tooling.

## Phase 0 — Charter and authority (this repository)

- Publish ownership boundaries, design constraints, and a lightweight decision record.
- Preserve the existing project license.
- Avoid claiming an implementation, API stability, or OS portability before evidence exists.

**Exit condition:** contributors can distinguish Platform contracts from Environment policy, domain authority, and compatibility projections.

## Phase 1 — Dependency evidence

- Inventory actual host coupling across existing tools and Environment.
- Identify high-value capability seams based on observed duplication, agent burden, correctness, and resource cost.
- Prioritize a narrow demonstrable contract.

**Exit condition:** at least one contract candidate has a concrete consumer, a behavioral specification, and realistic negative tests.

## Phase 2 — Providers and conformance (in progress)

- `machine-observation/1` now has an experimental, read-only Linux provider and bounded conformance tests; MNCS-Alpine is its first consumer.
- `clock-observation/1` has a separate experimental, read-only Linux provider and bounded conformance tests. Its wall-clock accuracy is unknown; its monotonic sample is boot-scoped and excludes suspend. The provider has run in a disposable Alpine 3.25.1 x86_64 guest under Python 3.14.11 and produced a complete record through a direct pinned-SSH invocation.
- MNCS-Alpine registers an MNCS clock consumer. Environment-hosted verification accepted the retained guest record and rejected seven invalid variants. The same consumer ran inside an identity-rotated Alpine clone before and after a guest-only reboot, accepting one valid record and rejecting seven invalid variants on both boots. First it used a host-built CLI under `gcompat`; a later run copied a guest-built musl CLI into the clone and repeated the consumer check before and after reboot. The latter used six already-staged, individually hash-verified Stdlib modules, with no archive, app files, or module files transferred. The provider record was captured earlier by a direct pinned-SSH run on another Alpine guest; neither clone run invoked the provider through Environment. Native musl CLI consumer execution is demonstrated, but the provider remains Python, guest access still uses strict SSH, and no standalone Platform service is established.
- The updated MNCS-Alpine machine-observation consumer validates required keys and recognized statuses across all six fact groups, with positive CPU/memory checks. Its Environment host test passed two valid records and rejected 12 invalid inputs using the selected Platform checkout at revision `8ea4439f9020a96062a99838b531ec4ea376ffb0`.
- The pushed-main `machine-observation/1` provider from revision `a4d455d65c75b47372c0392408bf5b6c287350ab` was copied with a verified SHA-256 to Alpine guest `mx-20261220-1`. The tracked verifier run used the guest-built native musl Language CLI, accepted two valid records, rejected 12 invalid inputs, and confirmed nonempty provider JSON within the 1,024-byte consumer bound. The raw record and exact byte count were not retained. This direct pinned-SSH check does not establish Environment-bound guest invocation or a native Platform service; its detailed receipt is in the local `mncs-alpine` project at `evidence/2026-12-20-mx-20261220-1-platform-observation-consumer-verification-current-main.json`.
- Exercise a second constrained or independent implementation to expose accidental Linux assumptions.
- Record performance, reliability, capability absence, and safety evidence.

**Exit condition:** the same consumer can change provider without semantic regressions or code changes to its domain logic. The current consumer results use one retained Linux-provider record and do not satisfy this cross-provider exit condition.

## Phase 3 — Environment integration

- Let Environment acquire and coordinate Platform capabilities under existing authority.
- Ensure projections, ambient repair, and diagnostics remain Environment responsibilities.
- Verify reduced host-specific knowledge and coordination work for agents.

**Exit condition:** a working consumer demonstrates measurable operational burden reduction rather than merely additional tool activity.

## Later possibilities, not current deliverables

- Dedicated minimal LFS deployment on worker-03 after self-hosting maturity.
- Windows/macOS providers based on real user demand and conformance evidence.
- Compatibility projections such as terminals, filesystem views, or hosted guests.
- A bare-metal boot substrate, native provider, or hypervisor if MNCS reaches the necessary compiler/runtime and hardware maturity.

Avoid prematurely introducing a kernel, a universal ABI, a mandatory filesystem, or speculative language/runtime requirements merely to populate this repository.
