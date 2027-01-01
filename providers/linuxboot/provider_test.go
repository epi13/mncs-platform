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

func TestRootDisplay(t *testing.T) {
	root := t.TempDir()
	m := Manifest{SHA256: "original", Runtime: "rt", Build: 22, Epoch: 8}
	d := rootDisplay{"mncs.alpine.root-display/1", "original", "rt", 8, 22, map[string]string{}}
	for _, f := range []string{"bin/mncs-desktop", "target/devices/terminal", "target/devices/screen", "target/devices/atlas", "artifacts/build.json"} {
		name := "mncs-tui/" + f
		dir(join(root, name[:strings.LastIndex(name, "/")]))
		put(join(root, name), []byte(f))
		d.Files[name] = hash([]byte(f))
	}
	checkDisplay(d, m, root)
	for _, k := range []string{"base", "content", "missing", "escape"} {
		bad := d
		bad.Files = map[string]string{}
		for n, v := range d.Files {
			bad.Files[n] = v
		}
		switch k {
		case "base":
			bad.Parent = "other"
		case "content":
			bad.Files["mncs-tui/target/devices/atlas"] = hash(nil)
		case "missing":
			delete(bad.Files, "mncs-tui/target/devices/screen")
		case "escape":
			bad.Files["../x"] = hash(nil)
		}
		if attempt(func() { checkDisplay(bad, m, root) }) == nil {
			t.Fatal(k)
		}
	}
}
func TestPresentationCounters(t *testing.T) {
	const head = "18 7 123 kmsdrm 3 42000 2 10 30 1 960 540 123 77 "
	if string(pulse([]byte(head+"35 600 900"), 7)) != "18 7 123 3 42000 2 10 30 1 960 540 123 77 35 600 900\n" {
		t.Fatal("raster counters")
	}
	for _, tail := range []string{"3 0 9", "1 9 8", "3 5", "3 2 5 9", "18001 1 2"} {
		if pulse([]byte(head+tail), 7) != nil {
			t.Fatal(tail)
		}
	}
	if string(pulse([]byte("18 7 123 kmsdrm 3 42000 2 10 30 1 960 540 123 77"), 7)) != "18 7 123 3 42000 2 10 30 1 960 540 123 77\n" {
		t.Fatal("counters")
	}
	for _, s := range []string{"18 7 123 kmsdrm 3 42000 2 10 30 1 0 540 1 2", "18 7 123 kmsdrm 3 42000 2 10 30 0 960 540 1 2", "18 7 123 kmsdrm 19 42000 2 10 30 1", "18 7 123 kmsdrm 1 42000 2 10 30 1"} {
		if pulse([]byte(s), 7) != nil {
			t.Fatal("incoherent counters")
		}
	}
}
