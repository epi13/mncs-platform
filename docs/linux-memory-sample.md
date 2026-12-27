# Linux memory sample transport

MNCS-Alpine needs the bytes behind a memory observation and the base
page size for direct VM execution of mncs.alpine.meminfo::observe.
This experimental adapter replaces the external getconf, od and awk
pipeline on minimal musl systems. It implements one Linux input binding.
The existing machine-observation/1 provider remains separate.

The process inherits the caller's rights. Run it unprivileged with a
trusted procfs mount under a supervisor that bounds elapsed time and
discards incomplete output. It accepts no paths. It opens only
/proc/meminfo for reading with a final symlink check, requires a regular
file and reads up to 4097 bytes. It obtains page size through sysconf.
It assumes a trusted mount namespace and provides no containment.
A successful exit returns a single VM argument array containing 1 to
4096 uninterpreted bytes and a positive u64 page size. The output is
under 94 KiB. No credentials, temporary files or network are required.
The optional --copy-to-fd3 writes the same raw sample to a caller-owned
descriptor for differential testing. The caller must protect both
outputs and discard both after any failure, signal or timeout. Reads
and writes may block. There is no internal deadline or atomic publication.
Missing or oversized input and incomplete writes are errors. Empty input
is rejected. There is no synthesized zero observation.

The MNCS consumer validates units, duplicates, supported page sizes and
the reserve calculation. A physical estimate does not account for cgroup
limits. It grants no authority to allocate resources or start a job.
The raw sample is Linux-specific. Other providers would require a matching
decoder or a separately qualified shared representation.

Compile providers/linux/memory_sample.c as C11 with a hosted Linux libc.
Only builds with MNCS_SAMPLE_FIXTURE read stdin. Run
`sh tests/check_memory_sample.sh` on a Linux build host for live and
fixture checks, cancellation, output failures and input limits. C remains
necessary at the sysconf and file I/O boundary until direct capability
bindings can supply the sequence. The JSON expansion is VM transport
overhead and a candidate for replacement with a bounded byte input.
