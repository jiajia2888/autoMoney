package wechat

import (
	"context"
	"encoding/binary"
	"io"
	"net"
	"net/http"
	"net/http/httptest"
	"net/url"
	"testing"
	"time"

	"golang.org/x/net/dns/dnsmessage"
)

func TestConfiguredDNSUsesTCPWhenUDPDropsPackets(t *testing.T) {
	tcp, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	defer tcp.Close()
	udp, err := net.ListenPacket("udp", tcp.Addr().String())
	if err != nil {
		t.Fatal(err)
	}
	defer udp.Close()
	go func() {
		buf := make([]byte, 2048)
		for {
			if _, _, e := udp.ReadFrom(buf); e != nil {
				return
			}
		}
	}()
	go func() {
		for {
			conn, e := tcp.Accept()
			if e != nil {
				return
			}
			go func() {
				defer conn.Close()
				conn.SetDeadline(time.Now().Add(2 * time.Second))
				var size [2]byte
				if _, e := io.ReadFull(conn, size[:]); e != nil {
					return
				}
				raw := make([]byte, binary.BigEndian.Uint16(size[:]))
				if _, e := io.ReadFull(conn, raw); e != nil {
					return
				}
				var m dnsmessage.Message
				if m.Unpack(raw) != nil || len(m.Questions) != 1 {
					return
				}
				m.Header.Response = true
				m.Header.RecursionAvailable = true
				m.Header.Authoritative = true
				if m.Questions[0].Type == dnsmessage.TypeA {
					m.Answers = []dnsmessage.Resource{{Header: dnsmessage.ResourceHeader{Name: m.Questions[0].Name, Type: dnsmessage.TypeA, Class: dnsmessage.ClassINET, TTL: 60}, Body: &dnsmessage.AResource{A: [4]byte{127, 0, 0, 1}}}}
				}
				raw, e = m.Pack()
				if e != nil {
					return
				}
				binary.BigEndian.PutUint16(size[:], uint16(len(raw)))
				conn.Write(append(size[:], raw...))
			}()
		}
	}()
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) { w.Write([]byte(`{"data":{"token":"qr-after-dns"}}`)) }))
	defer server.Close()
	u, _ := url.Parse(server.URL)
	c := clientWithDNS(tcp.Addr().String())
	c.base = "http://wechat-dns.test:" + u.Port()
	ctx, cancel := context.WithTimeout(context.Background(), 4*time.Second)
	defer cancel()
	data, err := c.post(ctx, "auth/auth_login_token", loginPage, map[string]any{})
	if err != nil || data["token"] != "qr-after-dns" {
		t.Fatalf("UDP loss must not prevent QR retrieval: %v", err)
	}
}
