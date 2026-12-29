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

## Compile a scalar function into a GPU map

Use Gen 10 with mncs-compiler db3a7b0 or compatible and a current canonical VM.
For remote placement, also install mncs-fabric d9f56d2 or compatible source
before building. MNCS_PROJECTS selects the parent directory of these checkouts.

```sh
vm=$HOME/Documents/Projects/mncs-vm/target/release/mncs-vm
sh providers/compute/build-map.sh map-bundle providers/compute/example.mncs mncs.compute.example::blend
(cd map-bundle && sha256sum -c SHA256SUMS)
python3 tests/map_conformance.py "$vm" map-bundle
python3 map-bundle/check_blend.py
printf '\002\001\002\003\004\005\006\007\010' |
  python3 map-bundle/run.py map-bundle --vm "$vm" --require-gpu |
  od -An -tu1
```

Expect 23 36 51 68. The example applies (a+b)×3+a×b independently
to each pair of bytes. The packet layout matches the matrix contract
above, with output min(255, f(A[i], B[i])). Use check_blend.py --vc4
on the Pi. Both test utilities above assume the example function.

Replace the source and module::function arguments for another map.
A source function takes two u64 arguments and returns one u64. The current
selected SSA 0.5 subset accepts one straight-line normal block with 1–8
definitions, checked addition, checked multiplication and byte constants.
Return the final definition. Every intermediate must stay below 2^24
for all byte inputs. Branches, loops, calls, effects, other arithmetic and
arbitrary buffer indexing are unsupported. Discard incomplete builds.

The transport projects identities and typed rows from fresh compiler output.
MNCS selects operations, checks register use and arithmetic bounds, emits
Vulkan SPIR-V and VC4 ES statements, evaluates a CPU reference and ranks
devices. Python still handles SSA serialization, VM calls, driver bindings,
the surrounding ES shader and Fabric transport. GPU results are compared
with the entire CPU reference. This is a correctness path with no speed claim.
OpenCL remains specific to the earlier matrix contract.

### Opt-in scheduling through authenticated Fabric

Use the controller account's Python environment with the Fabric client.
Repeat --fabric-worker for each authorized destination (1–8). Only list
workers authorized to receive the compiled kernel and input. For example:

```sh
python3 map-bundle/run.py map-bundle --vm "$vm" \
  --fabric-worker "$FIRST" --fabric-worker "$SECOND" < request.bin > result.bin
```

Each available worker with a fresh Python capability receives the compiled
kernel, bounded driver adapters and a synthetic probe. Up to four devices
are tried per worker. The caller checks returned probe bytes and ranks
successful devices using the Fabric MNCS module. Discrete precedes integrated,
virtual and VC4. Equal scores use stable inventory order after sorting worker
IDs. Probes expire after 120 seconds. Only the selected worker receives the
actual input. A membership/session change, mismatched result, failed dispatch
or no eligible GPU stops execution. No remote request falls back to the CPU.
Receipt identities are printed on stderr. Physical device labels come from
the worker driver and are not attestation. This does not install a service,
grant device access or change placement for unrelated jobs.

### Map qualification

The blend kernel passed N=1,2,3,17,32 on each of the nine devices in the
hardware table. SPIR-V validation passed for Vulkan 1.0. The two unavailable
environments still lacked Vulkan loaders. Hardware runs included both
driver paths on the P620 and native ARM64 Alpine execution on VC4.
The live scheduler selected the RTX 4060 Laptop after probing two eligible
workers. The packet with A=[2,3,4,5] and B=[5,6,7,8] returned [31,45,61,79].

## Floating-point branches and indexed reductions

Build with Gen 10, mncs-compiler 947c2d9 and mncs-fabric d9f56d2 or
compatible successors. A fresh bundle is required for the new Fabric probe
filter. Use trusted source and verify the bundle against a trusted manifest.

```sh
vm=$HOME/Documents/Projects/mncs-vm/target/release/mncs-vm
sh providers/compute/build-map.sh fold-bundle providers/compute/example_fold.mncs mncs.compute.fold_example::combine fold
(cd fold-bundle && sha256sum -c SHA256SUMS)
python3 tests/fold_conformance.py "$vm" fold-bundle
python3 fold-bundle/check_fold.py --batch
printf '\002\001\000\220\210\000\000\170\204\001\001\001\000' |
  python3 fold-bundle/run.py fold-bundle --vm "$vm" --require-gpu |
  od -An -tf4
```

The example returns −0.25 and 0.5 in that order. For the Pi use
`check_fold.py --vc4`. Both conformance commands assume the supplied example.
For remote execution replace --require-gpu with the authorized Fabric
worker options above. The scheduler probes the exact kernel. Native Fabric
capability 262144 is specific to this profile. A successful byte map cannot
establish fold readiness.

### Source subset

The scalar entry takes two f64 arguments and returns one f64. It compares
the ordered arguments with > or < and returns one addition, subtraction or
multiplication of those same arguments on each path. For a dot product use
a*b on both paths and select sum. A second tested program used a<b, a−b
on true and a×b on false. Other control flow, arbitrary pointers, atomic
writes and unconstrained floating-point inputs remain unsupported.

The VM evaluates f64. The GPU consumes exact signed sixteenths, computes
in binary32 on Vulkan or highp on VC4 and emits little-endian IEEE binary32
with positive zero. The bounded domain makes every intermediate exact.
A result must match the VM bit for bit. There is no tolerance or silent
narrowing of general f64 values.

### Request bytes

* Start with N, group width W and reducer R. N is 1–32. W is positive
  and divides N. R is 0 for sum, 1 for minimum or 2 for maximum.
* Follow with N rows of four bytes each, A, B, indexA, indexB.
  Decode a value byte as (byte−128)/16. Lane i reads A from row indexA[i]
  and B from row indexB[i]. Both indices must be below N. Reads may repeat.
* Finish with N/W destination bytes forming a permutation of 0 through
  N/W−1. Group g reduces W consecutive lanes starting at g×W and writes
  its single result at destination[g]. Width 1 gives a gather and scatter
  map. Width N gives one reduction. Writes never alias the input or each other.

MNCS owns operator selection, reference arithmetic, index validation,
Vulkan word generation, VC4 branch generation and probe ranking. Python
still handles selected-SSA graph traversal, transport, defensive driver
checks and device APIs. VC4 uses vertex and fragment templates for texture
access, reduction and output conversion. No driver or privileged service
is installed by this build.

### Qualification and known issue

The same example SPIR-V passed 36 cases per device on the eight Vulkan
GPUs in the hardware table, using --batch with a shared instance and fresh
logical devices. VC4 passed the same 36 cases on physical Alpine. The
VM also refused 12 malformed layouts and three invalid programs. A live
Fabric job selected a discrete GPU and returned the two expected floats.
Worker-04 and the Alpine guest still lacked a Vulkan loader.

Repeated fresh Python processes on the Windows Intel GPU intermittently
reported an integer divide-by-zero exception inside vkCreateDevice before
shader execution. Single-instance batch qualification passed, but does
not establish reliable cold starts. The one-shot provider reports the
failed Vulkan call. No failed device is counted as a successful probe.
