package main

import (
	"context"
	"errors"
	"net"
	"net/netip"
	"slices"
	"strconv"
	"strings"
	"sync"
	"time"
)

const (
	jobTimeout   = 5 * time.Minute
	addressesMax = 1024 // au plus tant d'adresses par demande : le serveur borne déjà, on ne le croit pas sur parole
	portsMax     = 1024
	pingsMax     = 10
	echoTimeout  = time.Second
	knockTimeout = 900 * time.Millisecond
	bannerWait   = 700 * time.Millisecond
	bannerMax    = 200
	hostsAtOnce  = 96
	knocksAtOnce = 384
	// le noyau attend cinq secondes avant de redemander une adresse matérielle déjà connue, puis la demande trois fois
	neighbourWait = 10 * time.Second
	neighbourPace = 250 * time.Millisecond
)

// presence : ce que prouve l'adresse matérielle d'une machine, du moins sûr au plus sûr.
type presence int

const (
	unproven presence = iota // inconnue, ou apprise plus tôt : la machine a pu partir depuis
	asking                   // connue, et le système la redemande en ce moment
	proven                   // la machine vient de la donner
)

// knocks : les ports où frapper pour savoir si une machine qui ne répond pas au ping est là ; un refus suffit.
var knocks = []int{80, 443, 22, 445, 53, 3389}

var errNoEcho = errors.New("pas d'ICMP ici") // le système ne laisse pas pinger : on frappe à une porte à la place

type pingResult struct {
	Type     string  `json:"type"`
	ID       uint32  `json:"id"`
	Host     string  `json:"host"`
	Address  string  `json:"address,omitempty"`
	Sent     int     `json:"sent"`
	Received int     `json:"received"`
	Min      float64 `json:"min_ms"`
	Avg      float64 `json:"avg_ms"`
	Max      float64 `json:"max_ms"`
	Method   string  `json:"method,omitempty"`
	Why      string  `json:"why,omitempty"`
}

type portResult struct {
	Port   int    `json:"port"`
	Banner string `json:"banner,omitempty"`
}

type hostResult struct {
	Type    string       `json:"type"`
	ID      uint32       `json:"id"`
	Address string       `json:"address"`
	Name    string       `json:"name,omitempty"`
	Mac     string       `json:"mac,omitempty"`
	Ms      float64      `json:"ms"`
	Method  string       `json:"method"`
	Ports   []portResult `json:"ports"`
}

type prober struct {
	echo  *echoer
	knock chan struct{}
}

func newProber() *prober {
	return &prober{echo: newEchoer(), knock: make(chan struct{}, knocksAtOnce)}
}

func (p *prober) close() { p.echo.close() }

func ms(d time.Duration) float64 { return float64(d.Microseconds()) / 1000 }

// dial frappe à un port : ouvert (la connexion), refusé (la machine est là), ou rien.
func (p *prober) dial(ctx context.Context, ip netip.Addr, port int) (conn net.Conn, there bool, took time.Duration) {
	select {
	case p.knock <- struct{}{}:
	case <-ctx.Done():
		return nil, false, 0
	}
	defer func() { <-p.knock }()
	dialer := net.Dialer{Timeout: knockTimeout}
	began := time.Now()
	conn, err := dialer.DialContext(ctx, "tcp", net.JoinHostPort(ip.String(), strconv.Itoa(port)))
	took = time.Since(began)
	return conn, err == nil || refusedByHost(err), took
}

// alive : la machine est-elle là ? Le ping d'abord ; sinon une réponse, même un refus, à l'un des ports courants.
func (p *prober) alive(ctx context.Context, ip netip.Addr, tries int) (time.Duration, string, bool) {
	for range tries {
		took, err := p.echo.echo(ctx, ip, echoTimeout)
		if err == nil {
			return took, "icmp", true
		}
		if errors.Is(err, errNoEcho) || ctx.Err() != nil {
			break
		}
	}
	return p.door(ctx, ip)
}

