# Linux boot provider

This Linux-only executable hosts the MNCS lifecycle and rolling policies. It implements process supervision, signed archive handling, durable files, network polling, VM RPC and resident requests. The native MNCS module in src/platform/linux_lifecycle.mncs supplies lifecycle decisions to the consuming image policy.

Run `CGO_ENABLED=0 go test ./...` and `go vet ./...` here on Linux. Build with GOOS=linux, CGO_ENABLED=0 and GOARCH=amd64 or arm64. Set main.operatorHome and main.producerURL with Go linker -X flags for the target image. Package with the corresponding compiled policy, trust files, VM and signed release. The executable is intended for the image's launch and controller entry points.
