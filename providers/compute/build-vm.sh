#!/bin/sh
set -eu
out=${1:?new output directory}
projects=${MNCS_PROJECTS:-"$HOME/Documents/Projects"}
compiler=$projects/mncs-compiler
vm=${MNCS_VM:-"$projects/mncs-vm/target/release/mncs-vm"}
root=$(dirname "$0")/../..
mkdir "$out"
for fn in multiply_cpu verify choose; do
    python3 -B "$compiler/tools/gen9.py" --compiler "$compiler/.build/gen10/stage3.elf" \
        --vm "$vm" --target "mncs:0.2:function:mncs.platform.compute.v1::$fn" \
        --output "$out/$fn.json" "$root/src/platform/compute.mncs" > "$out/$fn.receipt"
done
target=mncs.platform.product_spirv.v1::kernel
python3 -B "$compiler/tools/gen9.py" --compiler "$compiler/.build/gen10/stage3.elf" \
    --vm "$vm" --target "mncs:0.2:function:$target" --output "$out/kernel.json" \
    "$root/src/platform/product_spirv.mncs" > "$out/kernel.receipt"
echo '[]' > "$out/args"
"$vm" run --artifact "$out/kernel.json" --callable "$target" --args "$out/args" > "$out/words"
python3 "$root/providers/compute/pack.py" < "$out/words" > "$out/product.spv"
rm "$out/args" "$out/words"
for tool in run vulkan vc4 qualify; do
    cp "$root/providers/compute/$tool.py" "$out/"
done
(cd "$out" && sha256sum *.json *.receipt *.py *.spv > SHA256SUMS)
