package main

import (
	"context"
	"encoding/binary"
	"errors"
	"net/netip"
	"os"
	"time"
	"unsafe"

	"golang.org/x/sys/windows"
)

func refusedByHost(err error) bool { return errors.Is(err, windows.WSAECONNREFUSED) }

// Windows pingue par iphlpapi, sans droits d'administrateur (IPv4 ; en IPv6, on frappe à une porte).
var (
	iphlpapi   = windows.NewLazySystemDLL("iphlpapi.dll")
	icmpCreate = iphlpapi.NewProc("IcmpCreateFile")
	icmpClose  = iphlpapi.NewProc("IcmpCloseHandle")
	icmpSend   = iphlpapi.NewProc("IcmpSendEcho")
)

type echoer struct{}

func newEchoer() *echoer { return &echoer{} }

func (e *echoer) close() {}

func (e *echoer) echo(ctx context.Context, ip netip.Addr, timeout time.Duration) (time.Duration, error) {
	if !ip.Is4() || icmpSend.Find() != nil || icmpCreate.Find() != nil {
		return 0, errNoEcho
	}
	if ctx.Err() != nil {
		return 0, ctx.Err()
	}
	handle, _, _ := icmpCreate.Call()
	if windows.Handle(handle) == windows.InvalidHandle {
		return 0, errNoEcho
	}
	defer icmpClose.Call(handle)
	raw := ip.As4()
	address := binary.LittleEndian.Uint32(raw[:])
	data := []byte("mika-relaie")
	reply := make([]byte, 256) // ICMP_ECHO_REPLY : l'adresse, l'état, puis le reste, dont on n'a pas besoin
	began := time.Now()
	got, _, _ := icmpSend.Call(handle, uintptr(address), uintptr(unsafe.Pointer(&data[0])), uintptr(len(data)), 0,
		uintptr(unsafe.Pointer(&reply[0])), uintptr(len(reply)), uintptr(timeout.Milliseconds()))
	took := time.Since(began)
	if got == 0 || binary.LittleEndian.Uint32(reply[4:]) != 0 || binary.LittleEndian.Uint32(reply) != address {
		return 0, os.ErrDeadlineExceeded // rien, ou un routeur qui dit la machine injoignable
	}
	return took, nil
}
