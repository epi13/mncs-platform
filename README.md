# mncs-platform

**Machine-native platform abstraction and capability translation for the MNCS ecosystem.**

`mncs-platform` defines the contracts through which MNCS systems obtain foundational machine capabilities without depending on Linux, Windows, macOS, a particular virtual execution mechanism, or a future bare-metal implementation.

> **Foundational principle:** MNCS defines the capabilities it requires. Platform providers fulfill those capabilities. MNCS Environment coordinates their use and projects relevant state to consumers.

## Native launcher

Install Gen-10 on PATH with sibling mncs-stdlib, mncs-test and mncs-vm
checkouts. Run the six suites listed in `.mncs/project.json`. On Windows
prefix launcher commands with `mncs-gen10.exe run-launcher`.

```bash
bin/mncs-platform contract-tests --step-budget 128000000 --format json
bin/mncs-platform clock --args tests/unavailable-clock.json
bin/mncs-platform observe --grant-read proc_loadavg=/proc/loadavg --grant-time clock_cap
```

The last command requires Linux. The clock route evaluates a supplied
sample. Neither route supplies the retired full Linux observation record.
The durable replace routes require an explicit filesystem grant. CI uses
a fresh directory and checks the original files on every rejected write.

## Status

**Gen-10 native MNCS implementation.** All maintained platform contracts, observation/classification semantics, surface framing rules, VM capability bindings, and verification suites are implemented in pure MNCS (`src/platform/*.mncs` and `tests/native/*.mncs`) without host-language code in those native paths. The [experimental compute providers](docs/compute.md) use Python and shell adapters in `providers/compute/` and a Python integration harness in `tests/compute_provider.py`. See [docs/native-bootstrap.md](docs/native-bootstrap.md) and [evidence/gen10-native-platform-convergence-20261226.json](evidence/gen10-native-platform-convergence-20261226.json). Replaceable OS syscalls and display/audio backends remain explicit external host capabilities rather than maintained source in this repository.

An MNCS application now validates and fingerprints a machine-ID value from a
single bounded stdin view. Its conformance test covers canonicalization,
hashing, uninitialized identity, malformed data and the runtime input bound.
The application does not open Linux paths itself and does not replace the
complete machine-observation provider. See the
[machine identity note](docs/machine-identity.md).

MNCS-Alpine has MNCS-authored consumers for both observations. The clock provider
from `mncs-platform` commit `8f4db82879d911f75fed04e248090579cb063c0f` ran under
Python 3.14.11 in Alpine 3.25.1. Its retained 649-byte record was consumed by the
MNCS application in an identity-rotated Alpine clone before and after a
guest-only reboot. The application accepted one valid record and rejected seven
invalid variants on both boots. That run used a host-built glibc CLI under
`gcompat`; it did not establish native musl execution, a standalone Platform
service, or Environment-directed guest invocation. The record SHA-256 is
`cfc0a892b85f2dc28ab6ff933379db904a79c4e2a0b4cd1959d68f899dce10f0`; detailed
receipts are maintained by the local, non-Git `mncs-alpine` project.

A later run copied a guest-built musl CLI from `mx-20261219-4` into the
identity-rotated `mx-20261220-1` clone under a separate filename. Its SHA-256
matched the source; Alpine resolved the musl loader and `libgcc_s.so.1`, and
Language inventory reported profile `0.19`. The same MNCS clock consumer
accepted one valid record and rejected seven invalid variants before and after
reboot. It used the six individually hash-verified Stdlib modules already in
the clone; no application files, module files, or Stdlib archive were
transferred for this run. This demonstrates native musl CLI execution of the
consumer in the Language VM. The provider remains Python, the run used direct
strict SSH, and it does not establish a native Platform service or
Environment-directed guest invocation. The detailed receipt remains in
`mncs-alpine/evidence/2026-12-20-mx-20261220-1-native-musl-platform-clock-consumer.json`.

On 2026-12-21, the pushed-main machine-observation provider from Platform
revision `c767c7971626bd1041733bfd891438647f194ea2` was copied to Alpine guest
`mx-20261220-1`; the 19,262-byte source matched SHA-256
`d8a34864d6574b4299133a9e2634ed657db5f43e3e4dec9de502b68b5c7dd672`. Python
ran the provider once and produced 1,007 bytes with SHA-256
`b78d506fd81a9e0a10755073c4e1c235e418db257babcdcf7fee2732b6661757`. The
updated consumer verifier exited successfully, accepting two valid records
and rejecting 12 invalid inputs through the guest-built native musl Language
CLI. The raw record was not retained. This is direct pinned-SSH guest evidence;
it does not establish a native Platform service or Environment-bound guest
execution. The exact receipt is in
[`evidence/2026-12-21-mx-20261220-1-platform-observation-current-main-recheck.json`](evidence/2026-12-21-mx-20261220-1-platform-observation-current-main-recheck.json).

Neither provider is production-hardened, and cross-OS portability is unproven.
Machine identity is not attested, resource observations are not reservations,
and wall-clock accuracy is unknown. No kernel, bootloader, hypervisor, stable
API, or portability guarantee is provided.

The near-term purpose is to make platform dependencies identifiable, separately owned, testable, and eventually replaceable as MNCS Language, Compiler, and Environment mature.

## Scope

`mncs-platform` is the authority for:

