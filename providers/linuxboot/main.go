//go:build linux

package main

import (
	"encoding/json"
	"fmt"
	"os"
	"os/exec"
	"os/signal"
	"path/filepath"
	"runtime"
	"strings"
	"syscall"
	"time"
)

func number(name string) uint64 {
	if !exists(join(base, name)) {
		return 0
	}
	return num(strings.TrimSpace(string(get(join(base, name)))))
}
func mark(name string, n uint64) { put(join(base, name), []byte(s(n))) }
func cache(d string) Manifest {
	return manifest(get(join(d, "boot.json")), get(join(d, "boot.json.sig")))
}
func stage(v *VM) {
	l := lock(join(base, "stage.lock"))
	defer l.Close()
	path := "channel/" + arch + "/boot.json"
	raw := fetch(path, 8192)
	sig := fetch(path+".sig", 8192)
	m := manifest(raw, sig)
	top := number("highest")
	dst := join(base, s(m.Epoch))
	cached := exists(dst)
	op := v.decide("boot_admission", m.Epoch, top, m.Size, m.Build, m.Arch == arch, cached, cached && cache(dst) == m)
	switch op {
	case 1:
		check(hash(get(join(dst, "image.zip"))) == m.SHA256, "cached digest")
	case 2:
		b := fetch("releases/boot_"+s(m.Epoch)+"/"+arch+".zip", int64(m.Size))
		tmp, err := os.MkdirTemp(base, ".stage-")
		must(err)
		defer os.RemoveAll(tmp)
		unpack(b, m, join(tmp, "payload"))
		put(join(tmp, "boot.json"), raw)
		put(join(tmp, "boot.json.sig"), sig)
		put(join(tmp, "image.zip"), b)
		must(os.Rename(tmp, dst))
		syncDir(base)
	default:
		panic("MNCS refused boot manifest")
	}
	if top != m.Epoch {
		mark("highest", m.Epoch)
	}
}
func prepare(v *VM, role string) (Manifest, string) {
	good := number(role + ".good")
	n := v.decide("boot_select", number("highest"), good, number(role+".trial"))
	check(n > 0, "no eligible image")
	d := join(base, s(n))
	m := cache(d)
	op := v.decide("boot_prepare", n, m.Epoch, good, hash(get(join(roll, "current/alpine_os_runtime.json"))) == m.Runtime)
	kind := 1
	if role == "display" {
		kind = 2
	}
	launch := v.effect("launch_effect", kind, op != 0, op == 2)
	check(launch != 0, "MNCS refused boot")
	if role == "display" && exists("/etc/mncs-display.json") {
		check(hash(get(join(d, "image.zip"))) == m.SHA256, "cached base mismatch")
		return immutableDisplay(m, good)
	}
	tmp, err := os.MkdirTemp(base, ".run-")
	must(err)
	defer os.RemoveAll(tmp)
	payload := join(tmp, "payload")
	unpack(get(join(d, "image.zip")), m, payload)
	run := join(base, role+".run")
	if exists(run) {
		must(os.Rename(run, join(tmp, "previous")))
	}
	must(os.Rename(payload, run))
	if launch == 1 || launch == 3 {
		mark(role+".trial", n)
	}
	return m, run
}
func supervise(v *VM, role string) {
	display := role == "display"
	m, run := prepare(v, role)
	ack := join(roll, "status/desktop-status.json")
	c := exec.Command(join(run, "bin/mncs-alpine-ctl"), "rolling")
	var selectedProvider string
	if !display && exists(serviceManifest) {
		c, selectedProvider = statusCommand(m)
	}
	if strings.HasPrefix(url, "http://127.0.0.1:") {
		c.Args = append(c.Args, "--fixture", url)
	}
	if display {
		desktop := join(run, "mncs-tui")
		ack = join(base, "display.frame")
		if run == "/opt/g/ui" {
			ack = "/run/workspace/display.frame"
		}
		os.Remove(ack)
		c = exec.Command(join(desktop, "bin/mncs-desktop"), "--graphics")
		c.Env = append(os.Environ(), "MNCS_DESKTOP_COMPOSITION="+join(desktop, "artifacts/constrained.profile"), "MNCS_FRAME_ACK="+ack)
	}
	c.Stdin = os.Stdin
	c.Stderr = os.Stderr
	c.SysProcAttr = &syscall.SysProcAttr{Setpgid: true, Pdeathsig: syscall.SIGKILL}
	prev, _ := os.Stat(ack)
	start := time.Now()
	sig := make(chan os.Signal, 1)
	signal.Notify(sig, syscall.SIGTERM, syscall.SIGINT)
	defer signal.Stop(sig)
	must(c.Start())
	done := make(chan error, 1)
	go func() { done <- c.Wait() }()
	defer func() {
		syscall.Kill(-c.Process.Pid, syscall.SIGTERM)
		select {
		case <-done:
		case <-time.After(5 * time.Second):
			syscall.Kill(-c.Process.Pid, syscall.SIGKILL)
		}
	}()
	for {
		select {
		case err := <-done:
			done <- err
			panic(fmt.Sprintf("child exited %v", err))
		case <-sig:
			return
		case <-time.After(time.Second):
		}
		fi, err := os.Stat(ack)
		changed := err == nil && (prev == nil || !fi.ModTime().Equal(prev.ModTime()))
		data, _ := os.ReadFile(ack)
		var frames, pid, t uint64
		var driver string
		var status struct {
			Build uint64 `json:"running_build_id"`
			Live  live   `json:"live_resident"`
		}
		if display {
			fmt.Sscan(string(data), &frames, &pid, &t, &driver)
		} else {
			json.Unmarshal(data, &status)
		}
		matched := status.Live.Hash == m.Runtime
		same := true
		if display {
			same = pid > 0 && syscall.Kill(int(pid), 0) == nil
		} else {
			same = status.Live.PID > 0 && syscall.Kill(int(status.Live.PID), 0) == nil
		}
		fresh := v.effect("receipt_fresh", changed, same, display || matched) == 1
		result := v.decide("boot_observe", display, uint64(time.Since(start).Milliseconds()), c.Process.Signal(syscall.Signal(0)) == nil, fresh, frames, driver == "kmsdrm", status.Build, m.Build, status.Live.Alive, matched)
		if result == 0 {
			continue
		}
		check(result == 1, "native trial timeout")
		mark(role+".good", m.Epoch)
		os.Remove(join(base, role+".trial"))
		fields := M{"boot": strings.TrimSpace(string(get("/proc/sys/kernel/random/boot_id"))), "build": m.Build, "epoch": m.Epoch, "policy": hash(get(policy)), "image": m.SHA256, "pid": c.Process.Pid, "provider": "mncs.platform.linux_lifecycle.v1"}
		if selectedProvider != "" {
			fields["status_provider"] = selectedProvider
		}
		receipt := enc(fields)
		put(join(base, role+".receipt"), receipt)
		if display {
			if os.Getenv("SDL_VIDEODRIVER") == "kmsdrm" && os.Getuid() == 1001 {
				stop := make(chan struct{})
				defer close(stop)
				go mirrorPulse(ack, pid, stop)
			}
			fmt.Printf("MNCS_DISPLAY_ACCEPTED %s %s", receipt, data)
		}
		if !display && arch == "aarch64" && os.Getuid() == 1000 && exists(rollingFile) {
			stop := make(chan struct{})
			defer close(stop)
			go watchConsumer(c.Process.Pid, stop)
		}
		v.close()
		select {
		case err := <-done:
			done <- err
			must(err)
			return
		case <-sig:
			return
		}
	}
}

