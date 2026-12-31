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
