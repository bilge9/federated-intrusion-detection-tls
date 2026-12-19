#!/usr/bin/env bash
# SuperLink portundaki trafiği loopback (lo) arayüzünden yakalar. Ctrl+C ile durdurulur.
#   ./calistir/yakala.sh e2_sifresiz
# Yalnızca kendi laboratuvar trafiğimizi (127.0.0.1:9092) yakalıyoruz.
set -euo pipefail
source "$(dirname "$0")/ortam.sh"
AD="${1:?Kullanım: yakala.sh <dosya-adi>}"
mkdir -p "$PROJE/sonuclar/pcap"
CIKTI="$PROJE/sonuclar/pcap/$AD.pcapng"
echo ">> Yakalanıyor: lo, tcp port $SUPERLINK_PORT -> $CIKTI  (durdurmak için Ctrl+C)"
exec tshark -i lo -f "tcp port $SUPERLINK_PORT" -w "$CIKTI"
