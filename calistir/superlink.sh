#!/usr/bin/env bash
# Koordinatör sunucuyu (SuperLink) başlatır.
#   ./calistir/superlink.sh sifresiz          -> E2 (yalnızca izole yerel test)
#   ./calistir/superlink.sh tls               -> E3-E6 (gerçek CA imzalı sertifika)
#   ./calistir/superlink.sh tls sahte         -> NEGATİF TEST: güvenilmeyen CA imzalı sertifika
#   ./calistir/superlink.sh tls yanlis-ad     -> NEGATİF TEST: ad (SAN) uyuşmayan sertifika
#
# TLS modunda istemci kimlik doğrulaması (--enable-supernode-auth) AÇIKTIR: yalnızca
# `kayit.sh` ile kaydedilmiş açık anahtarlara sahip istemciler kabul edilir. Kayıtlar
# kalıcı veritabanında tutulur (varsayılan .flwr/superlink/durum.db, SUPERLINK_DB ile değişir).
# KIMLIK_DOGRULAMA=kapali yalnızca tls_testleri.sh içindir (TLS katmanını tek başına sınamak için).
set -euo pipefail
source "$(dirname "$0")/ortam.sh"
MOD="${1:?Kullanım: superlink.sh sifresiz|tls [sunucu|sahte|yanlis-ad]}"
KIMLIK="${2:-sunucu}"

export FLWR_HOME="$FLWR_DIZINI/superlink"
mkdir -p "$FLWR_HOME"

case "$MOD" in
  sifresiz) GUVENLIK=(--insecure) ;;
  tls)
    case "$KIMLIK" in
      sunucu)    CRT="$SERTIFIKA_DIZINI/sunucu.crt"; KEY="$SERTIFIKA_DIZINI/sunucu.key"; CA="$KOK_CA" ;;
      sahte)     CRT="$SERTIFIKA_DIZINI/test/sahte.crt"; KEY="$SERTIFIKA_DIZINI/test/sahte.key"
                 CA="$SERTIFIKA_DIZINI/test/sahte_ca.crt" ;;
      yanlis-ad) CRT="$SERTIFIKA_DIZINI/test/yanlis-ad.crt"; KEY="$SERTIFIKA_DIZINI/test/yanlis-ad.key"; CA="$KOK_CA" ;;
      *) echo "Bilinmeyen sertifika: $KIMLIK"; exit 1 ;;
    esac
    # --ssl-ca-certfile: SuperLink'in kendi ServerApp alt sürecinin sunucuyu doğrulaması için
    GUVENLIK=(--ssl-certfile "$CRT" --ssl-keyfile "$KEY" --ssl-ca-certfile "$CA")
    if [[ "${KIMLIK_DOGRULAMA:-acik}" != "kapali" ]]; then
      GUVENLIK+=(--enable-supernode-auth --database "${SUPERLINK_DB:-$FLWR_HOME/durum.db}")
    fi ;;
  *) echo "Bilinmeyen mod: $MOD"; exit 1 ;;
esac

echo ">> SuperLink: $SUPERLINK_ADRES:$SUPERLINK_PORT ($MOD${CRT:+, sertifika: $(basename "$CRT")}, kimlik doğrulama: ${KIMLIK_DOGRULAMA:-acik})"
exec flower-superlink "${GUVENLIK[@]}" \
  --host "$SUPERLINK_ADRES" --port "$SUPERLINK_PORT" \
  --disable-runtime-dependency-installation
