#!/bin/bash
set -euo pipefail

# Phase 4 TLS: Generate internal CA + service certificates.
# Run once on the host. Certs go into ./certs/ (gitignored).
#
# Usage: ./scripts/tls/generate-ca.sh
#
# Enables TLS between: callers → LLMGuard → Bifrost
# All certs are self-signed by the arish-v5 internal CA.

CA_DIR="$(cd "$(dirname "$0")/../../certs" && pwd)"
mkdir -p "$CA_DIR"

# --- Internal CA ---
if [ ! -f "$CA_DIR/ca.pem" ]; then
    openssl req -x509 -newkey rsa:4096 -days 3650 -nodes \
        -keyout "$CA_DIR/ca-key.pem" \
        -out "$CA_DIR/ca.pem" \
        -subj "/CN=arish-v5-internal-ca"
    echo "CA generated"
else
    echo "CA exists, skipping"
fi

# --- Service certs ---
generate_cert() {
    local NAME=$1
    local CN=$2
    if [ -f "$CA_DIR/${NAME}.crt" ]; then
        echo "${NAME} cert exists, skipping"
        return
    fi
    openssl req -newkey rsa:2048 -nodes \
        -keyout "$CA_DIR/${NAME}-key.pem" \
        -out "$CA_DIR/${NAME}.csr" \
        -subj "/CN=${CN}"
    openssl x509 -req -days 365 \
        -in "$CA_DIR/${NAME}.csr" \
        -CA "$CA_DIR/ca.pem" \
        -CAkey "$CA_DIR/ca-key.pem" \
        -CAcreateserial \
        -out "$CA_DIR/${NAME}.crt"
    rm "$CA_DIR/${NAME}.csr"
    echo "${NAME} cert generated (CN=${CN})"
}

generate_cert "arish-bifrost" "arish-bifrost"
generate_cert "arish-llmguard" "arish-llmguard"

echo "Certificates ready in ${CA_DIR}/"
echo "To enable TLS, uncomment the TLS config stubs in docker-compose.yml"
