package main

import (
	"encoding/binary"
	"net"
	"net/netip"
	"syscall"
)

// Ce que le noyau sait d'un voisin (linux/neighbour.h, linux/rtnetlink.h).
const (
	nudReachable = 0x02
	nudDelay     = 0x08
	nudProbe     = 0x10
	ndaDst       = 1
	ndaLladdr    = 2
	ndmsgSize    = 12
)

// neighbour : l'adresse matérielle que le noyau connaît à une machine du même réseau (vide : aucune), et ce qu'elle
// prouve. /proc/net/arp ne suffit pas : une adresse apprise il y a des heures y a l'air aussi bonne qu'une neuve.
func neighbour(ip netip.Addr) (string, presence) {
	if !ip.Is4() {
		return "", unproven
	}
	raw, err := syscall.NetlinkRIB(syscall.RTM_GETNEIGH, syscall.AF_INET)
	if err != nil {
		return "", unproven
	}
	return neighbourIn(raw, ip)
}

// neighbourIn lit la réponse du noyau. La même adresse peut être connue par deux interfaces : la mieux prouvée gagne.
func neighbourIn(raw []byte, ip netip.Addr) (mac string, is presence) {
	messages, err := syscall.ParseNetlinkMessage(raw)
	if err != nil {
		return "", unproven
	}
	for _, m := range messages {
		if m.Header.Type != syscall.RTM_NEWNEIGH || len(m.Data) < ndmsgSize {
			continue
		}
		dst, link := netip.Addr{}, net.HardwareAddr(nil)
		for at := m.Data[ndmsgSize:]; len(at) >= syscall.SizeofRtAttr; {
			size := int(binary.NativeEndian.Uint16(at))
			if size < syscall.SizeofRtAttr || size > len(at) {
				break
			}
			switch value := at[syscall.SizeofRtAttr:size]; binary.NativeEndian.Uint16(at[2:]) {
			case ndaDst:
				dst, _ = netip.AddrFromSlice(value)
			case ndaLladdr:
				link = net.HardwareAddr(value)
			}
			at = at[min((size+3)&^3, len(at)):]
		}
		if dst != ip || !given(link) {
			continue
		}
		now := unproven
		switch state := binary.NativeEndian.Uint16(m.Data[8:]); {
		case state&nudReachable != 0:
			now = proven
		case state&(nudDelay|nudProbe) != 0:
			now = asking
		}
		if mac == "" || now > is {
			mac, is = link.String(), now
		}
	}
	return mac, is
}

func given(link net.HardwareAddr) bool {
	for _, b := range link {
		if b != 0 {
			return true
		}
	}
	return false
}
