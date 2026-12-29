#!/bin/sh
set -eu
out=${1:?new bundle directory}
source=${2:?MNCS source}
name=${3:?module::function}
projects=${MNCS_PROJECTS:-"$HOME/Documents/Projects"}
compiler=$projects/mncs-compiler
vm=${MNCS_VM:-"$projects/mncs-vm/target/release/mncs-vm"}
root=$(dirname "$0")/../..
mkdir "$out"
emit() {
    python3 -B "$compiler/tools/gen9.py" --compiler "$compiler/.build/gen10/stage3.elf" \
        --vm "$vm" --target "mncs:0.2:function:$2" --output "$out/$1.json" "$3" > "$out/$1.receipt"
}
emit source "$name" "$source"
for fn in select_ops lower cpu gles; do
    emit "$fn" "mncs.compiler.gpu_map.v1::$fn" "${MNCS_GPU_SOURCE:-$compiler/src/compiler/gpu_map.mncs}"
done
emit choose mncs.platform.compute.v1::choose "$root/src/platform/compute.mncs"
fabric=${MNCS_FABRIC:-"$projects/mncs-fabric"}
if [ -f "$fabric/src/fabric/gpu.mncs" ]; then
    emit choose_gpu mncs.fabric.gpu.v1::choose_gpu "$fabric/src/fabric/gpu.mncs"
fi
for tool in run vulkan vc4 lower fleet device_job check_blend; do
    cp "$root/providers/compute/$tool.py" "$out/"
done
python3 -B "$out/lower.py" "$vm" "$out"
(cd "$out" && sha256sum *.json *.receipt *.py *.spv map.bin map.glsl > SHA256SUMS)