// Provisioning supplies the site-specific endpoint and operator home at link time.
var operatorHome, producerURL string

func rootLaunch(role string) {
	check(runtime.GOARCH == "arm64" && os.Args[0] == "/usr/local/lib/mncs-boot/launch", "refusing root")
	home := operatorHome
	uid := 1000
	groups := []int{1000}
	env := []string{"PATH=/usr/bin:/bin:/usr/sbin:/sbin"}
	switch role {
	case "display", "display-watch":
		home = "/home/workspace"
		uid = 1001
		groups = []int{1001, 23, 27, 29}
		env = append(env, "XDG_STATE_HOME=/home/workspace/.local/state", "XDG_RUNTIME_DIR=/run/workspace", "SDL_VIDEODRIVER=kmsdrm", "SDL_VIDEO_DRIVER=kmsdrm", "SDL_KMSDRM_DEVICE_INDEX=0")
		if role == "display" {
			preparePulse(uid)
			prepareCounter(graphicsFile, uid)
			f, e := os.OpenFile("/run/mncs-hdmi-receipt", os.O_WRONLY|os.O_CREATE|os.O_TRUNC|syscall.O_NOFOLLOW, 0644)
			must(e)
			must(f.Chmod(0644))
			must(syscall.Dup3(int(f.Fd()), 1, 0))
		}
	case "consumer", "consumer-watch":
		if role == "consumer" {
			prepareCounter(rollingFile, uid)
			if exists(serviceManifest) {
				prepareStatusRoot()
			}
		}
	default:
		panic("unknown role")
	}
	if strings.HasSuffix(role, "-watch") {
		role = "watch"
	}
	must(os.Chdir("/work"))
	must(syscall.Setgroups(groups))
	must(syscall.Setgid(uid))
	must(syscall.Setuid(uid))
	must(syscall.Exec("/usr/local/lib/mncs-boot/launch", []string{"launch", role}, append(env, "HOME="+home)))
}
func main() {
	check(len(os.Args) >= 2, "missing role")
	role := os.Args[1]
	if os.Geteuid() == 0 {
		check(filepath.IsAbs(operatorHome), "missing operator home")
		rootLaunch(role)
		return
	}
	home, e := os.UserHomeDir()
	must(e)
	arch = map[string]string{"amd64": "x86_64", "arm64": "aarch64"}[runtime.GOARCH]
	check(arch != "", "unsupported architecture")
	base = join(home, ".local/state/mncs-boot")
	roll = join(home, ".local/state/mncs-rolling")
	if arch == "aarch64" {
		roll = join(operatorHome, ".local/state/mncs-rolling")
	}
	exe, e := os.Executable()
	must(e)
	policy = join(filepath.Dir(exe), "boot-policy.json")
	trust = join(roll, "allowed_signers")
	if arch == "aarch64" && filepath.Dir(exe) == "/usr/local/lib/mncs-boot" {
		trust = join(filepath.Dir(exe), "trust")
	}
	url = producerURL
	if len(os.Args) == 4 && os.Args[2] == "--fixture" && strings.HasPrefix(os.Args[3], "http://127.0.0.1:") {
		url = os.Args[3]
	}
	switch role {
	case "challenge":
		check(len(os.Args) == 5, "challenge arguments")
		challenge(num(os.Args[3]), num(os.Args[4]))
		return
	case "resident":
		resident(os.Args[2])
		return
	case "rolling":
		rolling()
		return
	case "stage", "watch", "display", "consumer":
	default:
		panic("unknown role")
	}
	dir(base)
	if role != "stage" {
		l := lock(join(base, role+".lock"))
		defer l.Close()
	}
	v := startVM(policy)
	defer v.close()
	if role == "stage" {
		stage(v)
		return
	}
	if role == "watch" {
		for {
			if err := attempt(func() { stage(v) }); err != nil {
				fmt.Fprintln(os.Stderr, err)
			}
			time.Sleep(time.Duration(v.decide("boot_watch_seconds")) * time.Second)
		}
	}
	supervise(v, role)
}
