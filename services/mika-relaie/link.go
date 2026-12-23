package main

import (
	"context"
	"encoding/binary"
	"encoding/json"
	"errors"
	"fmt"
	"net"
	"net/http"
	"net/netip"
	"net/url"
	"os"
	"runtime"
	"strconv"
	"strings"
	"sync"
	"time"

	"github.com/coder/websocket"
)

// Le protocole (backend/docs/moteur/relais.md) : une WebSocket ; des trames de texte (JSON) pour demander et répondre,
// des trames binaires pour les octets d'une connexion (son numéro sur quatre octets, puis les octets). Chaque sens d'une
// connexion a son crédit : on n'envoie que ce que l'autre bout a dit pouvoir recevoir.
const (
	doorPath    = "/api/relais"
	window      = 256 * 1024 // le crédit de départ d'une connexion, dans chaque sens
	chunk       = 32 * 1024
	streamsMax  = 128
	jobsMax     = 4
	dialTimeout = 10 * time.Second
	sendTimeout = 30 * time.Second
	beatEvery   = 20 * time.Second
	frameMax    = 1 << 20
	// comment le serveur ferme : clé refusée, http hors du réseau local, la même clé branchée ailleurs
	closeUnknown  = 4401
	closeInsecure = 4403
	closeReplaced = 4409
)

// finalError : une fin qu'un nouvel essai ne changerait pas.
type finalError struct {
	code int
	text string
}

func (e *finalError) Error() string { return e.text }

type message struct {
	Type     string   `json:"type"`
	ID       uint32   `json:"id,omitempty"`
	Host     string   `json:"host,omitempty"`
	Port     int      `json:"port,omitempty"`
	Bytes    int      `json:"bytes,omitempty"`
	Abort    bool     `json:"abort,omitempty"`
	Why      string   `json:"why,omitempty"`
	Hosts    []string `json:"hosts,omitempty"`
	Ports    []int    `json:"ports,omitempty"`
	Count    int      `json:"count,omitempty"`
	Name     string   `json:"name,omitempty"`
	Language string   `json:"language,omitempty"`
	Tried    int      `json:"tried,omitempty"`
}

type hello struct {
	Type     string   `json:"type"`
	Version  string   `json:"version"`
	Hostname string   `json:"hostname"`
	System   string   `json:"system"`
	Networks []string `json:"networks"`
}

// endpoint lit l'adresse de Mika et en fait celle de la porte des relais. Le http n'est admis que vers cette machine ou
// le réseau local : ailleurs, la clé passerait en clair.
func endpoint(server string) (string, error) {
	raw := strings.TrimSpace(server)
	if raw == "" {
		return "", errors.New(say("Il me faut l'adresse de Mika.", "I need Mika's address."))
	}
	if !strings.Contains(raw, "://") {
		raw = "https://" + raw
	}
	u, err := url.Parse(raw)
	if err != nil || u.Hostname() == "" {
		return "", errors.New(say("Adresse illisible : ", "Unreadable address: ") + clean(server, 200))
	}
	switch u.Scheme {
	case "https", "wss":
		u.Scheme = "wss"
	case "http", "ws":
		if !local(u.Hostname()) {
			return "", errors.New(say("En http, la clé passerait en clair : prends l'adresse en https.",
				"Over http the key would travel in the clear: use the https address."))
		}
		u.Scheme = "ws"
	default:
		return "", errors.New(say("L'adresse commence par https://", "The address starts with https://"))
	}
	u.Path, u.RawQuery, u.Fragment, u.User = strings.TrimSuffix(u.Path, "/")+doorPath, "", "", nil
	return u.String(), nil
}

func local(host string) bool {
	found, err := net.LookupHost(host)
	if err != nil || len(found) == 0 {
		return false
	}
	for _, text := range found {
		ip, err := netip.ParseAddr(text)
		if err != nil {
			return false
		}
		ip = ip.Unmap()
		if !ip.IsLoopback() && !ip.IsPrivate() && !ip.IsLinkLocalUnicast() {
			return false
		}
	}
	return true
}

