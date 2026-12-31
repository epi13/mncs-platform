#!/bin/sh
set -eu
out=${1:?new bundle directory}
projects=${MNCS_PROJECTS:-"$HOME/Documents/Projects"}
compiler=$projects/mncs-compiler
src=${MNCS_GPU_DIR:-"$compiler/src/compiler"}
vm=${MNCS_VM:-"$projects/mncs-vm/target/release/mncs-vm"}
root=$(dirname "$0")/../..
fabric=${MNCS_FABRIC:-"$projects/mncs-fabric"}
mkdir "$out"
emit() {
    python3 -B "$compiler/tools/gen9.py" --compiler "$compiler/.build/gen10/stage3.elf" \
        --vm "$vm" --target "mncs:0.2:function:$2" --output "$out/$1.json" "$3" > "$out/$1.receipt"
}
emit cpu mncs.compiler.gpu_ieee.v1::cpu "$src/gpu_ieee.mncs"
emit qualification_probe mncs.platform.compute.v1::qualification_probe "$root/src/platform/compute.mncs"
emit choose mncs.platform.compute.v1::choose "$root/src/platform/compute.mncs"
for fn in choose_current choose_ieee; do
    emit "$fn" "mncs.fabric.gpu.v1::$fn" "$fabric/src/fabric/gpu.mncs"
done
pack() {
    "$vm" run --artifact "$out/$fn.json" --callable "$module::$fn" --args "$out/args" > "$out/words"
    python3 -B "$root/providers/compute/pack.py" < "$out/words"
}
module=mncs.compiler.gpu_program.v1
for fn in shader strict; do
    emit "$fn" "$module::$fn" "$src/gpu_program.mncs"
    name=strict
    if [ "$fn" = shader ]; then name=ieee; fi
    for width in 4 8; do
        wide=false
        if [ "$width" = 8 ]; then wide=true; fi
        printf '[{"boolean":{"value":%s}}]' "$wide" > "$out/args"
        pack > "$out/$name$width.spv"
    done
done
module=mncs.compiler.gpu_promote.v1
echo '[]' > "$out/args"
for fn in prefix suffix; do
    emit "$fn" "$module::$fn" "$src/gpu_promote.mncs"
    pack >> "$out/promoted.spv"
done
rm "$out/args" "$out/words"
for tool in run vulkan lower fleet device_job ieee_wire check_ieee check_reference; do
    cp "$root/providers/compute/$tool.py" "$out/"
done
(cd "$out" && sha256sum *.json *.receipt *.py *.spv > SHA256SUMS)
