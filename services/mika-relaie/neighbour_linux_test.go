package main

import (
	"encoding/binary"
	"net"
	"net/netip"
	"syscall"
	"testing"
)

// heard fabrique ce que le noyau répond d'un voisin.
func heard(state uint16, ip string, mac net.HardwareAddr) []byte {
	attr := func(kind uint16, value []byte) []byte {
		out := binary.NativeEndian.AppendUint16(nil, uint16(syscall.SizeofRtAttr+len(value)))
		out = append(binary.NativeEndian.AppendUint16(out, kind), value...)
		for len(out)%4 != 0 {
			out = append(out, 0)
		}
		return out
	}
	body := make([]byte, ndmsgSize)
	body[0] = syscall.AF_INET
	binary.NativeEndian.PutUint16(body[8:], state)
	body = append(body, attr(ndaDst, netip.MustParseAddr(ip).AsSlice())...)
	if mac != nil {
		body = append(body, attr(ndaLladdr, mac)...)
	}
	head := binary.NativeEndian.AppendUint32(nil, uint32(syscall.NLMSG_HDRLEN+len(body)))
	head = binary.NativeEndian.AppendUint16(head, syscall.RTM_NEWNEIGH)
	return append(append(head, make([]byte, syscall.NLMSG_HDRLEN-len(head))...), body...)
}

// Une adresse matérielle apprise plus tôt, ou écrite à la main, ne prouve pas que la machine est là.
func TestOnlyAFreshHardwareAddressProvesAMachineIsThere(t *testing.T) {
	mac := net.HardwareAddr{2, 0, 0, 0, 0, 0x44}
	ip := netip.MustParseAddr("10.9.0.4")
	for _, c := range []struct {
		name  string
		state uint16
		mac   net.HardwareAddr
		want  presence
		shown string
	}{
		{"elle vient de répondre", 0x02, mac, proven, mac.String()},
		{"apprise plus tôt", 0x04, mac, unproven, mac.String()},
		{"le noyau va la redemander", 0x08, mac, asking, mac.String()},
		{"le noyau la redemande", 0x10, mac, asking, mac.String()},
		{"personne n'a répondu", 0x20, nil, unproven, ""},
		{"écrite à la main", 0x80, mac, unproven, mac.String()},
		{"vide", 0x02, make(net.HardwareAddr, 6), unproven, ""},
	} {
		raw := append(heard(0x02, "10.9.0.5", net.HardwareAddr{2, 0, 0, 0, 0, 0x55}), heard(c.state, ip.String(), c.mac)...)
		if got, is := neighbourIn(raw, ip); got != c.shown || is != c.want {
			t.Errorf("%s : %q, %d", c.name, got, is)
		}
	}
	twice := append(heard(0x02, ip.String(), mac), heard(0x04, ip.String(), net.HardwareAddr{2, 0, 0, 0, 0, 1})...)
	if got, is := neighbourIn(twice, ip); got != mac.String() || is != proven {
		t.Errorf("deux interfaces : la mieux prouvée gagne : %q, %d", got, is)
	}
	if got, is := neighbourIn([]byte{1, 2, 3}, ip); got != "" || is != unproven {
		t.Errorf("une réponse illisible : %q, %d", got, is)
	}
}