// networks : les réseaux IPv4 de cette machine, pour que Mika sache quoi chercher.
func networks() []string {
	out := []string{}
	seen := map[string]bool{}
	faces, _ := net.Interfaces()
	for _, face := range faces {
		if face.Flags&net.FlagUp == 0 || face.Flags&net.FlagLoopback != 0 {
			continue
		}
		addrs, _ := face.Addrs()
		for _, a := range addrs {
			p, err := netip.ParsePrefix(a.String())
			if err != nil || !p.Addr().Is4() || p.Addr().IsLinkLocalUnicast() || p.Bits() > 30 {
				continue
			}
			if text := p.Masked().String(); !seen[text] && len(out) < 20 {
				seen[text] = true
				out = append(out, text)
			}
		}
	}
	return out
}

type link struct {
	ctx     context.Context
	ws      *websocket.Conn
	quiet   bool
	probe   *prober
	mu      sync.Mutex
	streams map[uint32]*stream
	jobs    map[uint32]context.CancelFunc
}

// connect tient un branchement, du premier mot à la coupure ; welcomed : le serveur a accepté la clé.
func connect(ctx context.Context, target, key string, quiet bool, welcomed func()) error {
	ctx, cancel := context.WithCancel(ctx)
	defer cancel()
	dialing, done := context.WithTimeout(ctx, dialTimeout*2)
	defer done()
	ws, answer, err := websocket.Dial(dialing, target, &websocket.DialOptions{
		HTTPHeader:      http.Header{"Authorization": {"Bearer " + key}, "User-Agent": {"mika-relaie/" + version}},
		CompressionMode: websocket.CompressionDisabled,
	})
	if err != nil {
		if answer != nil && answer.StatusCode == http.StatusNotFound {
			return errors.New(say("ce serveur n'a pas de porte pour les relais : est-il à jour ?",
				"this server has no door for relays: is it up to date?"))
		}
		return err
	}
	defer ws.CloseNow()
	ws.SetReadLimit(frameMax)
	l := &link{ctx: ctx, ws: ws, quiet: quiet, probe: newProber(), streams: map[uint32]*stream{},
		jobs: map[uint32]context.CancelFunc{}}
	defer l.probe.close()
	defer l.closeAll()
	name, _ := os.Hostname()
	if err := l.send(hello{"hello", version, name, runtime.GOOS + "/" + runtime.GOARCH, networks()}); err != nil {
		return ended(err)
	}
	go l.beat(cancel)
	for {
		kind, data, err := ws.Read(ctx)
		if err != nil {
			return ended(err)
		}
		if kind == websocket.MessageBinary {
			l.bytes(data)
			continue
		}
		var m message
		if json.Unmarshal(data, &m) != nil {
			continue
		}
		if m.Type == "welcome" {
			if m.Language != "" {
				english.Store(m.Language != "fr")
			}
			welcomed()
			u, _ := url.Parse(target)
			note(fmt.Sprintf(say("Branché à %s, sous le nom « %s ».", "Connected to %s, as “%s”."), u.Host, m.Name))
			continue
		}
		l.handle(m)
	}
}

// ended traduit la fermeture du serveur : ce qu'un nouvel essai ne changerait pas est une finalError.
func ended(err error) error {
	switch websocket.CloseStatus(err) {
	case closeUnknown:
		return &finalError{exitRefused, say("Clé refusée : ce relais a été retiré, ou sa clé a changé.",
			"Key refused: this relay was removed, or its key changed.")}
	case closeInsecure:
		return &finalError{exitRefused, say("Le serveur refuse les relais en http : prends son adresse en https.",
			"The server refuses relays over http: use its https address.")}
	case closeReplaced:
		return &finalError{exitReplaced, say("La même clé vient de se brancher ailleurs : je m'arrête ici.",
			"The same key just connected elsewhere: stopping here.")}
	}
	return err
}

func (l *link) told(text string) {
	if !l.quiet {
		note(text)
	}
}

func (l *link) send(v any) error {
	raw, err := json.Marshal(v)
	if err != nil {
		return err
	}
	return l.write(websocket.MessageText, raw)
}

func (l *link) write(kind websocket.MessageType, raw []byte) error {
	ctx, cancel := context.WithTimeout(l.ctx, sendTimeout)
	defer cancel()
	return l.ws.Write(ctx, kind, raw)
}

