# Experimental SDL3 surface provider

The Alaska Duck Hunt native application needs a window, monotonic deltas,
pointer and key events, texture and font rendering, and decoded sound.
This provider binds those facilities for a trusted local application on
Linux x86-64. It contains no simulation or game policy. The interim C ABI
adapter is necessary because the C11 realization has no native SDL imports.

The provider supplies Unix seconds to desktop.app.utc_date before boot
and when sampling a live date. The callback returns YYYYMMDD or zero on
failure. It must be pure and callable before a root exists. With
MNCS_LIVE_DATE the valid_date callback validates replay day numbers.
Calendar rules belong to the MNCS application and stdlib. The C11
backend still needs the provider for the actual wall-clock read.

The linked MNCS module desktop.app supplies boot(seed, UTC YYYYMMDD, saved),
checkpoint(root), input(root, delta milliseconds, x, y, button, key,
held, moved), draw(root, index) and inspect(root, index).
Coordinates are logical pixels. Input uses SDL button IDs and scancodes,
with zero for no press. A frame consumes at most one press. Interactive
deltas cap at 100 ms. The engine.platform.surface module supplies
live_delta, frame_delay and held_key. The provider reads the clock and
keyboard and applies the requested delay. Replay retains its explicit
timing and held mask. The display list terminates at End or Exit and may
contain at most 4096 commands. See engine.platform.surface for the Paint ABI.
Only little-endian C11 cell layout v0.1 is supported. layout.jq projects
the reachable App record tree from the compiler artifact. The bridge copies
that tree after each update and resets scratch allocation before each draw.
The retained tree is bounded to 1 MiB and 64 levels. Views are rejected.

The executable reads resources.txt beside itself, or a descriptor given on
the command line. Its first line gives width, height and title. Remaining
lines bind integer resource IDs to text or paths. Treat these as trusted
local inputs. This provider is not a file access sandbox. MNCS_FONT can
override the default Adwaita font. No network access is needed.

Live runs load an opaque checkpoint from checkpoint-v1.bin
in SDL_GetPrefPath("MNCS", title). Missing data starts at zero. Changes
replace the file by rename in the same directory. The application owns
the bit layout. Replay uses seed 12345, date 20000101 and an empty checkpoint
without reading or writing preferences.

With MNCS_PROFILE the application supplies the pure pre-boot callback
desktop.app.profile_words(bytes: i64, dated: bool) returning i64. A query
with bytes equal to -1 returns the current output size in 64-bit words.
For actual file lengths, return the same output size to accept the input
or zero to reject it. A missing file initializes to zero without a length
check. An empty file has a length of zero and requires explicit acceptance.
The provider limits the profile to 128 words and dated records to one.
It rejects oversized inputs, zero-fills missing words and writes only the
current output width. Do not combine MNCS_PROFILE with fixed-size defines.

By default the checkpoint contains one signed 64-bit word. An application
can compile the provider with MNCS_CHECKPOINT_WORDS between 2 and 128
and implement save_word(root, index) and restore_word(root, index, value).
The latter returns a new root. Word zero always uses boot and checkpoint.
The extra words start at zero, and restore receives nonzero words in index
order. Existing single-word files are accepted and extended on the next
change. Define MNCS_PREVIOUS_WORDS to accept one additional exact legacy
word count. Missing words start at zero. All other sizes are rejected
before boot. A single rename commits all
words, so a partial update never replaces the previous checkpoint.

With MNCS_DATED_WORD, index -1 in save_word and restore_word represents
one independent signed 64-bit value for the UTC date passed to boot.
The provider appends .YYYYMMDD to the selected checkpoint path. Missing
values start at zero. Only nonzero values are restored. Each file is
replaced atomically, but the two writes are independent. Stateless replay
does no file I/O for either value.

With MNCS_LIVE_DATE and MNCS_DATED_WORD, a change in the UTC date
queries save_word at index -2 before input. Zero defers the transition
until another frame. Otherwise the provider switches checkpoint paths,
calls restore_word at -2 with the new YYYYMMDD, then at -1 with the
stored value (including zero for a missing file). The -2 control value
is never stored. A replay line containing `@utc YYYYMMDD` changes the
observed date for subsequent events without consuming a frame.

