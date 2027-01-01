package main

import (
	"encoding/json"
	"os"
	"os/exec"

	"syscall"
)

const (
	statusRoot      = "/run/mncs-live-status"
	serviceManifest = "/etc/mncs-status-provider.json"
	bootLauncher    = "/usr/local/lib/mncs-boot/launch"
)

// A signed root may select its own already-installed Linux provider only
// for the exact accepted boot companion. No path is supplied by a manifest.
type statusProvider struct {
	Schema, Parent, Runtime, Launcher string
	Epoch, Build                      uint64
}

func checkStatusProvider(d statusProvider, m Manifest, good uint64, digest string) {
	check(d.Schema == "mncs.alpine.status-provider/1" && m.Epoch != 0 && m.Epoch == good && d.Epoch == m.Epoch && d.Build == m.Build && d.Runtime == m.Runtime && d.Parent == m.SHA256 && len(digest) == 64 && digest == d.Launcher, "wrong status provider")
}
func statusCommand(m Manifest) (*exec.Cmd, string) {
	check(arch == "aarch64" && os.Getuid() == 1000, "status provider identity")
	raw := get(serviceManifest)
	check(len(raw) <= 2048, "status provider manifest size")
	verify(raw, get(serviceManifest+".sig"), "status-provider-v1")
	var d statusProvider
	must(json.Unmarshal(raw, &d))
	checkStatusProvider(d, m, number("consumer.good"), hash(get(bootLauncher)))
	// No privileged process consumes the workspace status or its symlinks.
	c := exec.Command(bootLauncher, "rolling")
	c.Env = append(os.Environ(), "TMPDIR="+statusRoot)
	return c, hash(raw)
}
func prepareStatusRoot() {
	// Only init's root launcher creates this directory. Never chown an
	// existing path, even on a supervised restart.
	e := os.Mkdir(statusRoot, 0755)
	if e == nil {
		must(os.Chown(statusRoot, 1000, 1000))
	} else {
		check(os.IsExist(e), "status directory")
	}
	var st syscall.Statfs_t
	must(syscall.Statfs(statusRoot, &st))
	check(st.Type == 0x01021994, "volatile status requires tmpfs")
	fi, e := os.Lstat(statusRoot)
	must(e)
	check(fi.IsDir() && fi.Sys().(*syscall.Stat_t).Uid == 1000 && fi.Mode().Perm()&0022 == 0, "status ownership")
}

type liveStatus struct{ persistent, runtime string }

func (d liveStatus) publish(name string, b []byte) {
	check(name == "desktop-status.line" || name == "desktop-status.json", "unknown live status")
	path := join(d.persistent, name)
	if d.runtime == "" {
		put(path, b)
		return
	}
	target := join(d.runtime, name)
	put(target, b)
	if link, e := os.Readlink(path); e != nil || link != target {
		swap(path, target)
	}
}
func statusFiles() liveStatus {
	d := liveStatus{persistent: join(roll, "status")}
	if arch == "aarch64" && os.Getuid() == 1000 && os.Getenv("TMPDIR") == statusRoot && exists(serviceManifest) {
		d.runtime = statusRoot
	}
	return d
}
func statusLine(d liveStatus, line string, b []byte) {
	d.publish("desktop-status.line", []byte(line+"\n"))
	d.publish("desktop-status.json", b)
}
