#!/usr/bin/env bash
# Bir istemciyi (SuperNode) başlatır. Her istemci ayrı bir süreçtir.
#   ./calistir/supernode.sh <istemci-no 1..4> sifresiz|tls [zehir-orani]
# TLS modunda istemci sunucu sertifikasını YALNIZCA sertifikalar/ca.crt ile doğrular ve
# her isteği kendi özel anahtarıyla (anahtarlar/istemci<no>) imzalar.
set -euo pipefail
source "$(dirname "$0")/ortam.sh"
NO="${1:?Kullanım: supernode.sh <1..4> sifresiz|tls [zehir-orani]}"
MOD="${2:?mod eksik}"
ZEHIR="${3:-0}"

export FLWR_HOME="$FLWR_DIZINI/supernode$NO"
mkdir -p "$FLWR_HOME"

case "$MOD" in
  sifresiz) GUVENLIK=(--insecure) ;;
  tls)      GUVENLIK=(--root-certificates "$KOK_CA"
                      --auth-supernode-private-key "$ANAHTAR_DIZINI/istemci$NO") ;;
  *) echo "Bilinmeyen mod: $MOD"; exit 1 ;;
esac

# İstemcinin kimliği ve yerel verisinin yeri istemcinin kendi ayarıdır (sunucudan gelmez).
NODE_CFG="istemci-no=$NO veri-klasoru=\"$PROJE/istemci_verileri\" yapilandirma=\"$VERI_KOKU/ortak_yapilandirma.json\" zehir-orani=$ZEHIR"

echo ">> SuperNode $NO -> $SUPERLINK_ADRES:$SUPERLINK_PORT ($MOD, zehir=%$ZEHIR)"
exec flower-supernode "${GUVENLIK[@]}" \
  --superlink "$SUPERLINK_ADRES:$SUPERLINK_PORT" \
  --port $((SUPERNODE_PORT_TABANI + NO)) \
  --node-config "$NODE_CFG"
