# Experimental portable compute

The first contract, `mncs.compute.matmul-u8-sat.v1`, accepts one byte N
(1–32), followed by two row-major N×N unsigned byte matrices A and B.
Return exactly N² bytes, each min(255, sum of unsigned products) for A×B.
No padding, scaling, rounding or intermediate saturation. EOF ends the request.
A provider implements this one operation as an executable receiving binary stdin
and returning binary stdout. Diagnostics go to stderr. No user kernel is accepted.

From Platform with sibling compiler and VM checkouts, Python 3 and Gen 10 built:

```sh
sh providers/compute/build-vm.sh compute-bundle
vm=$HOME/Documents/Projects/mncs-vm/target/release/mncs-vm
python3 tests/compute_provider.py "$vm" compute-bundle
# Optional GPU path requires OpenCL headers, ICD loader and a working vendor ICD.
cc -std=c11 -O2 providers/compute/opencl.c -lOpenCL -o product-cl
python3 tests/compute_provider.py "$vm" compute-bundle ./product-cl
printf '\002\001\002\003\004\005\006\007\010' |
  python3 providers/compute/run.py compute-bundle --vm "$vm" --provider ./product-cl |
  od -An -tu1
```

Expect 19 22 43 50. Omit --provider for explicit MNCS CPU execution.
Use --accelerator with the OpenCL provider for CL_DEVICE_TYPE_ACCELERATOR
instead of GPU. It tries up to 16 platforms and 32 devices per platform
in loader order. Exit 64 means invalid request, 69 unavailable, 70 execution
failed and 74 output failure. A failed device request never falls back to CPU.
The runner gives the trusted one-shot provider ten seconds and the VM sixty
seconds per call. Only use trusted local artifacts, executables and drivers.
The transport is not a sandbox. Device access, memory limits and isolation
remain host responsibilities.

For direct MNCS use, call mncs.platform.compute_live.v1::multiply in
programs/compute_live.mncs with executable path, working directory and packet
as byte views, src and stdlib library roots, and grant process_capability
only to that executable. This uses the research bytecode process effect.
Check verified before consuming values. The canonical VM executes the pure
multiply_cpu and verify functions with external process transport.
Both paths recompute every accelerated result in MNCS for qualification.
This is unsuitable for benchmarking throughput.

The OpenCL kernel requires an online compiler. CUDA branding alone is
insufficient. Vulkan-only devices and vendor NPU/TPU runtimes need separate
providers and exact conformance, including saturation, before use. No graphics,
general shader translation, automatic scheduling or fleet capability is implied.
