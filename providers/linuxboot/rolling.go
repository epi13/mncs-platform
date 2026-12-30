//go:build linux

package main

import (
	"bytes"
	"encoding/json"
	"fmt"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"syscall"
	"time"
)

const lifecycle = "mncs.platform.linux_lifecycle.v1"

func (v *VM) effect(name string, args ...any) uint64 { return v.call(lifecycle, name, args...).n() }
func now() uint64                                    { return uint64(time.Now().Unix()) }
func uptime() uint64 {
	var t float64
	fmt.Sscan(string(get("/proc/uptime")), &t)
	return uint64(t * 1000)
}
func stamp() string          { return time.Now().UTC().Format(time.RFC3339) }
func prefix(h string) uint64 { var n uint64; _, e := fmt.Sscanf(h[:12], "%x", &n); must(e); return n }

type runtimeManifest struct {
	Build      uint64 `json:"build_id"`
	Digest     uint64 `json:"digest_u64"`
	Arch, Size uint64
	SHA256     string
	Path       string `json:"artifact_path"`
}
type live struct {
	Alive    bool   `json:"alive"`
	Verified uint64 `json:"verified_at_sec"`
	Time     string `json:"verified_at_utc"`
	PID      uint64 `json:"vm_pid"`
	Hash     string `json:"artifact_sha256"`
	Nonce    uint64 `json:"last_challenge_nonce"`
	Reply    string `json:"last_challenge_response"`
}
type engine struct {
	v     *VM
	proc  *exec.Cmd
	build uint64
	sha   string
	art   string
	obs   live
	ready chan error
}

