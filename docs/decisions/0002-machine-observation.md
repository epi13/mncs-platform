# ADR 0002 — Bounded machine observation provider

- **Status:** Experimental
- **Date:** 2026-12-18
- **Scope:** `machine-observation/1` contract and first Linux provider

## Context

MNCS-Alpine needs real operating-system, architecture, processor, memory and
capability facts before it can make an honest readiness decision. The existing
Platform repository defined boundaries but had no provider. A real Linux
consumer can test a narrow observation contract without turning Linux paths,
host identifiers or scheduling policy into portable MNCS semantics.

## Decision

Introduce the versioned `mncs.platform.machine-observation/1` JSON record and
an experimental, read-only Linux provider in `src/mncs_platform`. The provider
reads a fixed, bounded allowlist using the Python standard library, reports
each fact with status and source, and fails instead of truncating its output.
MNCS-Alpine consumes the record through a native MNCS application that checks
the record version, required fields and JSON structure.

The provider never derives an instance identity from `/etc/machine-id`, a
hardware serial or another clonable value. An optional operator-supplied ID is
reported as configured, with no uniqueness or authenticity claim. Unknown
libc, architecture and cgroup facts remain unknown or unavailable. Resource
observations are not reservations, readiness approvals or security proofs.

## Consequences

- Linux paths and cgroup-v1/v2 parsing stay in the provider; consumers use the
  versioned record.
- The Linux implementation can be tested on Fedora and Alpine without exposing
  the physical worker's unrelated state or credentials.
- The provider is a temporary host-language boundary. It does not establish
  native provider execution, Environment integration, identity management, or
  portability to another operating system.
- The record's wall-clock timestamp cannot serve as a monotonic clock or prove
  freshness. Environment retains those policy responsibilities.
- A future provider can implement the same record only after conformance tests
  establish equivalent fact and failure semantics.

## Revisit when

A real second provider, Alpine guest run, or native Platform boundary exposes a
material mismatch in identity, resource, clock, freshness or failure semantics.
