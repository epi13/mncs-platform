"""One-shot VC4 ES 2.0 compatibility provider. Reject software renderers."""

import ctypes as c
import os
import sys
from pathlib import Path

os.environ["EGL_PLATFORM"] = "surfaceless"
E = c.CDLL("libEGL.so.1")
G = c.CDLL("libGLESv2.so.2")
P = c.c_void_p
I = c.c_int


def pointer(fn, *args):
    fn.restype = P
    return P(fn(*args))


d = pointer(E.eglGetDisplay, None)
if not E.eglInitialize(d, None, None):
    raise RuntimeError(hex(E.eglGetError()))
config = P()
num = I()


def ints(*args):
    return (I * len(args))(*args)


attrs = ints(0x3033, 1, 0x3040, 4, 0x3024, 8, 0x3023, 8, 0x3022, 8, 0x3021, 8, 0x3038)
if not E.eglChooseConfig(d, attrs, c.byref(config), 1, c.byref(num)) or not num.value:
    raise RuntimeError("config")
ctx = pointer(E.eglCreateContext, d, config, None, ints(0x3098, 2, 0x3038))
surface = pointer(
    E.eglCreatePbufferSurface, d, config, ints(0x3057, 32, 0x3056, 32, 0x3038)
)
if not E.eglMakeCurrent(d, surface, surface, ctx):
    raise RuntimeError(hex(E.eglGetError()))
G.glGetString.restype = c.c_char_p
print(G.glGetString(0x1F01), G.glGetString(0x1F02), file=sys.stderr)
if not G.glGetString(0x1F01).startswith(b"VC4 "):
    sys.exit(69)
if sys.argv[1:] == ["--probe"]:
    sys.exit(0)
packet = sys.stdin.buffer.read(2050)
root = Path(__file__).resolve().parent
fold = (root / "fold.bin").exists()
if fold:
    from fold_wire import layout

    count = layout(packet)
elif not packet or not 1 <= packet[0] <= 32 or len(packet) != 1 + 2 * packet[0] ** 2:
    sys.exit(64)
n = packet[0]
program = G.glCreateProgram()
for kind, source in [
    (
        0x8B31,
        b"attribute vec2 pos; varying highp vec2 uv; void main(){uv=(pos+1.)*0.5;gl_Position=vec4(pos,0.,1.);}",
    ),
    (
        0x8B30,
        b"""
precision highp float;
varying highp vec2 uv;
uniform sampler2D matrices;
uniform float n;
void main(){
    float s=0.;
    for(int k=0;k<32;k++){
        if(float(k)<n){
            float t=float(k)+0.5;
            float a=texture2D(matrices,vec2(t/n,uv.y)).r;
            float b=texture2D(matrices,vec2(uv.x,t/n)).a;
            s=min(255.,s+floor(255.*a+0.5)*floor(255.*b+0.5));
        }
    }
    gl_FragColor=vec4(s/255.,0.,0.,1.);
}
""",
    ),
]:
    program_file = Path(__file__).with_name("map.glsl")
    if kind == 0x8B30 and program_file.exists():
        source = (
            b"""
precision highp float;
varying highp vec2 uv;
uniform sampler2D matrices;
void main(){
    vec2 inputs = floor(texture2D(matrices,uv).ra*255.+0.5);
    float a=inputs.x; float b=inputs.y; float s;
"""
            + program_file.read_bytes()
            + b"""
    gl_FragColor=vec4(min(255.,s)/255.,0.,0.,1.);
}
"""
        )
    if fold:
        source = (root / ("fold.vert" if kind == 0x8B31 else "fold.frag")).read_bytes()
    shader = G.glCreateShader(kind)
    G.glShaderSource(shader, 1, c.byref(c.c_char_p(source)), None)
    G.glCompileShader(shader)
    ok = I()
    G.glGetShaderiv(shader, 0x8B81, c.byref(ok))
    if not ok.value:
        log = c.create_string_buffer(1024)
        G.glGetShaderInfoLog(shader, 1024, None, log)
        raise RuntimeError(log.value)
    G.glAttachShader(program, shader)
G.glBindAttribLocation(program, 0, b"pos")
G.glLinkProgram(program)
G.glGetProgramiv(program, 0x8B82, c.byref(ok))
if not ok.value:
    raise RuntimeError("link")
G.glUseProgram(program)
G.glUniform1f(G.glGetUniformLocation(program, b"n"), c.c_float(n))
tex = I()
G.glGenTextures(1, c.byref(tex))
G.glBindTexture(3553, tex)
for key in [10240, 10241, 10242, 10243]:
    G.glTexParameteri(3553, key, 9728 if key < 10242 else 33071)
G.glPixelStorei(0x0CF5, 1)
if fold:
    for key, value in [(b"width", packet[1]), (b"reducer", packet[2])]:
        G.glUniform1f(G.glGetUniformLocation(program, key), c.c_float(value))
    G.glTexImage2D(3553, 0, 0x1908, n, 1, 0, 0x1908, 5121, packet[3 : 3 + 4 * n])
    G.glDisable(0x0BD0)
    G.glViewport(0, 0, count, 1)
    coords = [
        v
        for i, dst in enumerate(packet[3 + 4 * n :])
        for v in ((2 * dst + 1) / count - 1, i)
    ]
    points = (c.c_float * len(coords))(*coords)
    G.glEnableVertexAttribArray(0)
    G.glVertexAttribPointer(0, 2, 5126, 0, 0, points)
    G.glDrawArrays(0, 0, count)
    output = c.create_string_buffer(4 * count)
    G.glReadPixels(0, 0, count, 1, 0x1908, 5121, output)
    if G.glGetError():
        raise RuntimeError("VC4 fold execution")
    sys.stdout.buffer.write(output.raw)
    sys.exit(0)
values = bytearray(2 * n * n)
values[::2] = packet[1 : 1 + n * n]
values[1::2] = packet[1 + n * n :]
G.glTexImage2D(3553, 0, 0x190A, n, n, 0, 0x190A, 5121, bytes(values))
G.glDisable(0x0BD0)
G.glViewport(0, 0, n, n)
vertices = (c.c_float * 6)(-1, -1, 3, -1, -1, 3)
G.glEnableVertexAttribArray(0)
G.glVertexAttribPointer(0, 2, 5126, 0, 0, vertices)
G.glDrawArrays(4, 0, 3)
out = c.create_string_buffer(n * n * 4)
G.glReadPixels(0, 0, n, n, 0x1908, 5121, out)
if G.glGetError():
    raise RuntimeError("GLES execution")
sys.stdout.buffer.write(out.raw[::4])
