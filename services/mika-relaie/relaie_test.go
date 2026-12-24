package main

import (
	"bytes"
	"context"
	"crypto/rand"
	"encoding/binary"
	"encoding/json"
	"errors"
	"io"
	"net"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/coder/websocket"
)

// server joue le serveur de Mika : il accepte un relais, puis laisse le test parler.
func server(t *testing.T, talk func(ctx context.Context, ws *websocket.Conn)) (string, *string) {
	t.Helper()
	key := new(string)
	s := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		*key = r.Header.Get("Authorization")
		ws, err := websocket.Accept(w, r, nil)
		if err != nil {
			return
		}
		defer ws.CloseNow()
		ws.SetReadLimit(1 << 20)
		talk(r.Context(), ws)
	}))
	t.Cleanup(s.Close)
	target, err := endpoint(s.URL)
	if err != nil {
		t.Fatal(err)
	}
	return target, key
}

func put(t *testing.T, ctx context.Context, ws *websocket.Conn, v any) {
	t.Helper()
	raw, _ := json.Marshal(v)
	if err := ws.Write(ctx, websocket.MessageText, raw); err != nil {
		t.Error(err)
	}
}

func take(t *testing.T, ctx context.Context, ws *websocket.Conn) (map[string]any, []byte) {
	t.Helper()
	ctx, cancel := context.WithTimeout(ctx, 10*time.Second)
	defer cancel()
	kind, raw, err := ws.Read(ctx)
	if err != nil {
		t.Error(err)
		return nil, nil
	}
	if kind == websocket.MessageBinary {
		return nil, raw
	}
	var m map[string]any
	_ = json.Unmarshal(raw, &m)
	return m, nil
}

func echoServer(t *testing.T) (port int) {
	t.Helper()
	l, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { l.Close() })
	go func() {
		for {
			c, err := l.Accept()
			if err != nil {
				return
			}
			go func() { defer c.Close(); _, _ = io.Copy(c, c) }()
		}
	}()
	return l.Addr().(*net.TCPAddr).Port
}

// Un mégaoctet aller et retour : chaque sens s'arrête à son crédit et reprend quand on le rend.
func TestStreamCarriesBytesWithinItsCredit(t *testing.T) {
	port := echoServer(t)
	want := make([]byte, 1<<20)
	_, _ = rand.Read(want)
	got := []byte{}
	target, key := server(t, func(ctx context.Context, ws *websocket.Conn) {
		if m, _ := take(t, ctx, ws); m["type"] != "hello" || m["system"] == "" {
			t.Errorf("hello : %v", m)
		}
		put(t, ctx, ws, message{Type: "welcome", Name: "Essai", Language: "fr"})
		put(t, ctx, ws, message{Type: "open", ID: 7, Host: "127.0.0.1", Port: port})
		if m, _ := take(t, ctx, ws); m["type"] != "opened" {
			t.Errorf("opened : %v", m)
		}
		credit, sent, owed := window, 0, 0
		for len(got) < len(want) && !t.Failed() {
			for sent < len(want) && credit > 0 {
				n := min(chunk, credit, len(want)-sent)
				frame := binary.BigEndian.AppendUint32(nil, 7)
				if err := ws.Write(ctx, websocket.MessageBinary, append(frame, want[sent:sent+n]...)); err != nil {
					t.Error(err)
					return
				}
				sent, credit = sent+n, credit-n
			}
			m, data := take(t, ctx, ws)
			if data != nil {
				got = append(got, data[4:]...)
				if owed += len(data) - 4; owed > window {
					t.Errorf("le relais a dépassé son crédit : %d", owed)
				}
				if owed >= window/2 {
					put(t, ctx, ws, message{Type: "credit", ID: 7, Bytes: owed})
					owed = 0
				}
			} else if m["type"] == "credit" {
				credit += int(m["bytes"].(float64))
			} else if m != nil {
				t.Errorf("inattendu : %v", m)
			}
		}
		_ = ws.Close(closeUnknown, "")
	})
	welcomed := false
	err := connect(t.Context(), target, "mkr_essai", true, func() { welcomed = true })
	var final *finalError
	if !errors.As(err, &final) || final.code != exitRefused {
		t.Fatalf("une clé refusée arrête tout : %v", err)
	}
	if !welcomed || *key != "Bearer mkr_essai" || !bytes.Equal(got, want) {
		t.Fatalf("accueilli %v, clé %q, %d octets sur %d", welcomed, *key, len(got), len(want))
	}
}

func TestAClosedPortSaysSo(t *testing.T) {
	l, _ := net.Listen("tcp", "127.0.0.1:0")
	port := l.Addr().(*net.TCPAddr).Port
	l.Close()
	target, _ := server(t, func(ctx context.Context, ws *websocket.Conn) {
		take(t, ctx, ws)
		put(t, ctx, ws, message{Type: "open", ID: 1, Host: "127.0.0.1", Port: port})
		if m, _ := take(t, ctx, ws); m["type"] != "failed" || m["why"] != "closed_port" {
			t.Errorf("%v", m)
		}
		_ = ws.Close(closeReplaced, "")
	})
	var final *finalError
	if err := connect(t.Context(), target, "mkr_x", true, func() {}); !errors.As(err, &final) || final.code != exitReplaced {
		t.Fatalf("%v", err)
	}
}

