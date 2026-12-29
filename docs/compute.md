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

Expect 19 22 43 50. Use --cpu for explicit MNCS CPU execution.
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

## Automatic dispatch

Run the generated bundle with a trusted local VM. The default now discovers
devices. Use --require-gpu for qualification or --cpu to prevent device access.
An explicit --provider still runs only the selected executable.

```sh
(cd compute-bundle && sha256sum -c SHA256SUMS)
python3 compute-bundle/vulkan.py --list
python3 compute-bundle/qualify.py
# On Raspberry Pi VC4 instead, run python3 compute-bundle/qualify.py --vc4
printf '\002\001\002\003\004\005\006\007\010' |
  python3 compute-bundle/run.py compute-bundle --vm "$vm" --require-gpu |
  od -An -tu1
```

The pure MNCS choose function ranks discrete, integrated and virtual Vulkan
devices, then an optional trusted OpenCL GPU executable named product-cl in
the bundle, then VC4 on Linux. Ties use discovery order. A failed launch or
nonzero exit removes that candidate. Exhaustion selects CPU unless prohibited.
A successful exit with wrong data stops the request. Software Vulkan CPU
devices are excluded. Selection is local, per invocation, without benchmarks
or persistent caching. No automatic network dispatch occurs.

MNCS product_spirv.v1 emits a fixed Vulkan 1.0 SPIR-V module through the VM.
The packer serializes little-endian words. Vulkan transport requires a 64-bit
host, a loader, a compute queue and coherent host-visible storage. The VC4
compatibility adapter uses EGL and an ES 2.0 fragment shader. Vulkan ABI
calls, process transport and VC4 shader code remain host-specific. This
does not lower arbitrary MNCS programs or eliminate the OS driver.
OpenCL still requires an online compiler. Vendor NPUs and TPUs require further
providers. Use only trusted bundle directories, including the optional executable.

## Hardware qualification, 2026-12-28 Alaska time

The independent qualification harness compared every cell at N=1,2,3,17,32
including a saturating product. No CPU fallback was allowed.

| Host | Passed devices | Path |
| --- | --- | --- |
| Dev | Quadro P620, Intel UHD 630 | Vulkan |
| Worker-01 | Quadro P620, Intel UHD 630 | Fabric, Vulkan |
| Worker-03 | Quadro P620 (NVK), Intel UHD 630 | SSH, Vulkan |
| Collamore02 Windows | RTX 4060 Laptop, Intel UHD | Fabric, Vulkan |
| Pi Zero 2 W Alpine | VC4 V3D 2.1 | SSH, GLES |

Worker-03's isolated Fabric job saw only llvmpipe. The separate SSH run
used the host render devices. Worker-04 on FreeBSD reported Intel UHD 630
on PCI but no render node or Vulkan/OpenCL loader. Collamore02 Alpine
also lacked a Vulkan loader. Neither counts as a GPU pass.