- **Capability contracts:** platform-neutral requirements, semantics, constraints, and failure behavior for foundational operations.
- **Provider boundaries:** interfaces and adapters that fulfill those contracts on a host or native substrate.
- **Capability discovery:** faithful declarations of what a provider can and cannot supply.
- **Provider conformance:** evidence that implementations satisfy the same contracts, including failure and security behavior.
- **Portability evidence:** tracking and reducing host-specific assumptions without hiding essential platform differences.

It does **not** own language semantics, compiler correctness, agent coordination, environmental recovery policy, project context, domain records, or consumer-facing projections. Those remain with their respective MNCS authorities.

## Conceptual relationship

```text
MNCS consumers (Language/Compiler, Environment services, tools, workloads)
      |           environmental policy and projections remain in Environment
      v
Platform-neutral capability contracts      [mncs-platform authority]
      |
      +-- Linux provider                    [initial candidate]
      +-- Windows / macOS providers          [future candidates]
      +-- virtualized or hosted providers    [future candidates]
      +-- bare-metal provider                [long-term candidate]
      |
Host operating system, virtualization substrate, or native hardware
```

This is a **contract boundary**, not a mandatory central runtime proxy. Once authorized access is established, hot-path work should not need to round-trip through Environment or a single platform coordinator.

## Platform capability vs. compatibility projection

A **platform capability** is a mechanism MNCS consumes: execution, memory isolation, durable storage, clocks, events, or device access.

A **compatibility projection** presents an interface that a consumer expects: a terminal, POSIX-like filesystem view, or guest-visible virtual machine. Environment and the relevant domain authorities own the projection semantics; Platform can supply the underlying mechanisms. A Linux VM requires actual virtualization/emulation facilities, not only a projected description.

A native MNCS object store need not adopt filesystem paths as its authoritative representation merely because a compatibility view exposes files.

## Documentation

- [Authority and scope](docs/authority.md)
- [Architecture and integration boundaries](docs/architecture.md)
- [Capability contract design](docs/capability-contracts.md)
- [Machine observation contract and Linux provider](docs/machine-observation.md)
- [Experimental Linux memory sample transport](docs/linux-memory-sample.md)
- [Native machine identity application](docs/machine-identity.md)
- [Clock observation contract and Linux provider](docs/clock-observation.md)
- [Portability and verification strategy](docs/portability.md)
- [Development roadmap](docs/roadmap.md)
- [Architecture decision 0001: platform boundary](docs/decisions/0001-platform-boundary.md)
- [Contribution guidance](CONTRIBUTING.md)

## Initial direction

1. Inventory the Linux and host-specific dependencies that currently leak through MNCS tooling and Environment.
2. Separate true platform mechanisms from domain responsibilities and consumer-facing projections.
3. Exercise machine-observation/1 and clock-observation/1 through MNCS-Alpine, including actual-host facts and controlled absence or malformed-input cases.
4. Replace the temporary Python provider only when an MNCS-owned provider boundary has matching conformance evidence.
5. Introduce additional providers only when the contracts are proven by real consumers.

A minimal Linux From Scratch host on worker-03 could become a later deployment test **after** language/tool maturity, native conversion, self-compilation, and self-hosting. It is not the architectural foundation of MNCS and is not a current milestone.

## License

Licensed under [Apache License 2.0](LICENSE).

## Experimental compute

[Automatic GPU selection, MNCS-generated SPIR-V and device qualification](docs/compute.md)

[Compile an MNCS byte map and schedule a verified GPU worker](docs/compute.md#compile-a-scalar-function-into-a-gpu-map).

[Compile conditional floating-point kernels with indexed reads, reductions and scatter](docs/compute.md#floating-point-branches-and-indexed-reductions).

### IEEE compute programs

Run `sh providers/compute/build-ieee.sh /tmp/ieee` with sibling Compiler, VM and Fabric checkouts, then enter the new directory. Check the manifest with `sha256sum -c SHA256SUMS`. Run `python3 check_reference.py /path/to/mncs-vm` and `python3 check_ieee.py` separately. The latter requires a physical or virtual GPU and reports unsupported widths separately. The Compiler evidence file gpu-ieee-20261228.md defines the binary format.

For example, compute 1.25 + 2.5 on a GPU with the VM on PATH.

```sh
python3 -c 'import struct,sys; sys.stdout.buffer.write(bytes([4,1,2,2,1,0,1,2,0,0,0,0])+struct.pack("<8f",0,1.25,2.5,0,0,0,0,0))' | python3 run.py . --require-gpu | od -An -tf4
```

Omit --require-gpu for verified local selection with VM fallback. Use --cpu for reference only. With the Fabric client installed, --fabric-worker WORKER selects among explicitly authorized destinations by precision probe and current session. Only the elected device receives the actual input. A mismatch fails remote execution. The reference runs first, so this path targets correctness measurement and does not claim a speedup.

MNCS owns bit arithmetic, branching, memory semantics, shader emission and ranking. Python still marshals buffers and calls Vulkan and Fabric. Devices advertising float controls use strict modules. Other f32 devices with shaderFloat64 use widened arithmetic and explicit tiny-value conversion. Other results also require byte-for-byte agreement. These are bounded programs with lane-local addressing.

Hardware qualification on December 28 covered 11 groups per width on dev, Worker01 and Worker03 (P620 and UHD 630 each), plus the Windows RTX 4060 Laptop GPU. Windows Intel UHD passed f32 and lacks shaderFloat64. Worker04 and the Alpine guest lacked a Vulkan loader. VC4 retains the GLES fold path.
