// Command release signs a Windows installer and writes latest.json for the updater.
//
//	go run ./tools/release -key ../.local/release/signing.key -installer dist/autoMoney-Setup-0.1.0.exe -version 0.1.0 -notes "..." -out dist/latest.json
package main

import (
	"crypto/ed25519"
	"crypto/sha256"
	"encoding/base64"
	"encoding/hex"
	"encoding/json"
	"flag"
	"io"
	"log"
	"os"
	"path/filepath"
	"strings"

	"automoney/service/appupdate"
)

func main() {
	keyPath := flag.String("key", "", "base64 ed25519 private key file")
	installer := flag.String("installer", "", "setup exe")
	version := flag.String("version", "", "x.y.z")
	notes := flag.String("notes", "", "release notes")
	out := flag.String("out", "latest.json", "manifest path")
	flag.Parse()
	raw, err := os.ReadFile(*keyPath)
	if err != nil {
		log.Fatal(err)
	}
	k, err := base64.StdEncoding.DecodeString(strings.TrimSpace(string(raw)))
	if err != nil || len(k) != ed25519.PrivateKeySize {
		log.Fatal("invalid key")
	}
	priv := ed25519.PrivateKey(k)
	if !priv.Public().(ed25519.PublicKey).Equal(appupdate.ReleasePublicKey()) {
		log.Fatal("key does not match the public key compiled into the app")
	}
	f, err := os.Open(*installer)
	if err != nil {
		log.Fatal(err)
	}
	h := sha256.New()
	n, err := io.Copy(h, f)
	f.Close()
	if err != nil {
		log.Fatal(err)
	}
	sha := hex.EncodeToString(h.Sum(nil))
	m := appupdate.Manifest{Version: *version, Notes: *notes, URL: filepath.Base(*installer), SHA256: sha, Size: n,
		Signature: base64.StdEncoding.EncodeToString(ed25519.Sign(priv, appupdate.SignedMessage(*version, sha)))}
	b, _ := json.MarshalIndent(m, "", "  ")
	if err = os.WriteFile(*out, b, 0644); err != nil {
		log.Fatal(err)
	}
	log.Printf("signed %s %s (%d bytes)", *version, sha, n)
}
