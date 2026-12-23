package main

import (
	"os"
	"strings"
	"sync/atomic"
	"unicode"
)

// english : la langue de ce qu'il écrit. Celle de la machine d'abord, puis celle du serveur, une fois branché.
var english atomic.Bool

func init() {
	for _, name := range []string{"LC_ALL", "LC_MESSAGES", "LANG"} {
		if v := os.Getenv(name); v != "" {
			english.Store(!strings.HasPrefix(strings.ToLower(v), "fr"))
			return
		}
	}
}

func say(fr, en string) string {
	if english.Load() {
		return en
	}
	return fr
}

// clean retire d'un texte venu du réseau tout ce qui piloterait un terminal, et le borne.
func clean(text string, limit int) string {
	out := strings.Map(func(r rune) rune {
		if r == unicode.ReplacementChar || !unicode.IsPrint(r) {
			return -1
		}
		return r
	}, text)
	if runes := []rune(out); len(runes) > limit {
		return string(runes[:limit]) + "…"
	}
	return out
}
