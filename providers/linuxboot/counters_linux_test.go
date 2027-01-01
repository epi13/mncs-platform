package main

import (
	"strings"
	"testing"
)

func TestCounters(t *testing.T) {
	raw := "42 9 14 25 3 11 4096 412 12000000 25000 34000 58000 5 22 31 47 10 16"
	if string(graphicsCounters([]byte(raw), 42)) != raw+"\n" {
		t.Fatal("valid counters")
	}
	for _, s := range []string{raw + " 1", raw[3:], strings.Replace(raw, "412", "2401", 1), strings.Replace(raw, "34000", "0", 1), strings.Replace(raw, "4096", "oops", 1), strings.Replace(raw, "12000000", "0", 1)} {
		if graphicsCounters([]byte(s), 42) != nil {
			t.Fatal(s)
		}
	}
	if graphicsCounters([]byte(raw), 41) != nil {
		t.Fatal("wrong renderer")
	}
	if b, ok := writeCount([]byte("wchar: 10\nwrite_bytes: 8192\ncancelled_write_bytes: 2048\n")); !ok || b != 8192 {
		t.Fatal("bad write count")
	}
	if _, ok := writeCount([]byte("cancelled_write_bytes: 12")); ok {
		t.Fatal("missing write count")
	}
}
