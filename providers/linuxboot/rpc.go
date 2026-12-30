//go:build linux

package main

import (
	"bufio"
	"bytes"
	"encoding/json"
	"fmt"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"strconv"
	"syscall"
	"time"
)

type M = map[string]any
type V struct {
	Integer *struct {
		Type  M           `json:"type"`
		Value json.Number `json:"value"`
	} `json:"integer,omitempty"`
	Boolean *struct {
		Value bool `json:"value"`
	} `json:"boolean,omitempty"`
	Sequence *struct {
		Values []V `json:"values"`
	} `json:"sequence,omitempty"`
	Byte *struct {
		Value byte `json:"value"`
	} `json:"byte,omitempty"`
	Record *struct {
		Type   string              `json:"type_identity"`
		Name   string              `json:"name"`
		Fields [][]json.RawMessage `json:"fields"`
	} `json:"record,omitempty"`
}

func must(e error) {
	if e != nil {
		panic(e)
	}
}
func check(b bool, msg string) {
	if !b {
		panic(msg)
	}
}
func enc(v any) []byte { b, e := json.Marshal(v); must(e); return b }
func val(raw []byte) V { var v V; must(json.Unmarshal(raw, &v)); return v }
func (v V) fields() map[string]V {
	m := map[string]V{}
	for _, p := range v.Record.Fields {
		var k string
		must(json.Unmarshal(p[0], &k))
		m[k] = val(p[1])
	}
	return m
}
func (v V) n() uint64 { return num(v.Integer.Value.String()) }
func (v V) b() bool   { return v.Boolean.Value }
func (v V) data() []byte {
	b := make([]byte, len(v.Sequence.Values))
	for i, x := range v.Sequence.Values {
		b[i] = x.Byte.Value
	}
	return b
}
func num(s string) uint64 { n, e := strconv.ParseUint(s, 10, 64); must(e); return n }
func s(n uint64) string   { return strconv.FormatUint(n, 10) }
func arg(v any) any {
	switch a := v.(type) {
	case bool:
		return M{"boolean": M{"value": a}}
	case []byte:
		var b bytes.Buffer
		b.WriteString(`{"sequence":{"values":[`)
		for i, c := range a {
			if i > 0 {
				b.WriteByte(',')
			}
			fmt.Fprintf(&b, `{"byte":{"value":%d}}`, c)
		}
		b.WriteString("]}}")
		return json.RawMessage(b.Bytes())
	case V, json.RawMessage:
		return v
	case int, uint64, int64:
		_, signed := v.(int64)
		return M{"integer": M{"type": M{"bits": 64, "signed": signed}, "value": v}}
	}
	panic(fmt.Sprintf("unexpected argument %T", v))
}

type VM struct {
	cmd      *exec.Cmd
	in       io.WriteCloser
	out      *bufio.Scanner
	id       int
	identity string
}

func startVM(art string) *VM {
	c := exec.Command(join(roll, "bin/mncs-vm"), "serve", "--artifact", art)
	c.SysProcAttr = &syscall.SysProcAttr{Pdeathsig: syscall.SIGKILL}
	c.Env = append(os.Environ(), "LD_LIBRARY_PATH="+join(roll, "lib"))
	c.Stderr = os.Stderr
	in, e := c.StdinPipe()
	must(e)
	out, e := c.StdoutPipe()
	must(e)
	sc := bufio.NewScanner(out)
	sc.Buffer(make([]byte, 65536), 32<<20)
	must(c.Start())
	v := &VM{cmd: c, in: in, out: sc}
	var h struct {
		ID string `json:"artifact_id"`
	}
	v.read(&h)
	check(h.ID != "", "missing VM handshake")
	v.identity = h.ID
	return v
}
func (v *VM) read(dst any) {
	timer := time.AfterFunc(35*time.Second, func() { v.cmd.Process.Kill() })
	defer timer.Stop()
	check(v.out.Scan(), "VM EOF")
	must(json.Unmarshal(v.out.Bytes(), dst))
}
func (v *VM) close() {
	if v == nil || v.cmd == nil {
		return
	}
	v.in.Close()
	v.cmd.Process.Kill()
	v.cmd.Wait()
	v.cmd = nil
}
func (v *VM) call(module, name string, args ...any) V {
	v.id++
	a := make([]any, len(args))
	for i, x := range args {
		a[i] = arg(x)
	}
	msg := M{"schema_version": "mncs.vm.session/1", "id": v.id, "request": M{"schema_version": "0.1", "target": M{"module": module, "function": name}, "arguments": a, "step_budget": 4000000}}
	_, e := v.in.Write(append(enc(msg), '\n'))
	must(e)
	var r struct {
		ID     int
		OK     bool
		Result struct {
			Execution struct {
				Artifact string `json:"artifact_identity"`
				Status   string
				Returned []json.RawMessage
			}
		}
	}
	v.read(&r)
	x := r.Result.Execution
	if !r.OK || r.ID != v.id || x.Status != "returned" || x.Artifact != v.identity || len(x.Returned) != 1 {
		panic(fmt.Sprintf("%s: %.600s", name, v.out.Bytes()))
	}
	return val(x.Returned[0])
}
func (v *VM) policy(name string, args ...any) V {
	return v.call("mncs.alpine.rolling_update", name, args...)
}
func (v *VM) decide(name string, args ...any) uint64 { return v.policy(name, args...).n() }

var join = filepath.Join
var roll, base, trust, policy, arch, url string