func TestPingAndScanAnswerFromHere(t *testing.T) {
	l, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	defer l.Close()
	go func() {
		for {
			c, err := l.Accept()
			if err != nil {
				return
			}
			_, _ = c.Write([]byte("SSH-2.0-Essai\x1b[2J\r\nla suite"))
			defer c.Close()
		}
	}()
	port := l.Addr().(*net.TCPAddr).Port
	target, _ := server(t, func(ctx context.Context, ws *websocket.Conn) {
		take(t, ctx, ws)
		put(t, ctx, ws, message{Type: "ping", ID: 1, Hosts: []string{"127.0.0.1", "nulle-part.invalid"}, Count: 2})
		seen := map[string]map[string]any{}
		for m, _ := take(t, ctx, ws); m != nil && m["type"] != "done"; m, _ = take(t, ctx, ws) {
			seen[m["host"].(string)] = m
		}
		if seen["127.0.0.1"]["received"] != 2.0 || seen["nulle-part.invalid"]["why"] != "unknown_host" {
			t.Errorf("ping : %v", seen)
		}
		put(t, ctx, ws, message{Type: "scan", ID: 2, Hosts: []string{"127.0.0.1"}, Ports: []int{port, 1}})
		m, _ := take(t, ctx, ws)
		raw, _ := json.Marshal(m["ports"])
		if m["type"] != "host" || !strings.Contains(string(raw), "SSH-2.0-Essai[2J") || strings.Contains(string(raw), `"port":1,`) {
			t.Errorf("scan : %v", m)
		}
		if m, _ := take(t, ctx, ws); m["type"] != "done" || m["tried"] != 1.0 {
			t.Errorf("fin : %v", m)
		}
		_ = ws.Close(closeUnknown, "")
	})
	_ = connect(t.Context(), target, "mkr_x", true, func() {})
}

// Une adresse connue d'avance se rejuge une fois que le système l'a redemandée, et une demande arrêtée n'attend plus.
func TestAKnownAddressIsJudgedOnceAskedAgain(t *testing.T) {
	for _, end := range []presence{proven, unproven} {
		looks := 0
		_, is := settled(t.Context(), func() (string, presence) {
			if looks++; looks < 3 {
				return "02:00:00:00:00:44", asking
			}
			return "02:00:00:00:00:44", end
		})
		if is != end || looks != 3 {
			t.Errorf("%d au bout de %d regards, on attendait %d", is, looks, end)
		}
	}
	ctx, stop := context.WithCancel(t.Context())
	stop()
	if _, is := settled(ctx, func() (string, presence) { return "", asking }); is == proven {
		t.Error("arrêtée, elle ne prouve rien")
	}
}

func TestEndpointKeepsTheKeyOffPlainHTTP(t *testing.T) {
	for in, want := range map[string]string{
		"mika.exemple.fr":           "wss://mika.exemple.fr/api/relais",
		"https://mika.exemple.fr/":  "wss://mika.exemple.fr/api/relais",
		"http://127.0.0.1:8001":     "ws://127.0.0.1:8001/api/relais",
		"http://192.168.1.20:8001/": "ws://192.168.1.20:8001/api/relais",
		"http://1.1.1.1":            "",
		"ftp://mika":                "",
		"":                          "",
	} {
		if got, err := endpoint(in); got != want || (want == "") != (err != nil) {
			t.Errorf("%q → %q, %v", in, got, err)
		}
	}
}

func TestExpandSkipsTheEdgesAndStaysBounded(t *testing.T) {
	if got := expand(t.Context(), []string{"10.0.0.0/30", "10.0.0.1"}); len(got) != 2 || got[0].String() != "10.0.0.1" {
		t.Errorf("%v", got)
	}
	if got := expand(t.Context(), []string{"10.0.0.0/8"}); len(got) != addressesMax {
		t.Errorf("%d", len(got))
	}
}

func TestTheConfigBesideTheProgramComesFirst(t *testing.T) {
	t.Setenv("XDG_CONFIG_HOME", t.TempDir())
	t.Setenv("HOME", t.TempDir())
	away, err := configPath()
	if err != nil || filepath.Base(away) != "config.json" {
		t.Fatalf("sans rien à côté : %q, %v", away, err)
	}
	exe, err := os.Executable()
	if err != nil {
		t.Fatal(err)
	}
	if exe, err = filepath.EvalSymlinks(exe); err != nil {
		t.Fatal(err)
	}
	near := filepath.Join(filepath.Dir(exe), besideName)
	if err := os.WriteFile(near, []byte(`{"serveur": "https://mika.exemple.fr", "cle": "mkr_a", "relais": "La maison", "pour": "Léa"}`), 0o600); err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { os.Remove(near) })
	got, err := configPath()
	if err != nil || got != near {
		t.Fatalf("elle est à côté : %q, %v", got, err)
	}
	c, asked := settle(nil, got)
	if asked || c != (config{"https://mika.exemple.fr", "mkr_a", "La maison", "Léa"}) {
		t.Fatalf("lue sans rien demander : %+v, %v", c, asked)
	}
}
