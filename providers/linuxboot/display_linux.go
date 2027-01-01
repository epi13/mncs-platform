package main

import (
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"strings"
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
	if len(strings.Fields(string(data))) == 4 {
		return []byte(fmt.Sprintf("%d %d %d\n", frames, pid, stamp))
	}
	var draws, first, inputs, last, worst, probe uint64
	n, e = fmt.Sscan(string(data), &frames, &pid, &stamp, &driver, &draws, &first, &inputs, &last, &worst, &probe)
	if n != 10 || e != nil || draws < 2 || draws > frames || first == 0 || probe != 1 || last > worst {
		return nil
	}
	var w, h, raster, probeMS uint64
	rest := strings.Fields(string(data))
	if len(rest) != 14 && len(rest) != 17 {
		return nil
	}
	n, e = fmt.Sscan(strings.Join(rest[10:], " "), &w, &h, &raster, &probeMS)
	if n != 4 || e != nil || w < 780 || w > 4096 || h < 390 || h > 2160 || raster > 4294967295 || probeMS > 18000 {
		return nil
	}
	base := fmt.Sprintf("%d %d %d %d %d %d %d %d %d %d %d %d %d", frames, pid, stamp, draws, first, inputs, last, worst, probe, w, h, raster, probeMS)
	if len(rest) == 17 {
		var elapsed, pixels, full uint64
		n, e = fmt.Sscan(strings.Join(rest[14:], " "), &elapsed, &pixels, &full)
		if n != 3 || e != nil || pixels == 0 || pixels > full || elapsed > 18000 {
			return nil
		}
		base += fmt.Sprintf(" %d %d %d", elapsed, pixels, full)
	}
	return []byte(base + "\n")
}
func mirrorPulse(ack string, pid uint64, stop <-chan struct{}) {
	var previous, lastGraphics string
	clock := time.NewTicker(2 * time.Second)
	defer clock.Stop()
	for {
		if raw, err := os.ReadFile(ack + ".gfx"); err == nil {
			if fields := graphicsCounters(raw, pid); fields != nil && string(fields) != lastGraphics {
				if os.WriteFile(graphicsFile, fields, 0644) == nil {
					lastGraphics = string(fields)
				}
			}
		}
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

// A generation may carry a separately signed display for an already
// accepted companion. This never changes the rolling channel or its epoch.
type rootDisplay struct {
	Schema, Parent, Runtime string
	Epoch, Build            uint64
	Files                   map[string]string
}

func checkDisplay(d rootDisplay, m Manifest, root string) {
	check(d.Schema == "mncs.alpine.root-display/1" && m.SHA256 == d.Parent && m.Runtime == d.Runtime && m.Epoch == d.Epoch && m.Build == d.Build, "wrong display base")
	check(len(d.Files) >= 5 && len(d.Files) <= 48, "display file count")
	for _, name := range []string{"mncs-tui/bin/mncs-desktop", "mncs-tui/target/devices/terminal", "mncs-tui/target/devices/screen", "mncs-tui/target/devices/atlas", "mncs-tui/artifacts/build.json"} {
		check(len(d.Files[name]) == 64, "incomplete display")
	}
	var total int64
	for name, want := range d.Files {
		check(filepath.IsLocal(name) && filepath.Clean(name) == name && strings.HasPrefix(name, "mncs-tui/"), "display path")
		path := join(root, name)
		info, e := os.Lstat(path)
		must(e)
		total += info.Size()
		check(info.Mode().IsRegular() && info.Mode().Perm()&0022 == 0 && total <= 16<<20 && hash(get(path)) == want, "display content")
	}
}
func immutableDisplay(m Manifest, accepted uint64) (Manifest, string) {
	const file = "/etc/mncs-display.json"
	const root = "/opt/g/ui"
	check(m.Epoch == accepted && arch == "aarch64", "unaccepted display base")
	raw := get(file)
	check(len(raw) <= 16384, "display manifest size")
	verify(raw, get(file+".sig"), "root-display-v1")
	var d rootDisplay
	must(json.Unmarshal(raw, &d))
	checkDisplay(d, m, root)
	m.SHA256 = hash(raw)
	check("sha256:"+m.SHA256 == strings.TrimSpace(string(get("/etc/mncs-display.sha256"))), "display binding")
	return m, root
}
