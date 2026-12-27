#!/bin/sh
# Live transport and adversarial fixture checks. No external packages.
set -eu
root=$(CDPATH='' cd -- "$(dirname "$0")/.." && pwd)
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
cd "$tmp"
for spec in live fixture; do
    set --
    if test "$spec" = fixture; then set -- -DMNCS_SAMPLE_FIXTURE; fi
    cc -O2 -std=c11 -Wall -Wextra -Werror "$@" "$root/providers/linux/memory_sample.c" -o "$spec"
done
./live --copy-to-fd3 3>sample >args
grep -q '^MemAvailable:' sample
./fixture <sample >second
cmp args second
printf '\000\177\200\377' | ./fixture >actual
printf '[{"sequence":{"values":[{"byte":{"value":0}},{"byte":{"value":127}},{"byte":{"value":128}},{"byte":{"value":255}}]}},{"integer":{"type":{"bits":64,"signed":false},"value":%s}}]\n' "$(getconf PAGESIZE)" >expected
cmp actual expected
head -c 4096 /dev/zero >limit
./fixture --copy-to-fd3 <limit 3>copy >encoded
cmp copy limit
test "$(wc -c <encoded)" -le 94208
printf x >>limit
if ./fixture <limit >out; then exit 1; fi
test ! -s out
if ./fixture </dev/null >out; then exit 1; fi
test ! -s out
if ./live --input-file >out; then exit 1; fi
test ! -s out
if ./live --copy-to-fd3 3>&- >out; then exit 1; fi
test ! -s out
if ./live >/dev/full; then exit 1; fi
if ./live --copy-to-fd3 3>/dev/full >out; then exit 1; fi
test ! -s out
mkfifo blocked
./fixture <blocked >out &
pid=$!
exec 4>blocked
printf 'partial' >&4
kill -TERM "$pid"
if wait "$pid"; then exit 1; fi
exec 4>&-
test ! -s out
echo 'memory transport passed'
