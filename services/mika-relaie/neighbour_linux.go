package main

import (
	"net/netip"
	"os"
	"strings"
)

// neighbour : l'adresse matérielle qu'une machine du même réseau vient de donner (la table ARP), vide sinon.
func neighbour(ip netip.Addr) string {
	raw, err := os.ReadFile("/proc/net/arp")
	if err != nil {
		return ""
	}
	for _, line := range strings.Split(string(raw), "\n") {
		f := strings.Fields(line)
		// adresse, sorte, drapeaux (0x2 : complète), adresse matérielle, masque, interface
		if len(f) >= 4 && f[0] == ip.String() && f[2] != "0x0" && f[3] != "00:00:00:00:00:00" {
			return f[3]
		}
	}
	return ""
}
