//go:build linux

package main

import (
	"archive/zip"
	"bytes"
	"os"
	"strings"
	"testing"
)

func TestInputBounds(t *testing.T) {
	for _, s := range []string{"CMD|0", "SUB|xz", strings.Repeat("x", 257), "SUB|" + strings.Repeat("aa", 4098)} {
		if string(frame(s).frame) != "BAD\n" {
			t.Fatal("bad frame accepted")
		}
	}
	if got := frame("SUB|4142"); got.length != 2 || string(got.input) != "AB" {
		t.Fatal("payload")
	}
}
func TestNoReplace(t *testing.T) {
	d := t.TempDir()
	p := join(d, "result")
	write(p, []byte("once"), true)
	if attempt(func() { write(p, []byte("twice"), true) }) == nil || string(get(p)) != "once" {
		t.Fatal("overwrite")
	}
	must(os.Symlink(p, join(d, "link")))
	if attempt(func() { write(join(d, "link"), nil, true) }) == nil {
		t.Fatal("symlink")
	}
}
func TestArchiveBoundary(t *testing.T) {
	var b bytes.Buffer
	z := zip.NewWriter(&b)
	f, e := z.Create("../escape")
	must(e)
	_, e = f.Write([]byte("no"))
	must(e)
	must(z.Close())
	m := Manifest{Size: uint64(b.Len()), SHA256: hash(b.Bytes())}
	d := t.TempDir()
	if attempt(func() { unpack(b.Bytes(), m, join(d, "unpack")) }) == nil || exists(join(d, "escape")) {
		t.Fatal("archive escaped root")
	}
}

func TestPresentationPulse(t *testing.T) {
	if string(pulse([]byte("9 44 121 kmsdrm\n"), 44)) != "9 44 121\n" {
		t.Fatal("valid")
	}
	for _, line := range []string{"1 44 121 kmsdrm", "2 44 12 dummy", "2 45 12 kmsdrm", "3 44", "-1 44 121 kmsdrm"} {
		if pulse([]byte(line), 44) != nil {
			t.Fatal(line)
		}
	}
}
