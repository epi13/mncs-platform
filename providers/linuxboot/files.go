//go:build linux

package main

import (
	"archive/zip"
	"bytes"
	"context"
	"crypto/sha256"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"syscall"
	"time"
)

func hash(b []byte) string { return fmt.Sprintf("%x", sha256.Sum256(b)) }
func get(p string) []byte  { b, e := os.ReadFile(p); must(e); return b }
func exists(p string) bool { _, e := os.Lstat(p); return e == nil }
func dir(p string)         { must(os.MkdirAll(p, 0755)) }
func syncDir(p string)     { f, e := os.Open(p); must(e); defer f.Close(); must(f.Sync()) }
func write(p string, b []byte, exclusive bool) {
	d := filepath.Dir(p)
	f, e := os.CreateTemp(d, ".next-")
	must(e)
	defer os.Remove(f.Name())
	defer f.Close()
	_, e = f.Write(b)
	must(e)
	must(f.Chmod(0644))
	must(f.Sync())
	must(f.Close())
	if exclusive {
		must(os.Link(f.Name(), p))
	} else {
		must(os.Rename(f.Name(), p))
	}
	syncDir(d)
}
func put(p string, b []byte) { write(p, b, false) }
func lock(p string) *os.File {
	f, e := os.OpenFile(p, os.O_CREATE|os.O_RDWR, 0600)
	must(e)
	must(syscall.Flock(int(f.Fd()), syscall.LOCK_EX|syscall.LOCK_NB))
	return f
}
func swap(p, dst string) {
	tmp := p + ".new-" + fmt.Sprint(os.Getpid())
	must(os.Symlink(dst, tmp))
	defer os.Remove(tmp)
	must(os.Rename(tmp, p))
	syncDir(filepath.Dir(p))
}
func attempt(fn func()) (err error) {
	defer func() {
		if r := recover(); r != nil {
			err = fmt.Errorf("%v", r)
		}
	}()
	fn()
	return nil
}
func fetch(path string, limit int64) []byte {
	check(!strings.Contains(path, "..") && limit > 0 && limit <= 32<<20, "download bound")
	c := http.Client{Timeout: 20 * time.Second, CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}
	resp, e := c.Get(url + "/" + path)
	must(e)
	defer resp.Body.Close()
	check(resp.StatusCode == 200, "download "+path)
	b, e := io.ReadAll(io.LimitReader(resp.Body, limit+1))
	must(e)
	check(len(b) > 0 && int64(len(b)) <= limit, "invalid length")
	return b
}
func verify(raw, sig []byte, ns string) {
	f, e := os.CreateTemp("", "mncs-signature-")
	must(e)
	defer os.Remove(f.Name())
	_, e = f.Write(sig)
	must(e)
	must(f.Close())
	ctx, cancel := context.WithTimeout(context.Background(), 6*time.Second)
	defer cancel()
	c := exec.CommandContext(ctx, "ssh-keygen", "-Y", "verify", "-I", "mncs-release-producer", "-n", "mncs-alpine-"+ns, "-f", trust, "-s", f.Name())
	c.Stdin = bytes.NewReader(raw)
	must(c.Run())
}

type Manifest struct {
	Schema             string
	Arch               string
	Epoch, Build, Size uint64
	Runtime, SHA256    string
}

func manifest(raw, sig []byte) Manifest {
	verify(raw, sig, "boot")
	var m Manifest
	must(json.Unmarshal(raw, &m))
	check(m.Schema == "mncs.alpine.boot/1" && m.Arch == arch && m.Epoch > 0 && m.Build > 0 && m.Size > 0 && m.Size <= 16<<20, "target mismatch")
	return m
}
func unpack(b []byte, m Manifest, d string) {
	check(uint64(len(b)) == m.Size && hash(b) == m.SHA256, "bad boot image")
	z, e := zip.NewReader(bytes.NewReader(b), int64(len(b)))
	must(e)
	check(len(z.File) <= 64, "file count")
	left := uint64(16 << 20)
	for _, x := range z.File {
		check(filepath.IsLocal(x.Name) && filepath.Clean(x.Name) == x.Name && x.Mode().IsRegular() && x.UncompressedSize64 <= left, "bad zip entry")
		left -= x.UncompressedSize64
		r, e := x.Open()
		must(e)
		data, e := io.ReadAll(io.LimitReader(r, int64(x.UncompressedSize64)+1))
		r.Close()
		must(e)
		check(uint64(len(data)) == x.UncompressedSize64, "length")
		p := join(d, x.Name)
		dir(filepath.Dir(p))
		write(p, data, true)
		if x.Mode()&0111 != 0 {
			must(os.Chmod(p, 0755))
		}
	}
	check(exists(join(d, "bin/mncs-alpine-ctl")), "missing consumer")
	if arch == "aarch64" {
		root := join(d, "mncs-tui")
		for _, line := range strings.Split(strings.TrimSpace(string(get(join(root, "SHA256SUMS")))), "\n") {
			h, name, ok := strings.Cut(line, "  ")
			check(ok && filepath.IsLocal(name) && hash(get(join(root, name))) == h, "desktop manifest")
		}
	}
}
