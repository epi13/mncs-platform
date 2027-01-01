package main

import (
	"fmt"
	"os"
	"strings"
	"testing"
)

func TestVolatileMirrors(t *testing.T) {
	d := liveStatus{t.TempDir(), t.TempDir()}
	j := join(d.persistent, "journal.json")
	put(j, []byte("recovery"))
	p := join(d.persistent, "desktop-status.json")
	put(p, []byte("older"))
	for i := 0; i < 50; i++ {
		b := []byte(fmt.Sprint(i))
		statusLine(d, "healthy", b)
		link, e := os.Readlink(p)
		if e != nil || link != join(d.runtime, "desktop-status.json") || string(get(p)) != string(b) {
			t.Fatal("stale")
		}
	}
	if string(get(j)) != "recovery" || attempt(func() { d.publish("journal.json", nil) }) == nil {
		t.Fatal("journal")
	}
	if err := os.RemoveAll(d.runtime); err != nil {
		t.Fatal(err)
	}
	if !os.IsNotExist(func() error { _, e := os.Stat(p); return e }()) {
		t.Fatal("stale proof after reboot")
	}
	d.runtime = ""
	statusLine(d, "old", []byte("fallback"))
	if string(get(p)) != "fallback" || string(get(j)) != "recovery" {
		t.Fatal("legacy recovery")
	}
}
func TestSignedProviderBinding(t *testing.T) {
	m := Manifest{Epoch: 14, Build: 13008, SHA256: strings.Repeat("a", 64), Runtime: strings.Repeat("b", 64)}
	h := strings.Repeat("c", 64)
	d := statusProvider{"mncs.alpine.status-provider/1", m.SHA256, m.Runtime, h, 14, 13008}
	checkStatusProvider(d, m, 14, h)
	for i := 0; i < 7; i++ {
		v := d
		good := uint64(14)
		switch i {
		case 0:
			v.Epoch++
		case 1:
			v.Build++
		case 2:
			v.Parent = ""
		case 3:
			v.Runtime = ""
		case 4:
			v.Launcher = ""
		case 5:
			v.Schema = ""
		case 6:
			good++
		}
		if attempt(func() { checkStatusProvider(v, m, good, h) }) == nil {
			t.Fatal("provider mismatch", i)
		}
	}
}
