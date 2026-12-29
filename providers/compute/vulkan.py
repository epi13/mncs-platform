#!/usr/bin/env python3
"""One-shot Vulkan 1.0 ABI transport for the MNCS-generated product module.

64-bit ABI only. Each invocation owns one process and one logical device.
"""

import ctypes as c
import json
import sys
from pathlib import Path

U, Q, P = c.c_uint32, c.c_uint64, c.c_void_p
if c.sizeof(P) != 8:
    sys.exit(69)
try:
    lib = c.CDLL("vulkan-1.dll" if sys.platform == "win32" else "libvulkan.so.1")
except OSError as error:
    print(error, file=sys.stderr)
    sys.exit(69)


def struct(*fields):
    """Lay out typed ABI values with native padding and retain pointer owners."""

    class Record(c.Structure):
        _fields_ = [(f"f{i}", type(v)) for i, v in enumerate(fields)]

    return Record(*fields)


def info(kind, *fields):
    return struct(U(kind), P(), *fields)


def ptr(value):
    return c.pointer(value)


def vk(name, *args):
    fn = getattr(lib, "vk" + name)
    fn.restype = (
        None
        if name.startswith(
            (
                "GetPhysical",
                "GetDeviceQueue",
                "GetBuffer",
                "Cmd",
                "Update",
                "Destroy",
                "FreeMemory",
                "Unmap",
            )
        )
        else c.c_int
    )
    try:
        status = fn(*args)
    except OSError as error:
        raise RuntimeError(f"vk{name}: {error}") from error
    if status:
        raise RuntimeError(f"{name}: VkResult {status}")


def create(kind, *args):
    handle = P()
    vk("Create" + kind, *args, None, ptr(handle))
    return handle


def devices(instance):
    count = U()
    vk("EnumeratePhysicalDevices", instance, ptr(count), None)
    if not 0 < count.value <= 64:
        return
    handles = (P * count.value)()
    vk("EnumeratePhysicalDevices", instance, ptr(count), handles)
    for index, raw in enumerate(handles):
        device = P(raw)
        props = (Q * 512)()
        vk("GetPhysicalDeviceProperties", device, props)
        kind = U.from_buffer(props, 16).value
        name = bytes(props)[20:276].split(b"\0")[0].decode(errors="replace")
        length = U()
        vk("GetPhysicalDeviceQueueFamilyProperties", device, ptr(length), None)
        if not 0 < length.value <= 256:
            continue
        queues = (U * (6 * length.value))()
        vk("GetPhysicalDeviceQueueFamilyProperties", device, ptr(length), queues)
        for i in range(length.value):
            if queues[6 * i] & 2 and queues[6 * i + 1]:
                yield index, kind, name, device, U(i)
                break


