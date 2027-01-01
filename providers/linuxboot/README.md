# Linux boot provider

This Linux-only executable hosts the MNCS lifecycle and rolling policies. It implements process supervision, signed archive handling, durable files, network polling, VM RPC and resident requests. The native MNCS module in src/platform/linux_lifecycle.mncs supplies lifecycle decisions to the consuming image policy.

Run `CGO_ENABLED=0 go test ./...` and `go vet ./...` here on Linux. Build with GOOS=linux, CGO_ENABLED=0 and GOARCH=amd64 or arm64. Set main.operatorHome and main.producerURL with Go linker -X flags for the target image. Package with the corresponding compiled policy, trust files, VM and signed release. The executable is intended for the image's launch and controller entry points.

An immutable ARM64 generation may include /etc/mncs-display.json and
its detached signature in the mncs-alpine-root-display-v1 namespace.
The existing accepted boot archive and live runtime must still verify.
The new manifest binds the exact parent archive, runtime, build, epoch
and the file digests under /opt/g/ui. It does not advance the companion
channel. Missing or inconsistent evidence stops the display launch.
The root-owned /run directory holds numeric acknowledgements in mncs-ui.
The workspace user owns only that file. Display contents stay private.

## Pi live status and graphics

A generation with /etc/mncs-status-provider.json verifies a detached
mncs-alpine-status-provider-v1 signature, the accepted companion, runtime,
epoch, build and the installed launcher's digest. The original admission,
archive verification and resident challenge still run. The launcher runs
the rolling role under the operator UID. Its receipt records the provider
manifest hash. A missing or invalid signature on a selected manifest fails
the service. The standard path for other images is unchanged.

The line and JSON views are regenerated in /run/mncs-live-status on tmpfs.
Stable links preserve readers in the rolling status directory. A reboot
cannot expose yesterday's values as fresh proof. The journal, pending and
last-good records, event history, resident requests and durable application
state continue to use their original paths. A legacy atomic writer replaces
the links during fallback. The graphics and consumer observation files
in /run carry bounded numeric counters and have no authority over adoption.
