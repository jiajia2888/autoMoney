package appupdate

import (
	"crypto/ed25519"
	"encoding/base64"
)

// ReleasePublicKey verifies installers. The private half lives only on the
// release machine in .local/release/signing.key (never committed).
const releasePublicKey = "gOuH0FN5aqhE5I5zdIj3sL+HKEbT71wr6+KOK8tK8Bs="

func ReleasePublicKey() ed25519.PublicKey {
	b, _ := base64.StdEncoding.DecodeString(releasePublicKey)
	return ed25519.PublicKey(b)
}
