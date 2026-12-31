package main

import (
	"fmt"
	"os"
	"syscall"
	"time"
)

// Only numeric device acknowledgements cross the workspace boundary.
// The parent directory is root-owned tmpfs. No document or input is exported.
const displayPulse = "/run/mncs-ui"

func preparePulse(uid int) {
	f, e := os.OpenFile(displayPulse, os.O_CREATE|os.O_TRUNC|os.O_WRONLY|syscall.O_NOFOLLOW, 0644)
	must(e)
	defer f.Close()
	must(f.Chmod(0644))
	must(f.Chown(uid, uid))
}
func pulse(data []byte, expected uint64) []byte {
	var frames, pid, stamp uint64
	var driver string
	if len(data) > 256 {
		return nil
	}
	n, e := fmt.Sscan(string(data), &frames, &pid, &stamp, &driver)
	if e != nil || n != 4 || frames < 2 || pid != expected || pid <= 1 || driver != "kmsdrm" {
		return nil
	}
	return []byte(fmt.Sprintf("%d %d %d\n", frames, pid, stamp))
}
func mirrorPulse(ack string, pid uint64, stop <-chan struct{}) {
	var previous string
	clock := time.NewTicker(2 * time.Second)
	defer clock.Stop()
	for {
		if data, err := os.ReadFile(ack); err == nil {
			b := pulse(data, pid)
			if b != nil && string(b) != previous {
				if os.WriteFile(displayPulse, b, 0644) == nil {
					previous = string(b)
				}
			}
		}
		select {
		case <-stop:
			return
		case <-clock.C:
		}
	}
}