func (e *engine) stop() {
	if e.proc != nil {
		e.proc.Process.Signal(syscall.SIGTERM)
		select {
		case <-e.ready:
		case <-time.After(4 * time.Second):
			e.proc.Process.Kill()
			<-e.ready
		}
		e.proc = nil
	}
	e.v.close()
}
func (e *engine) start(art string) {
	e.art = art
	e.sha = hash(get(art))
	e.v = startVM(art)
	e.build = e.v.decide("embedded_build_id")
	rd := join(roll, "resident")
	dir(rd)
	p := exec.Command("/proc/self/exe", "resident", art)
	p.Stderr = os.Stderr
	p.SysProcAttr = &syscall.SysProcAttr{Pdeathsig: syscall.SIGKILL}
	must(p.Start())
	e.proc = p
	done := make(chan error, 1)
	e.ready = done
	go func() { done <- p.Wait() }()
	end := time.Now().Add(40 * time.Second)
	for time.Now().Before(end) {
		b, _ := os.ReadFile(join(rd, "bridge.pid"))
		if strings.TrimSpace(string(b)) == fmt.Sprint(p.Process.Pid) {
			log, _ := os.ReadFile(join(rd, "out.log"))
			if bytes.Contains(log, []byte("READY,")) {
				check(e.probe(), "resident challenge failed")
				return
			}
		}
		select {
		case err := <-done:
			done <- err
			panic(fmt.Sprintf("resident exit %v", err))
		case <-time.After(100 * time.Millisecond):
		}
	}
	panic("resident startup timeout")
}
func (e *engine) probe() bool {
	rd := join(roll, "resident")
	e.obs.Alive = false
	err := attempt(func() {
		l := lock(join(rd, "req.lock"))
		defer l.Close()
		f, err := os.Open(join(rd, "out.log"))
		must(err)
		defer f.Close()
		h := make([]byte, 512)
		n, _ := f.Read(h)
		var pid uint64
		var sha string
		_, err = fmt.Sscanf(string(h[:n]), "BRIDGE_VM_PID=%d\nBRIDGE_ARTIFACT_SHA256=%s", &pid, &sha)
		must(err)
		_, err = f.Seek(0, io.SeekEnd)
		must(err)
		nonce := uint64(time.Now().UnixNano()%900000000 + 10000)
		id := s(nonce%30000 + 5000)
		in, err := os.OpenFile(join(rd, "in.fifo"), os.O_WRONLY|syscall.O_NONBLOCK, 0)
		must(err)
		defer in.Close()
		_, err = fmt.Fprintf(in, "CHAL,%s,%d\n", id, nonce)
		must(err)
		var buf bytes.Buffer
		for i := 0; i < 100; i++ {
			_, err = io.CopyN(&buf, f, 8192)
			if err != nil && err != io.EOF {
				panic(err)
			}
			for _, line := range strings.Split(buf.String(), "\n") {
				if !strings.HasPrefix(line, "CHAL,"+id+",") {
					continue
				}
				parts := strings.Split(line, ",")
				if len(parts) != 4 {
					continue
				}
				ok := e.v.decide("admit_probe", num(parts[2]), e.build, sha == e.sha, num(parts[3]), nonce, pid > 0 && syscall.Kill(int(pid), 0) == nil)
				check(ok == 1, "probe refused")
				e.obs = live{true, now(), stamp(), pid, sha, nonce, parts[3]}
				return
			}
			time.Sleep(40 * time.Millisecond)
		}
		panic("probe timeout")
	})
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
	}
	return e.obs.Alive
}
func readNums(path string) map[string]uint64 {
	m := map[string]uint64{}
	var raw map[string]json.RawMessage
	b, e := os.ReadFile(path)
	if e == nil && json.Unmarshal(b, &raw) == nil {
		for k, x := range raw {
			var n uint64
			if json.Unmarshal(x, &n) == nil {
				m[k] = n
			}
		}
	}
	return m
}
func project(st V) M {
	out := M{}
	for k, v := range st.fields() {
		if v.Integer != nil {
			out[k] = v.n()
		}
	}
	return out
}
func journal(st V, pending uint64) {
	m := project(st)
	m["schema_version"] = "mncs.alpine.rolling-journal/2"
	m["updated_at_utc"] = stamp()
	m["pending_build_id"] = pending
	put(join(roll, "status/journal.json"), enc(m))
}
func rolling() {
	l := lock(join(roll, "consumer.lock"))
	defer l.Close()
	dir(join(roll, "status"))
	dir(join(roll, "releases"))
	dir(join(roll, "staging"))
	put(join(roll, "consumer.pid"), []byte(fmt.Sprint(os.Getpid())))
	current := join(roll, "current")
	previous := join(roll, "last-good")
	art, err := filepath.EvalSymlinks(join(current, "alpine_os_runtime.json"))
	must(err)
	e := &engine{}
	defer func() { e.stop() }()
	e.start(art)
	code := 1
	if arch == "aarch64" {
		code = 2
	}
	target := e.v.effect("transport_profile", code)
	check(target != 0, "profile")
	j := readNums(join(roll, "status/journal.json"))
	st := e.v.policy("reconcile_startup_state", 6001, e.build, prefix(e.sha), code, target, now(), 15, 3, 30, len(j) > 0, j["generation_epoch"], j["last_good_build_id"], j["last_good_digest_u64"], j["last_change_sec"], j["pending_build_id"])
	var last string
	var events uint64
	var online bool
	var verified string
	publish := func(force bool) {
		status := project(st)
		line := string(e.v.policy("render_desktop_status", st).data())
		host, _ := os.Hostname()
		status["host"] = host
		status["schema_version"] = "mncs.alpine.rolling-status/3"
		status["status_line"] = line
		status["observed_at_utc"] = stamp()
		status["monotonic_ms"] = uptime()
		status["live_resident"] = e.obs
		status["producer_reachable"] = online
		status["manifest_verified_at_utc"] = verified
		b := append(enc(status), '\n')
		put(join(roll, "status/desktop-status.line"), []byte(line+"\n"))
		put(join(roll, "status/desktop-status.json"), b)
		sig := fmt.Sprint([]any{status["running_build_id"], status["last_good_build_id"], status["generation_epoch"], status["phase"], status["last_change_sec"]})
		events++
		op := e.v.decide("journal_action", force, sig != last, events)
		if op&1 != 0 {
			journal(st, 0)
			last = sig
		}
		path := join(roll, "status/events.jsonl")
		f, err := os.OpenFile(path, os.O_CREATE|os.O_APPEND|os.O_WRONLY, 0600)
		must(err)
		_, err = f.Write(b)
		f.Close()
		must(err)
		if op&2 != 0 {
			lines := bytes.Split(get(path), []byte("\n"))
			if len(lines) > 201 {
				put(path, bytes.Join(lines[len(lines)-201:], []byte("\n")))
			}
		}
	}
	publish(true)
	for cycle := uint64(1); ; cycle++ {
		start := time.Now()
		var m runtimeManifest
		online = false
		verified = ""
		err := attempt(func() {
			path := "channel/" + arch + "/manifest.json"
			raw := fetch(path, 8192)
			sig := fetch(path+".sig", 8192)
			online = true
			verify(raw, sig, "release")
			must(json.Unmarshal(raw, &m))
			check(m.Path == "releases/build_"+s(m.Build)+"/alpine_os_runtime.json" && len(m.SHA256) == 64 && prefix(m.SHA256) == m.Digest, "manifest path or digest")
			check(m.Build != e.build || m.SHA256 == e.sha, "same version changed")
			verified = stamp()
		})
		if err != nil {
			fmt.Fprintln(os.Stderr, err)
			m = runtimeManifest{}
		}
		d := e.v.policy("evaluate_channel_manifest_v13", st, online, err == nil, m.Build, m.Digest, m.Arch, m.Size, 33554432, now()).fields()
		st = d["state"]
		action := d["action"].n()
		if e.v.decide("probe_due", action, cycle) == 1 {
			e.probe()
		}
		if e.v.effect("replace_effect", action, false, false, exists(previous)) == 1 {
			publish(false)
			var data []byte
			fetchErr := attempt(func() { data = fetch(m.Path, int64(m.Size)) })
			d = e.v.policy("on_stage_result", st, fetchErr == nil, hash(data) == m.SHA256, len(data), m.Size, now()).fields()
			st = d["state"]
			if d["action"].n() == 2 {
				journal(st, m.Build)
				old := filepath.Dir(e.art)
				next := join(roll, "releases", "build_"+s(m.Build))
				dir(next)
				dst := join(next, "alpine_os_runtime.json")
				if exists(dst) {
					check(hash(get(dst)) == m.SHA256, "release collision")
				} else {
					write(dst, data, true)
				}
				check(e.v.effect("replace_effect", 2, true, false, true) == 2, "replace refused")
				swap(previous, old)
				candidate := &engine{}
				swapped := false
				err = attempt(func() {
					swap(current, next)
					swapped = true
					e.stop()
					candidate.start(dst)
					check(candidate.build == m.Build, "embedded identity")
				})
				if err != nil {
					fmt.Fprintln(os.Stderr, err)
					candidate.stop()
					swap(current, old)
					if swapped {
						e = &engine{}
						e.start(join(old, "alpine_os_runtime.json"))
					}
				} else {
					e = candidate
				}
				d = e.v.policy("on_activate_result_v13", st, swapped, err == nil, err == nil, e.build, now()).fields()
				st = d["state"]
				if e.v.effect("replace_effect", d["action"].n(), true, err == nil, true) == 3 && err == nil {
					e.stop()
					swap(current, old)
					e = &engine{}
					e.start(join(old, "alpine_os_runtime.json"))
				}
			}
		}
		publish(false)
		ms := e.v.decide("plan_poll_sleep_ms", uint64(time.Since(start).Milliseconds()), 3000, d["next_poll_sec"].n(), 3)
		time.Sleep(time.Duration(ms) * time.Millisecond)
	}
}