func (p *prober) door(ctx context.Context, ip netip.Addr) (time.Duration, string, bool) {
	type answer struct {
		port int
		took time.Duration
	}
	ctx, cancel := context.WithCancel(ctx)
	defer cancel()
	found := make(chan answer, len(knocks))
	var wg sync.WaitGroup
	for _, port := range knocks {
		wg.Go(func() {
			conn, there, took := p.dial(ctx, ip, port)
			if conn != nil {
				_ = conn.Close()
			}
			if there {
				found <- answer{port, took}
			}
		})
	}
	go func() { wg.Wait(); close(found) }()
	if a, ok := <-found; ok {
		return a.took, "tcp:" + strconv.Itoa(a.port), true
	}
	return 0, "", false
}

func resolve(ctx context.Context, host string) (netip.Addr, error) {
	if ip, err := netip.ParseAddr(host); err == nil {
		return ip.Unmap(), nil
	}
	ctx, cancel := context.WithTimeout(ctx, 5*time.Second)
	defer cancel()
	found, err := net.DefaultResolver.LookupNetIP(ctx, "ip", host)
	if err != nil || len(found) == 0 {
		return netip.Addr{}, errors.New("unknown_host")
	}
	for _, ip := range found { // l'IPv4 d'abord : c'est elle qu'on lit sur un réseau local
		if ip.Unmap().Is4() {
			return ip.Unmap(), nil
		}
	}
	return found[0], nil
}

// ping mesure chaque hôte : combien de réponses, en combien de temps. Rend le nombre d'hôtes essayés.
func (p *prober) ping(ctx context.Context, hosts []string, count int, emit func(pingResult)) int {
	hosts = hosts[:min(len(hosts), addressesMax)]
	count = max(1, min(count, pingsMax))
	each(ctx, hosts, func(host string) {
		out := pingResult{Type: "ping", Host: host, Sent: count}
		ip, err := resolve(ctx, host)
		if err != nil {
			out.Why = "unknown_host"
			emit(out)
			return
		}
		out.Address = ip.String()
		var sum time.Duration
		var low, high time.Duration
		for i := range count {
			took, method, ok := p.once(ctx, ip, out.Method)
			if ok {
				out.Method = method
				out.Received++
				sum += took
				if low == 0 || took < low {
					low = took
				}
				high = max(high, took)
			}
			if i < count-1 && !pause(ctx, 250*time.Millisecond) {
				break
			}
		}
		if out.Received > 0 {
			out.Min, out.Avg, out.Max = ms(low), ms(sum/time.Duration(out.Received)), ms(high)
		}
		emit(out)
	})
	return len(hosts)
}

// once : une mesure ; la façon qui a répondu la première fois sert pour les suivantes.
func (p *prober) once(ctx context.Context, ip netip.Addr, method string) (time.Duration, string, bool) {
	if port, ok := strings.CutPrefix(method, "tcp:"); ok {
		n, _ := strconv.Atoi(port)
		conn, there, took := p.dial(ctx, ip, n)
		if conn != nil {
			_ = conn.Close()
		}
		return took, method, there
	}
	if method == "icmp" {
		took, err := p.echo.echo(ctx, ip, echoTimeout)
		return took, method, err == nil
	}
	return p.alive(ctx, ip, 1)
}

func pause(ctx context.Context, d time.Duration) bool {
	select {
	case <-ctx.Done():
		return false
	case <-time.After(d):
		return true
	}
}

// each : le même travail sur chaque hôte, au plus hostsAtOnce à la fois.
func each[T any](ctx context.Context, items []T, work func(T)) {
	slots := make(chan struct{}, hostsAtOnce)
	var wg sync.WaitGroup
	for _, item := range items {
		select {
		case slots <- struct{}{}:
		case <-ctx.Done():
			wg.Wait()
			return
		}
		wg.Go(func() {
			defer func() { <-slots }()
			work(item)
		})
	}
	wg.Wait()
}

