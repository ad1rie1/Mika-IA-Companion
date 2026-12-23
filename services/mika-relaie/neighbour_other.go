//go:build !linux

package main

import "net/netip"

func neighbour(netip.Addr) string { return "" }
