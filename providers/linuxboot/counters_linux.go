package main

import (
	"fmt"
	"os"
	"strconv"
	"strings"
	"syscall"
	"time"
)

// Root creates these two files on tmpfs before dropping credentials.
// The worker reads only fixed numeric counters, never document or key data.
const graphicsFile = "/run/mncs-graphics"
const rollingFile = "/run/mncs-rolling-io"

func prepareCounter(path string, uid int) {
	f, e := os.OpenFile(path, os.O_CREATE|os.O_TRUNC|os.O_WRONLY|syscall.O_NOFOLLOW, 0644)
	must(e)
	defer f.Close()
	must(f.Chmod(0644))
	must(f.Chown(uid, uid))
}
func graphicsCounters(raw []byte, pid uint64) []byte {
	if len(raw) > 384 {
		return nil
	}
	fields := strings.Fields(string(raw))
	if len(fields) != 18 {
		return nil
	}
	var n [18]uint64
	for i, f := range fields {
		v, err := strconv.ParseUint(f, 10, 63)
		if err != nil || strconv.FormatUint(v, 10) != f {
			return nil
		}
		n[i] = v
	}
	if pid <= 1 || n[0] != pid || n[2] > n[3] || n[7] > 2400 || n[8] > 60000000 || n[9] > n[10] || n[10] > n[11] || n[12] > n[7] || n[13] > n[14] || n[14] > n[15] || (n[7] == 0) != (n[8] == 0) {
		return nil
	}
	return []byte(strings.Join(fields, " ") + "\n")
}
func writeCount(raw []byte) (uint64, bool) {
	for _, line := range strings.Split(string(raw), "\n") {
		if val, found := strings.CutPrefix(line, "write_bytes: "); found {
			b, e := strconv.ParseUint(val, 10, 64)
			return b, e == nil
		}
	}
	return 0, false
}
func watchConsumer(pid int, stop <-chan struct{}) {
	file := fmt.Sprintf("/proc/%d/io", pid)
	clock := time.NewTicker(10 * time.Second)
	defer clock.Stop()
	for {
		if raw, e := os.ReadFile(file); e == nil {
			if count, ok := writeCount(raw); ok {
				_ = os.WriteFile(rollingFile, []byte(fmt.Sprintf("%d %d %d\n", pid, time.Now().Unix(), count)), 0644)
			}
		}
		select {
		case <-stop:
			return
		case <-clock.C:
		}
	}
}
