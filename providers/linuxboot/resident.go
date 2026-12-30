//go:build linux

package main

import (
	"bufio"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"os"
	"sort"
	"strings"
	"syscall"
	"time"
)

type event struct {
	kind, id, op, length                                 uint64
	ok, collision, more, head, prev, sink, orphan, peer  bool
	frame, manifest, headData, prevData, sinkData, input []byte
}

func memory() uint64 {
	for _, line := range strings.Split(string(get("/proc/meminfo")), "\n") {
		if strings.HasPrefix(line, "MemAvailable:") {
			return num(strings.Fields(line)[1])
		}
	}
	return 0
}
func readJob(p string, limit int) ([]byte, bool, uint64) {
	fi, e := os.Lstat(p)
	if os.IsNotExist(e) {
		return nil, false, 0
	}
	must(e)
	if !fi.Mode().IsRegular() || fi.Size() > int64(limit) {
		return nil, true, uint64(fi.Size())
	}
	return get(p), true, uint64(fi.Size())
}
func frame(raw string) event {
	a := event{kind: 1, ok: true, peer: true, frame: []byte("BAD\n")}
	header, data, has := strings.Cut(raw, "|")
	if len(header) > 256 || len(raw) > 8600 {
		return a
	}
	if has {
		b, e := hex.DecodeString(data)
		if e != nil || len(b) == 0 || len(b) > 4097 {
			return a
		}
		a.length = uint64(len(b))
		if len(b) <= 4096 {
			a.input = b
		}
	}
	a.frame = []byte(header + "\n")
	return a
}
func jobEffect(work string, r map[string]V) (a event) {
	a = event{kind: 2, id: r["effect_id"].n(), op: r["op"].n(), ok: true}
	cursor := r["cursor_wid"].n()
	job := join(work, "job_"+s(r["work_id"].n()))
	ad := join(work, ".admissions")
	af := join(ad, "req_"+s(cursor)+".rec")
	if err := attempt(func() {
		for _, p := range []string{job, ad, join(job, "state"), join(job, "input"), join(job, "sink"), join(job, "projections")} {
			if fi, e := os.Lstat(p); e == nil && !fi.IsDir() {
				a.collision = true
				panic("invalid job directory")
			}
		}
		switch a.op {
		case 1:
			entries, e := os.ReadDir(work)
			must(e)
			var ids []uint64
			for _, entry := range entries {
				if !entry.IsDir() || !strings.HasPrefix(entry.Name(), "job_") {
					continue
				}
				_ = attempt(func() {
					n := num(strings.TrimPrefix(entry.Name(), "job_"))
					if n > cursor && entry.Name() == "job_"+s(n) {
						ids = append(ids, n)
					}
				})
			}
			sort.Slice(ids, func(i, j int) bool { return ids[i] < ids[j] })
			if len(ids) > 8 {
				a.more = true
				ids = ids[:8]
			}
			var rows []string
			for _, id := range ids {
				rows = append(rows, s(id))
			}
			if len(rows) > 0 {
				a.frame = []byte(strings.Join(rows, ",") + "\n")
			}
		case 2:
			var size uint64
			a.manifest, _, size = readJob(join(job, "manifest.rec"), 1024)
			a.orphan = size > 1024
			a.headData, a.head, _ = readJob(join(job, "state/head.rec"), 1024)
			a.prevData, a.prev, _ = readJob(join(job, "state/prev.rec"), 1024)
			a.sinkData, a.sink, _ = readJob(join(job, "sink/commit.rec"), 1024)
			a.input, _, a.length = readJob(join(job, "input/all.bin"), 4096)
			files, _ := os.ReadDir(join(job, "state"))
			for _, f := range files {
				if f.Name() != "head.rec" && f.Name() != "prev.rec" {
					a.orphan = true
				}
			}
		case 3:
			if exists(job) || exists(af) {
				a.ok = false
				a.collision = true
				return
			}
			must(os.Mkdir(job, 0700))
			for _, n := range []string{"input", "state", "sink", "projections"} {
				must(os.Mkdir(join(job, n), 0700))
			}
			write(join(job, "input/all.bin"), r["data_b"].data(), true)
			write(join(job, "manifest.rec"), r["data_a"].data(), true)
			if reply := r["reply_bytes"].data(); cursor > 0 && len(reply) > 0 {
				dir(ad)
				write(af, reply, true)
			}
			syncDir(work)
		case 4:
			dir(join(job, "state"))
			head := join(job, "state/head.rec")
			if r["rotate_prev"].b() && exists(head) {
				prev, _, _ := readJob(head, 1024)
				check(prev != nil, "bad head")
				put(join(job, "state/prev.rec"), prev)
			}
			put(head, r["data_a"].data())
		case 5:
			p := join(job, "sink/commit.rec")
			if exists(p) {
				a.ok = false
				a.collision = true
				return
			}
			write(p, r["data_a"].data(), true)
		case 6:
			dir(join(job, "projections"))
			put(join(job, "projections/resident.txt"), r["data_a"].data())
		case 8:
			a.peer = true
			a.input = r["data_b"].data()
			a.length = uint64(len(a.input))
			a.manifest, a.head, _ = readJob(af, 1024)
			a.ok = !a.head || a.manifest != nil
		default:
			panic("unknown resident effect")
		}
	}); err != nil {
		a.ok = false
		fmt.Fprintln(os.Stderr, err)
	}
	return
}
func resident(artifact string) {
	work := join(roll, "work")
	rd := join(roll, "resident")
	dir(rd)
	dir(work)
	for _, p := range []string{join(rd, "owner.lock"), join(work, ".mncs-owner.lock")} {
		l := lock(p)
		defer l.Close()
	}
	v := startVM(artifact)
	defer v.close()
	fifo := join(rd, "in.fifo")
	if fi, e := os.Lstat(fifo); e == nil {
		check(fi.Mode()&os.ModeNamedPipe != 0, "unexpected intake file")
		must(os.Remove(fifo))
	}
	must(syscall.Mkfifo(fifo, 0600))
	in, e := os.OpenFile(fifo, os.O_RDWR, 0)
	must(e)
	defer in.Close()
	out, e := os.OpenFile(join(rd, "out.log"), os.O_TRUNC|os.O_CREATE|os.O_WRONLY, 0600)
	must(e)
	defer out.Close()
	put(join(rd, "bridge.pid"), []byte(fmt.Sprint(os.Getpid())))
	put(join(rd, "work_root.path"), []byte(work+"\n"))
	fmt.Fprintf(out, "BRIDGE_VM_PID=%d\nBRIDGE_ARTIFACT_SHA256=%s\n", v.cmd.Process.Pid, hash(get(artifact)))
	lines := make(chan string, 8)
	go func() {
		defer close(lines)
		b := bufio.NewReaderSize(in, 8704)
		for {
			line, prefix, err := b.ReadLine()
			if err != nil {
				return
			}
			if prefix {
				for prefix && err == nil {
					_, prefix, err = b.ReadLine()
				}
				lines <- "BAD"
			} else {
				lines <- string(line)
			}
		}
	}()
	auth := func(n string) json.RawMessage { return json.RawMessage(get(join(roll, "auth", n+".json"))) }
	module := "mncs.alpine.resident_app"
	state := v.call(module, "resident_app_init", uint64(time.Now().Unix()%100000+10000), 1, true)
	a := event{ok: true}
	for {
		principal := "sys"
		if a.peer {
			principal = "human"
		}
		mem := memory()
		t := v.call(module, "resident_app_step_v10", state, a.kind, a.id, a.op, a.ok, a.collision, a.more, a.head, a.prev, a.sink, a.orphan, a.length, a.frame, a.manifest, a.headData, a.prevData, a.sinkData, a.input, []byte{}, time.Now().UnixMilli(), mem, mem > 0, auth(principal), 99, auth("reg"), auth("rev"), auth("claims")).fields()
		state = t["state"]
		r := t["req"].fields()
		if r["has_reply"].b() {
			_, e = out.Write(r["reply_bytes"].data())
			must(e)
		}
		switch r["op"].n() {
		case 7:
			return
		case 0:
			select {
			case line, ok := <-lines:
				if !ok {
					return
				}
				a = frame(line)
			case <-time.After(time.Duration(r["wake_sec"].n()) * time.Second):
				a = event{kind: 3, ok: true}
			}
		default:
			a = jobEffect(work, r)
		}
	}
}