// expand : les adresses que nomment ces cibles (une adresse, un réseau, un nom), sans doublon et bornées.
func expand(ctx context.Context, targets []string) []netip.Addr {
	out := []netip.Addr{}
	seen := map[netip.Addr]bool{}
	add := func(ip netip.Addr) {
		if !seen[ip] && len(out) < addressesMax {
			seen[ip] = true
			out = append(out, ip)
		}
	}
	for _, target := range targets {
		prefix, err := netip.ParsePrefix(target)
		if err != nil {
			if ip, err := resolve(ctx, target); err == nil {
				add(ip)
			}
			continue
		}
		prefix = prefix.Masked()
		// l'adresse du réseau et celle de diffusion ne sont à personne
		edges := prefix.Addr().Is4() && prefix.Bits() < 31
		for ip := prefix.Addr(); prefix.Contains(ip) && len(out) < addressesMax; ip = ip.Next() {
			last := !ip.Next().IsValid() || !prefix.Contains(ip.Next())
			if edges && (ip == prefix.Addr() || last) {
				continue
			}
			add(ip)
		}
	}
	return out
}

// settled attend que le système ait fini de redemander l'adresse matérielle d'une machine : celle qu'il connaissait déjà
// ne prouve rien tant qu'elle n'est pas redonnée.
func settled(ctx context.Context, look func() (string, presence)) (string, presence) {
	end := time.Now().Add(neighbourWait)
	for {
		mac, is := look()
		if is != asking || time.Now().After(end) || !pause(ctx, neighbourPace) {
			return mac, is
		}
	}
}

// scan cherche les machines présentes, puis leurs ports ouverts. Rend le nombre d'adresses essayées.
func (p *prober) scan(ctx context.Context, targets []string, ports []int, emit func(hostResult)) int {
	ips := expand(ctx, targets)
	ports = slices.DeleteFunc(slices.Clone(ports), func(n int) bool { return n < 1 || n > 65535 })
	ports = ports[:min(len(ports), portsMax)]
	each(ctx, ips, func(ip netip.Addr) {
		took, method, ok := p.alive(ctx, ip, 2)
		mac, is := neighbour(ip)
		if !ok && is == asking {
			mac, is = settled(ctx, func() (string, presence) { return neighbour(ip) })
		}
		if !ok && is == proven { // muette, mais elle vient de donner son adresse matérielle : elle est là
			method, ok = "arp", true
		}
		single := len(ips) == 1 // une machine nommée exprès : ses ports se regardent même si elle se tait
		if !ok && !single {
			return
		}
		open := p.ports(ctx, ip, ports)
		if !ok && len(open) == 0 {
			return
		}
		if !ok {
			method = "tcp:" + strconv.Itoa(open[0].Port)
		}
		emit(hostResult{Type: "host", Address: ip.String(), Name: nameOf(ctx, ip), Mac: mac, Ms: ms(took),
			Method: method, Ports: open})
	})
	return len(ips)
}

func (p *prober) ports(ctx context.Context, ip netip.Addr, ports []int) []portResult {
	out := []portResult{}
	var mu sync.Mutex
	each(ctx, ports, func(port int) {
		conn, _, _ := p.dial(ctx, ip, port)
		if conn == nil {
			return
		}
		defer conn.Close()
		found := portResult{port, banner(conn)}
		mu.Lock()
		out = append(out, found)
		mu.Unlock()
	})
	slices.SortFunc(out, func(a, b portResult) int { return a.Port - b.Port })
	return out
}

// banner : ce qu'un service dit de lui-même en premier (SSH, FTP, SMTP…). On n'envoie rien.
func banner(conn net.Conn) string {
	_ = conn.SetReadDeadline(time.Now().Add(bannerWait))
	raw := make([]byte, 512)
	n, _ := conn.Read(raw)
	line, _, _ := strings.Cut(strings.TrimLeft(string(raw[:n]), "\r\n"), "\n")
	return clean(strings.ToValidUTF8(line, ""), bannerMax)
}

func nameOf(ctx context.Context, ip netip.Addr) string {
	ctx, cancel := context.WithTimeout(ctx, 1500*time.Millisecond)
	defer cancel()
	names, err := net.DefaultResolver.LookupAddr(ctx, ip.String())
	if err != nil || len(names) == 0 {
		return ""
	}
	return clean(strings.TrimSuffix(names[0], "."), 253)
}
