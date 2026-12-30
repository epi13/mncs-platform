# Linux device contract

The module mncs.platform.linux_device.v1 provides one scalar entry for a freestanding ARM64 image, the Linux SDL transport and VM tests. All arguments and results are unsigned 64-bit values. Unused inputs are zero. Operation 1 normalizes keyboard, quit, wheel and context-menu events. Operations 2 and 3 validate rectangles and layer payloads, 4 selects resize, 5 authorizes a bounded capture, 6 selects the event wait in milliseconds, 7 resolves a hit, 8 advances first root, 9 validates a frame and 10 returns mount flags. Unknown operations return zero.

First-root mount slots 0 through 8 identify devtmpfs, proc, sysfs, the root volume, the Alpine bind, the trust bind and moves of dev, sys and proc. The adapter supplies the specific device and directory names. Stage 4 waits at most twenty times. The freestanding ABI must refuse execution outside PID 1 and must treat a failed mount or root switch as fatal.

The startup function sequences the post-switch provider. Codes 10 through 13 are loopback, device manager and two coldplug passes. Codes 20 through 24 load board modules, 30 settles devices, 31 sets regulatory region, 32 brings up Wi-Fi, 33 sets service ownership and 40 completes the workspace. The caller reports the previous effect result. Optional device modules may already be built in.

The probe callable takes no arguments. It returns 8 for the expected contract. It exercises pure decisions only. Physical presentation and boot evidence belong to the consuming system.

## Alpine SDL2 and startup arguments

Device operation 12 takes the SDL2 event type, key symbol, modifiers, mouse button, wheel Y as a 32-bit word and window event code. It returns zero for ignored events, a printable key, or a request for hit testing (256), presentation (257), size readback (258) or refresh (259). The SDL2 adapter verifies the constants against its target headers. It owns the SDL event union, window and graphics buffers.

The startup_argv callable returns a bounded vector of NUL-separated arguments for the selected Linux startup operation. Empty means no command is available. The caller directly executes the trusted image's vector without shell expansion. The settle_ms callable supplies the delay after the device settle command. These operations are for a trusted, verified boot artifact only.

All four native linux_device tests passed with mncs-gen10 test. Alpine qualification compared 567 generated device decisions against the VM, checked all 15 startup steps and rendered five dummy SDL frames on the Pi.