// beat : un serveur qui ne répond plus (une mise en veille, un réseau changé) coupe le branchement, qui se retente.
func (l *link) beat(cut context.CancelFunc) {
	tick := time.NewTicker(beatEvery)
	defer tick.Stop()
	for {
		select {
		case <-l.ctx.Done():
			return
		case <-tick.C:
			ctx, cancel := context.WithTimeout(l.ctx, beatEvery)
			err := l.ws.Ping(ctx)
			cancel()
			if err != nil {
				cut()
				return
			}
		}
	}
}

func (l *link) handle(m message) {
	switch m.Type {
	case "open":
		go l.open(m)
	case "close":
		if s := l.stream(m.ID); s != nil {
			s.finish(m.Abort)
		}
	case "credit":
		if s := l.stream(m.ID); s != nil {
			s.allow(m.Bytes)
		}
	case "ping", "scan":
		l.job(m)
	case "stop":
		l.mu.Lock()
		cancel := l.jobs[m.ID]
		l.mu.Unlock()
		if cancel != nil {
			cancel()
		}
	}
}

func (l *link) bytes(data []byte) {
	if len(data) <= 4 {
		return
	}
	if s := l.stream(binary.BigEndian.Uint32(data)); s != nil {
		s.push(data[4:])
	}
}

// ── une connexion TCP ──

type stream struct {
	l       *link
	id      uint32
	conn    net.Conn
	mu      sync.Mutex
	moved   *sync.Cond
	credit  int      // ce que le serveur peut encore recevoir
	waiting [][]byte // ce qu'il a envoyé, pas encore écrit vers la machine
	held    int
	ending  bool // plus rien à recevoir du serveur : vider, puis fermer
	dead    bool
}

func (l *link) stream(id uint32) *stream {
	l.mu.Lock()
	defer l.mu.Unlock()
	return l.streams[id]
}

func (l *link) open(m message) {
	where := net.JoinHostPort(m.Host, strconv.Itoa(m.Port))
	l.mu.Lock()
	full, taken := len(l.streams) >= streamsMax, l.streams[m.ID] != nil
	l.mu.Unlock()
	if full || taken || m.Port < 1 || m.Port > 65535 {
		_ = l.send(message{Type: "failed", ID: m.ID, Why: "refused"})
		return
	}
	dialer := net.Dialer{Timeout: dialTimeout}
	conn, err := dialer.DialContext(l.ctx, "tcp", where)
	if err != nil {
		l.told(fmt.Sprintf(say("Connexion à %s : pas de réponse.", "Connection to %s: no answer."), where))
		_ = l.send(message{Type: "failed", ID: m.ID, Why: why(err)})
		return
	}
	s := &stream{l: l, id: m.ID, conn: conn, credit: window}
	s.moved = sync.NewCond(&s.mu)
	l.mu.Lock()
	l.streams[m.ID] = s
	l.mu.Unlock()
	if l.ctx.Err() != nil || l.send(message{Type: "opened", ID: m.ID, Host: conn.RemoteAddr().String()}) != nil {
		s.kill(false)
		return
	}
	l.told(fmt.Sprintf(say("Connexion à %s ouverte.", "Connection to %s opened."), where))
	go s.toMachine()
	s.toServer()
	l.told(fmt.Sprintf(say("Connexion à %s fermée.", "Connection to %s closed."), where))
}

// why : pourquoi une connexion n'a pas abouti, en un mot que le serveur sait dire.
func why(err error) string {
	var dns *net.DNSError
	var slow net.Error
	switch {
	case errors.As(err, &dns):
		return "unknown_host"
	case refusedByHost(err):
		return "closed_port"
	case errors.As(err, &slow) && slow.Timeout():
		return "timeout"
	}
	return "unreachable"
}

// toServer lit la machine et l'envoie au serveur, dans la limite de son crédit.
func (s *stream) toServer() {
	defer s.kill(true)
	frame := make([]byte, 4+chunk)
	binary.BigEndian.PutUint32(frame, s.id)
	for {
		s.mu.Lock()
		for s.credit <= 0 && !s.dead {
			s.moved.Wait()
		}
		room, dead := min(s.credit, chunk), s.dead
		s.mu.Unlock()
		if dead {
			return
		}
		n, err := s.conn.Read(frame[4 : 4+room])
		if n > 0 {
			s.mu.Lock()
			s.credit -= n
			s.mu.Unlock()
			if s.l.write(websocket.MessageBinary, frame[:4+n]) != nil {
				return
			}
		}
		if err != nil {
			return
		}
	}
}