def dispatch(gpu, family, packet):
    n = packet[0]
    size = fold_layout(packet) if fold else n * n
    count = len(packet) + size
    length = Q(4 * count)
    priority = c.c_float(1)
    qinfo = info(2, U(), family, U(1), ptr(priority))
    dev = create(
        "Device", gpu, ptr(info(3, U(), U(1), ptr(qinfo), U(), P(), U(), P(), P()))
    )
    try:
        queue = P()
        vk("GetDeviceQueue", dev, family, U(), ptr(queue))
        buf = create("Buffer", dev, ptr(info(12, U(), length, U(32), U(), U(), P())))
        req = struct(Q(), Q(), U())
        vk("GetBufferMemoryRequirements", dev, buf, ptr(req))
        mem = (U * 256)()
        vk("GetPhysicalDeviceMemoryProperties", gpu, mem)
        idx = next(
            (
                i
                for i in range(min(mem[0], 32))
                if req.f2 & (1 << i) and mem[1 + 2 * i] & 6 == 6
            ),
            None,
        )
        if idx is None:
            raise RuntimeError("no coherent host-visible memory")
        allocation = P()
        vk(
            "AllocateMemory",
            dev,
            ptr(info(5, Q(req.f0), U(idx))),
            None,
            ptr(allocation),
        )
        vk("BindBufferMemory", dev, buf, allocation, Q())
        mapped = P()
        vk("MapMemory", dev, allocation, Q(), length, U(), ptr(mapped))
        data = (U * count).from_address(mapped.value)
        data[: len(packet)] = packet
        binding = struct(U(), U(7), U(1), U(32), P())
        layout = create(
            "DescriptorSetLayout", dev, ptr(info(32, U(), U(1), ptr(binding)))
        )
        pl = create(
            "PipelineLayout", dev, ptr(info(30, U(), U(1), ptr(layout), U(), P()))
        )
        code = Path(__file__).with_name("product.spv").read_bytes()
        if len(code) % 4 or not 20 <= len(code) <= 2048:
            raise RuntimeError("invalid module length")
        words = (U * (len(code) // 4)).from_buffer_copy(code)
        shader = create(
            "ShaderModule", dev, ptr(info(16, U(), Q(len(code)), words_as_ptr(words)))
        )
        stage = info(18, U(), U(32), shader, c.c_char_p(b"main"), P())
        pipeline = P()
        ci = info(29, U(), stage, pl, P(), c.c_int(-1))
        vk("CreateComputePipelines", dev, None, U(1), ptr(ci), None, ptr(pipeline))
        pool_size = struct(U(7), U(1))
        pool = create(
            "DescriptorPool", dev, ptr(info(33, U(), U(1), U(1), ptr(pool_size)))
        )
        ds = P()
        vk(
            "AllocateDescriptorSets",
            dev,
            ptr(info(34, pool, U(1), ptr(layout))),
            ptr(ds),
        )
        region = struct(buf, Q(), length)
        write = info(35, ds, U(), U(), U(1), U(7), P(), ptr(region), P())
        vk("UpdateDescriptorSets", dev, U(1), ptr(write), U(), None)
        cp = create("CommandPool", dev, ptr(info(39, U(), family)))
        cmd = P()
        vk("AllocateCommandBuffers", dev, ptr(info(40, cp, U(), U(1))), ptr(cmd))
        vk("BeginCommandBuffer", cmd, ptr(info(42, U(1), P())))
        vk("CmdBindPipeline", cmd, U(1), pipeline)
        vk("CmdBindDescriptorSets", cmd, U(1), pl, U(), U(1), ptr(ds), U(), None)
        vk("CmdDispatch", cmd, U(size), U(1), U(1))
        barrier = info(46, U(64), U(8192))
        vk(
            "CmdPipelineBarrier",
            cmd,
            U(2048),
            U(16384),
            U(),
            U(1),
            ptr(barrier),
            U(),
            None,
            U(),
            None,
        )
        vk("EndCommandBuffer", cmd)
        submit = info(4, U(), P(), P(), U(1), ptr(cmd), U(), P())
        vk("QueueSubmit", queue, U(1), ptr(submit), None)
        vk("QueueWaitIdle", queue)
        result = (
            c.string_at(mapped.value + 4 * len(packet), 4 * size)
            if fold
            else bytes(data[len(packet) :])
        )
        vk("UnmapMemory", dev, allocation)
        for kind, handle in [
            ("CommandPool", cp),
            ("DescriptorPool", pool),
            ("Pipeline", pipeline),
            ("ShaderModule", shader),
            ("PipelineLayout", pl),
            ("DescriptorSetLayout", layout),
            ("Buffer", buf),
        ]:
            vk("Destroy" + kind, dev, handle, None)
        vk("FreeMemory", dev, allocation, None)
        return result
    finally:
        vk("DestroyDevice", dev, None)


def words_as_ptr(words):
    return c.cast(words, c.POINTER(U))


fold = Path(__file__).with_name("fold.bin").is_file()
if fold:
    from fold_wire import layout as fold_layout


def main():
    args = sys.argv[1:]
    if args != ["--list"]:
        packet = sys.stdin.buffer.read(2050)
        if fold:
            fold_layout(packet)
        elif (
            not packet
            or not 1 <= packet[0] <= 32
            or len(packet) != 1 + 2 * packet[0] ** 2
        ):
            return 64
    instance = create("Instance", ptr(info(1, U(), P(), U(), P(), U(), P())))
    try:
        rows = list(devices(instance))
        if args == ["--list"]:
            print(json.dumps([r[:3] for r in rows]))
            return 0
        for index, kind, name, gpu, family in rows:
            if (args and args != [str(index)]) or kind not in (1, 2, 3):
                continue
            # A new process may see a reordered inventory after a probe.
            target = Path(__file__).with_name("target.json")
            if target.exists():
                expected = json.loads(target.read_bytes())
                if expected is not None and expected != [index, kind, name]:
                    return 69
            result = dispatch(gpu, family, packet)
            print("Vulkan", index, kind, name, file=sys.stderr)
            sys.stdout.buffer.write(result)
            return 0
        return 69
    finally:
        vk("DestroyInstance", instance, None)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, RuntimeError, ValueError) as error:
        print(error, file=sys.stderr)
        sys.exit(70)
