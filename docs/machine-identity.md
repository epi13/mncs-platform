# Native machine identity application

## Current behavior

`programs/platform-machine-identity.mncs` is a native MNCS application for
normalizing and fingerprinting a bounded machine-ID value. It uses the standard
MNCS SHA-256 and JSON-emission modules and consumes one typed stdin view from
the `mncs.std.application.v1` context. The Language launcher bounds this view
to 1,024 bytes; the application accepts only the 32-byte value plus an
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

## Boundary and limits

This is native Platform-owned value processing, not a Linux provider: the
application has no path semantics and cannot inspect file type or resolve a
path. A caller or provider must select the file and provide its bytes. A Linux
adapter that opens `/etc/machine-id` must preserve the Python provider's
regular-file and `O_NOFOLLOW` checks before passing bytes to the application.
The application does not replace the Python machine-observation provider or
claim a secure direct file read.

The native application was first written against `host_read`. The existing
Alpine guest CLI predates that launcher option, so the application boundary is
now typed stdin, which the guest CLI supports. This preserves the native
validation and hashing logic while leaving OS-specific reads in a provider
boundary. A complete native machine-observation provider must retain the
existing consumer's status and output contract and demonstrate equivalent
file-opening safety.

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