// toMachine écrit vers la machine ce que le serveur a envoyé, et lui rend son crédit.
func (s *stream) toMachine() {
	for {
		s.mu.Lock()
		for len(s.waiting) == 0 && !s.ending && !s.dead {
			s.moved.Wait()
		}
		if s.dead || len(s.waiting) == 0 {
			s.mu.Unlock()
			s.kill(false)
			return
		}
		data := s.waiting[0]
		s.waiting = s.waiting[1:]
		ending := s.ending
		s.mu.Unlock()
		if ending {
			_ = s.conn.SetWriteDeadline(time.Now().Add(5 * time.Second))
		}
		if _, err := s.conn.Write(data); err != nil {
			s.kill(true)
			return
		}
		s.mu.Lock()
		s.held -= len(data)
		s.mu.Unlock()
		if !ending {
			_ = s.l.send(message{Type: "credit", ID: s.id, Bytes: len(data)})
		}
	}
}

func (s *stream) push(data []byte) {
	s.mu.Lock()
	over := s.held+len(data) > window // le serveur a dépassé son crédit : ce n'est plus notre protocole
	if !over && !s.dead && !s.ending {
		s.waiting = append(s.waiting, data)
		s.held += len(data)
		s.moved.Broadcast()
	}
	s.mu.Unlock()
	if over {
		s.kill(true)
	}
}

func (s *stream) allow(n int) {
	s.mu.Lock()
	if n > 0 && n <= window {
		s.credit = min(s.credit+n, window)
		s.moved.Broadcast()
	}
	s.mu.Unlock()
}

func (s *stream) finish(abort bool) {
	if abort {
		s.kill(false)
		return
	}
	s.mu.Lock()
	s.ending = true
	s.moved.Broadcast()
	s.mu.Unlock()
}

// kill ferme la connexion une seule fois ; tell : le serveur ne le sait pas encore.
func (s *stream) kill(tell bool) {
	s.mu.Lock()
	was := s.dead
	s.dead = true
	s.moved.Broadcast()
	s.mu.Unlock()
	if was {
		return
	}
	_ = s.conn.Close()
	s.l.mu.Lock()
	delete(s.l.streams, s.id)
	s.l.mu.Unlock()
	if tell {
		_ = s.l.send(message{Type: "close", ID: s.id})
	}
}

func (l *link) closeAll() {
	l.mu.Lock()
	streams := make([]*stream, 0, len(l.streams))
	for _, s := range l.streams {
		streams = append(streams, s)
	}
	for _, cancel := range l.jobs {
		cancel()
	}
	l.mu.Unlock()
	for _, s := range streams {
		s.kill(false)
	}
}

// ── un ping, un scan ──

func (l *link) job(m message) {
	ctx, cancel := context.WithTimeout(l.ctx, jobTimeout)
	l.mu.Lock()
	refused := len(l.jobs) >= jobsMax || l.jobs[m.ID] != nil
	if !refused {
		l.jobs[m.ID] = cancel
	}
	l.mu.Unlock()
	if refused {
		cancel()
		_ = l.send(message{Type: "done", ID: m.ID, Why: "busy"})
		return
	}
	go func() {
		defer func() {
			cancel()
			l.mu.Lock()
			delete(l.jobs, m.ID)
			l.mu.Unlock()
		}()
		what := clean(strings.Join(m.Hosts, ", "), 200)
		tried := 0
		if m.Type == "ping" {
			l.told("Ping : " + what)
			tried = l.probe.ping(ctx, m.Hosts, m.Count, func(r pingResult) { r.ID = m.ID; _ = l.send(r) })
		} else {
			l.told("Scan : " + what)
			tried = l.probe.scan(ctx, m.Hosts, m.Ports, func(r hostResult) { r.ID = m.ID; _ = l.send(r) })
		}
		end := message{Type: "done", ID: m.ID, Tried: tried}
		if ctx.Err() == context.DeadlineExceeded {
			end.Why = "timeout"
		}
		_ = l.send(end)
	}()
}
