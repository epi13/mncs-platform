//go:build linux

package main

import (
	"bytes"
	"fmt"
	"io"
	"os"
	"strings"
	"syscall"
	"time"
)

// A direct probe reads only newly appended frames under the endpoint request lock.
func challenge(id, nonce uint64) {
	rd := join(roll, "resident")
	l := lock(join(rd, "req.lock"))
	defer l.Close()
	f, e := os.Open(join(rd, "out.log"))
	must(e)
	defer f.Close()
	h := make([]byte, 512)
	n, _ := f.Read(h)
	var pid uint64
	var sha string
	_, e = fmt.Sscanf(string(h[:n]), "BRIDGE_VM_PID=%d\nBRIDGE_ARTIFACT_SHA256=%s", &pid, &sha)
	must(e)
	_, e = f.Seek(0, io.SeekEnd)
	must(e)
	in, e := os.OpenFile(join(rd, "in.fifo"), os.O_WRONLY|syscall.O_NONBLOCK, 0)
	must(e)
	defer in.Close()
	_, e = fmt.Fprintf(in, "CHAL,%d,%d\n", id, nonce)
	must(e)
	var b bytes.Buffer
	for i := 0; i < 150; i++ {
		_, e = io.CopyN(&b, f, 8192)
		if e != nil && e != io.EOF {
			panic(e)
		}
		lines := strings.Split(b.String(), "\n")
		for _, line := range lines[:len(lines)-1] {
			if strings.HasPrefix(line, "CHAL,"+s(id)+",") && len(strings.Split(line, ",")) == 4 {
				check(pid > 0 && syscall.Kill(int(pid), 0) == nil, "dead VM")
				fmt.Printf("%s,%d,%s\n", line, pid, sha)
				return
			}
		}
		time.Sleep(40 * time.Millisecond)
	}
	panic("no correlated reply")
}