For replay, pass descriptor, event file and output BMP. Each line supplies
delta, x, y, button and scancode. Optional sixth and seventh fields are
the held-key mask and pointer movement flag. Bits 0 through 25 represent
letters A through Z and bits 26 through 29 are right, left, down and up.
Legacy five-field rows specify no held keys and an absolute pointer event. The dummy video and audio drivers run the
same command loop. Each trace line contains frame index, eight application
observations and retained bytes. Invalid commands, unreadable textures,
invalid frame budgets or runtime failures terminate with an error. Audio
device initialization failure permits silent execution. An empty event file
must fail. The consumer has a deterministic native-check target.

Texture commands consume the low byte of the color field as opacity and
the signed value field as clockwise millidegrees. Rotation uses the bottom
center of the destination rectangle. Every draw resets texture alpha,
including ordinary full-opacity sprites sharing a cached atlas.

Transport (kind 8) precedes sound commands. Value 1 suspends all loop
and one-shot stream devices. Value 0 resumes those same queues. Value 2
discards suspended streams when leaving a scene. Repeated states are
idempotent. Sound commands are ignored during suspension.

Sound commands use sx as the channel and value as gain in millionths plus
one. A zero value keeps the original full-volume one-shot convention.
The engine.platform.surface playback callback is required. It selects
the stream operation from the channel, gain, previous voice and queue
state. Channel zero starts one-shots. The sw field sets a fixed limit
per resource from one to eight. Zero retains single-voice behavior.
The sh field holds a one-shot fade-in duration in milliseconds. Zero
keeps an immediate start. Link the engine surface volume and onset
callbacks. The engine decodes the command gain and supplies one scale
per source frame after filtering, shared by both stereo channels. The
provider stops querying once the scale reaches unity.
The provider allocates streams lazily and clears only the selected
voice when the engine rotates back to it. Channels 1 through 15 maintain continuous
playback while requested every frame, replacing their source on ID change.
A gain of zero releases the channel. The provider queues another copy of
the Ogg when 64 KiB or less remains. Long stalls can interrupt playback.

An optional scratch directory following the replay BMP enables a separate
replay-checkpoint.bin for storage tests. It never selects the live profile.
Without this argument replay remains stateless.

## Spatial one-shots

Compile with MNCS_SPATIAL_AUDIO to link the engine.platform.surface
silence and stereo callbacks from the generated program. A Sound command with sy
greater than zero requests mono input at that sample rate and stereo
output. Channel zero is required. The x and y values carry the channel
weights, width and height carry normalized filter coefficients, and
the usual stream gain remains in value. The engine computes the
coefficients, advances filter history and weights both outputs.
The layout generator verifies six f64 cells in StereoFrame. The adapter
copies the first two cells to SDL as floats and keeps only the last
frame across decoder blocks. Ordinary sounds and continuous loops keep sy at zero.

## One-shot replacement

Sound color carries the release duration in milliseconds. Zero retains
immediate replacement. Link the engine surface release_ratio callback.
When reusing a stream with queued audio, the adapter keeps its logical
device alive while the new shot starts. The engine supplies the ratio for
1024 equal intervals. The adapter expands this into an immutable gain table
before registering the SDL postmix callback. The audio thread interpolates
at the actual output rate and never enters the MNCS arena.

The main thread detaches completed callbacks before destroying their
streams. Pause includes outgoing voices. Resume with discard drops them.
Up to 32 outgoing streams can overlap. If every slot is busy, the adapter
reuses the selected stream immediately without allocating another device.

## Live window controls

With MNCS_WINDOW_FLAGS, desktop.app.window_flags(root, key) returns an
i64 after each live input update. Bit 0 hides the system pointer while
the application renders its own cursor. Bit 1 requests a fullscreen
toggle for this frame only. The provider passes the nonrepeating key
press, or zero if none, and reads the actual SDL window state before
toggling. Presentation changes do not resize the logical canvas.
Unsupported requests are logged and leave the game running. Replays
never change fullscreen or cursor visibility.
