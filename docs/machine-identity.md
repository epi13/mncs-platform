# Native machine identity application

## Current behavior

`programs/mncs/platform/machine_identity_core.mncs` owns the MNCS value
normalization, validation, SHA-256 fingerprint and JSON result. The application
`programs/platform-machine-identity.mncs` consumes one typed stdin view from
`mncs.std.application.v1` and calls this shared core. The Language launcher
bounds the view to 1,024 bytes; the core accepts only the 32-byte value plus an
optional newline.

The input is exactly 32 ASCII hexadecimal digits, optionally followed by one
newline. Uppercase input is normalized to lowercase before SHA-256. The
application returns the first 128 digest bits as 32 lowercase hexadecimal
characters. An all-zero input is `unknown`; malformed input is `unavailable`.
The result is a compact JSON object with `status` and `value`, capped at the
64-byte output available from the JSON writer. It does not claim uniqueness,
attestation, or freshness.

The registered conformance test runs the application through `mncs run-app`
with bounded stdin fixtures. It checks a known SHA-256 result, case
normalization, optional newline handling, all-zero identity, malformed lengths
and characters, and launcher rejection of input beyond 1,024 bytes.

## Linux provider composition

`src/mncs_platform/machine_identity.py` provides the experimental
`machine-identity-value/1` capability. Its registered invocation opens
`/etc/machine-id` with
`O_NOFOLLOW`, checks that the opened descriptor is a regular file, and reads at
most 65 bytes. Missing identity is `unknown`; unsafe or unreadable paths are
`unavailable`. The adapter passes file bytes to the native application through
the selected Language CLI and Stdlib, then emits a bounded provider record. It
never emits the raw file contents.

The CLI invocation has a 15-second deadline and a 2,000,000-step budget. The
adapter drains its pipes incrementally, retains at most the application's
64-byte result view, and terminates the invocation if stdout exceeds that
bound or stderr emits any bytes. Timeout, overflow, launch failure, or a
nonconforming application result becomes `unavailable`.

Environment declares the provider's fixed invocation and toolchains in
`.mncs/project.json`. `linux-native-machine-identity-provider-conformance`
covers a known digest, uninitialized and malformed input, oversized input,
symlink refusal, non-regular files, and missing files. The live check exercises
the selected host's actual `/etc/machine-id` path.

## Boundary and limits

The registered value provider is native MNCS application code, while file
access still runs in a Python Linux adapter. The shared core is also called by
`programs/platform-machine-identity-filesystem.mncs`, which searches one
explicit `fs_root` grant, rejects non-regular and symlink entries, reads at
most 64 bytes, and returns the same compact fact. A bounded test adapter invokes
that program through `mncs call`, holds at most 4 MiB of CLI output in memory,
and discards the effect report after extracting the fact. It never logs or
persists the report because filesystem provenance can include a content digest.

The filesystem experiment runs through Language's `mncs-research-bytecode`
path. Filesystem effects are refused by the compiled WASM, C11, LLVM IR and
Cranelift backends. The filesystem program is not the default registered
provider invocation: the Fedora host's broad `/etc` grant currently fails
closed when the runtime encounters an unreadable entry during its bounded tree
snapshot. The exact-file Python adapter remains the live path, using
`O_NOFOLLOW`, a regular-file check, and a 65-byte maximum read. The FS program
is proven on bounded fixture roots; it has not yet been demonstrated against
the Alpine guest's `/etc` tree.

The provider does not replace the complete machine-observation provider or
claim attestation.

The native application was first written against `host_read`. The existing
Alpine guest CLI predates that launcher option, so the application boundary is
now typed stdin, which the guest CLI supports. This preserves the native
validation and hashing logic while leaving OS-specific reads in a provider
boundary. Replacing the registered path adapter requires an FS realization
that can admit the actual guest root without unbounded tree traversal. A
complete native machine-observation provider must retain the existing
consumer's status and output contract and demonstrate equivalent file-opening
safety.

## Verification

Run the local test with the selected Language CLI and canonical Stdlib library:

```bash
MNCS_BIN=/path/to/mncs \
MNCS_LIBRARY_PATH=/path/to/mncs-stdlib/library \
python3 -m unittest discover -s tests -p test_native_machine_identity.py -v
```

The native application requires the standard modules `mncs.std.application.v1`,
`mncs.std.json_emit.v1`, and `mncs.std.sha256.v1` from the selected library.
The dated result, toolchain and library revisions, exact output digest, and
known limits are recorded in
[`evidence/2026-12-20-native-machine-identity-app.json`](../evidence/2026-12-20-native-machine-identity-app.json).
The application-backed Linux provider, its Environment binding, bounded live
test, and safety limits are recorded in
[`evidence/2026-12-21-native-machine-identity-provider.json`](../evidence/2026-12-21-native-machine-identity-provider.json).
The subprocess output and deadline bounds are verified in
[`evidence/2026-12-21-native-machine-identity-bounded-execution.json`](../evidence/2026-12-21-native-machine-identity-bounded-execution.json).
The shared MNCS core and root-granted filesystem experiment are recorded in
[`evidence/2026-12-21-native-machine-identity-filesystem-experiment.json`](../evidence/2026-12-21-native-machine-identity-filesystem-experiment.json).
