//go:build !windows

package main

import (
	"bytes"
	"context"
	"crypto/rand"
	"errors"
	"net"
	"net/netip"
	"os"
	"sync"
	"sync/atomic"
	"syscall"
	"time"

	"golang.org/x/net/icmp"
	"golang.org/x/net/ipv4"
	"golang.org/x/net/ipv6"
)

func refusedByHost(err error) bool { return errors.Is(err, syscall.ECONNREFUSED) }

// echoer pingue sans droits particuliers (les sockets ICMP « datagramme » de Linux et de macOS), sinon en brut si le
// programme en a le droit. Une socket par famille ; une réponse se reconnaît à son numéro et à notre marque.
type echoer struct {
	v4, v6  *family
	mark    []byte
	seq     atomic.Uint32
	mu      sync.Mutex
	waiting map[int]chan struct{}
}

type family struct {
	conn  *icmp.PacketConn
	raw   bool
	proto int
	ask   icmp.Type
	reply icmp.Type
}

func newEchoer() *echoer {
	e := &echoer{mark: make([]byte, 16), waiting: map[int]chan struct{}{}}
	_, _ = rand.Read(e.mark)
	e.v4 = e.listen("udp4", "ip4:icmp", "0.0.0.0", 1, ipv4.ICMPTypeEcho, ipv4.ICMPTypeEchoReply)
	e.v6 = e.listen("udp6", "ip6:ipv6-icmp", "::", 58, ipv6.ICMPTypeEchoRequest, ipv6.ICMPTypeEchoReply)
	return e
}

func (e *echoer) listen(plain, raw, on string, proto int, ask, reply icmp.Type) *family {
	f := &family{proto: proto, ask: ask, reply: reply}
	var err error
	if f.conn, err = icmp.ListenPacket(plain, on); err != nil {
		if f.conn, err = icmp.ListenPacket(raw, on); err != nil {
			return nil
		}
		f.raw = true
	}
	go e.read(f)
	return f
}

func (e *echoer) read(f *family) {
	buf := make([]byte, 1500)
	for {
		n, _, err := f.conn.ReadFrom(buf)
		if errors.Is(err, net.ErrClosed) {
			return
		}
		if err != nil {
			time.Sleep(10 * time.Millisecond)
			continue
		}
		m, err := icmp.ParseMessage(f.proto, buf[:n])
		if err != nil || m.Type != f.reply {
			continue
		}
		body, ok := m.Body.(*icmp.Echo)
		if !ok || !bytes.Equal(body.Data, e.mark) {
			continue
		}
		e.mu.Lock()
		if done := e.waiting[body.Seq]; done != nil {
			close(done)
			delete(e.waiting, body.Seq)
		}
		e.mu.Unlock()
	}
}

func (e *echoer) echo(ctx context.Context, ip netip.Addr, timeout time.Duration) (time.Duration, error) {
	f := e.v4
	if !ip.Is4() {
		f = e.v6
	}
	if f == nil {
		return 0, errNoEcho
	}
	seq := int(e.seq.Add(1) & 0xffff)
	raw, err := (&icmp.Message{Type: f.ask, Body: &icmp.Echo{ID: os.Getpid() & 0xffff, Seq: seq, Data: e.mark}}).
		Marshal(nil)
	if err != nil {
		return 0, err
	}
	done := make(chan struct{})
	e.mu.Lock()
	e.waiting[seq] = done
	e.mu.Unlock()
	defer func() {
		e.mu.Lock()
		if e.waiting[seq] == done {
			delete(e.waiting, seq)
		}
		e.mu.Unlock()
	}()
	var to net.Addr = &net.UDPAddr{IP: ip.AsSlice(), Zone: ip.Zone()}
	if f.raw {
		to = &net.IPAddr{IP: ip.AsSlice(), Zone: ip.Zone()}
	}
	began := time.Now()
	if _, err := f.conn.WriteTo(raw, to); err != nil {
		return 0, err
	}
	timer := time.NewTimer(timeout)
	defer timer.Stop()
	select {
	case <-done:
		return time.Since(began), nil
	case <-timer.C:
		return 0, os.ErrDeadlineExceeded
	case <-ctx.Done():
		return 0, ctx.Err()
	}
}

func (e *echoer) close() {
	for _, f := range []*family{e.v4, e.v6} {
		if f != nil {
			_ = f.conn.Close()
		}
	}
}
