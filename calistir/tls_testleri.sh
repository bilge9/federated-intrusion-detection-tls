#!/usr/bin/env bash
# Aşama C — TLS sertifika testleri. Her test için SuperLink'i ilgili sertifikayla başlatır,
# bir istemciyi (SuperNode) bağlamayı dener, sonucu sonuclar/tls_testleri/ altına yazar.
#
#   P1  Doğru CA imzalı sertifika, istemci ca.crt ile doğrular   -> KABUL beklenir
#   N1  Sunucu GÜVENİLMEYEN (sahte) CA imzalı sertifika sunuyor   -> RED beklenir
#   N2  Sunucu sertifikası gerçek CA imzalı ama adı uyuşmuyor     -> RED beklenir
#   N3  İstemci yalnızca sistem kök sertifikalarına güveniyor      -> RED beklenir
#       (lab CA'mız sistem deposunda yok)
#   N4  İstemci şifresiz (HTTP) bağlanmaya çalışıyor, sunucu TLS   -> RED beklenir
#
# Sertifika doğrulaması HİÇBİR testte kapatılmaz. Kullanım: ./calistir/tls_testleri.sh
set -uo pipefail
source "$(dirname "$0")/ortam.sh"
# Bu betik yalnızca TLS katmanını sınar; istemci kimlik doğrulaması kimlik_testleri.sh'de.
export KIMLIK_DOGRULAMA=kapali
CIKTI="$PROJE/sonuclar/tls_testleri"
mkdir -p "$CIKTI"
OZET="$CIKTI/ozet.txt"
: > "$OZET"

superlink_baslat() {  # $1 = sertifika kimliği (sunucu|sahte|yanlis-ad), $2 = günlük dosyası
  "$PROJE/calistir/superlink.sh" tls "$1" > "$2" 2>&1 &
  SL_PID=$!
  for _ in $(seq 30); do grep -q "Uvicorn running" "$2" && return 0; sleep 0.5; done
  echo "SuperLink başlamadı"; cat "$2"; exit 1
}

superlink_durdur() { kill "$SL_PID" 2>/dev/null; wait "$SL_PID" 2>/dev/null; sleep 1; }

istemci_dene() {  # $@ = flower-supernode güvenlik argümanları; çıktı: istemci günlüğü
  FLWR_HOME="$FLWR_DIZINI/test_supernode" timeout 25 flower-supernode "$@" \
    --superlink "$SUPERLINK_ADRES:$SUPERLINK_PORT" --port 9199 \
    --max-retries 2 --max-wait-time 10 \
    --node-config 'istemci-no=1 veri-klasoru="-" yapilandirma="-"' 2>&1
}

test_et() {  # $1 = ad, $2 = beklenen (KABUL|RED), $3 = sunucu sertifikası, $4... = istemci argümanları
  local ad="$1" beklenen="$2" kimlik="$3"; shift 3
  local d="$CIKTI/$ad"; mkdir -p "$d"
  echo "=== $ad (sunucu: $kimlik, istemci: $*) ==="
  superlink_baslat "$kimlik" "$d/sunucu.log"

  # 1) openssl ile el sıkışma kanıtı (sertifika zinciri, TLS sürümü, doğrulama sonucu)
  local caf="$KOK_CA"
  openssl s_client -connect "$SUPERLINK_ADRES:$SUPERLINK_PORT" -CAfile "$caf" \
    -verify_ip "$SUPERLINK_ADRES" -verify_return_error -showcerts -brief < /dev/null \
    > "$d/openssl_s_client.txt" 2>&1

  # 2) Flower istemcisinin bağlanma denemesi
  istemci_dene "$@" > "$d/istemci.log"
  sleep 1
  superlink_durdur

  local sonuc="RED"
  grep -q "Activated node_id" "$d/sunucu.log" && sonuc="KABUL"
  local durum="BAŞARISIZ"; [[ "$sonuc" == "$beklenen" ]] && durum="GEÇTİ"
  local neden
  neden=$(grep -oE "CERTIFICATE_VERIFY_FAILED[^'\"]*|certificate verify failed[^'\"]*|Hostname mismatch[^'\"]*|IP address mismatch[^'\"]*|Server disconnected[^'\"]*|Connection reset by peer|RemoteProtocolError[^'\"]*|ConnectError[^'\"]*" \
          "$d/istemci.log" | head -1)
  local ossl; ossl=$(grep -E "^Protocol version|^Verification|verify error|Verify return code" "$d/openssl_s_client.txt" | tr '\n' ' ')
  printf "%-4s beklenen=%-5s sonuç=%-5s [%s]\n     istemci: %s\n     openssl: %s\n" \
    "$ad" "$beklenen" "$sonuc" "$durum" "${neden:-$([[ $sonuc == KABUL ]] && echo "bağlantı kuruldu" || echo "ret (ayrıntı: istemci.log)")}" "$ossl" | tee -a "$OZET"
}

test_et P1 KABUL sunucu    --root-certificates "$KOK_CA"
test_et N1 RED   sahte     --root-certificates "$KOK_CA"
test_et N2 RED   yanlis-ad --root-certificates "$KOK_CA"
test_et N3 RED   sunucu
test_et N4 RED   sunucu    --insecure

# Sunucunun kabul ettiği protokol sürümleri (bilgi amaçlı)
echo "=== Protokol sürümleri ===" | tee -a "$OZET"
superlink_baslat sunucu "$CIKTI/surum_sunucu.log"
for v in tls1_3 tls1_2; do
  printf "  %-7s -> %s\n" "$v" "$(openssl s_client -connect "$SUPERLINK_ADRES:$SUPERLINK_PORT" \
    -CAfile "$KOK_CA" -verify_ip "$SUPERLINK_ADRES" -"$v" -brief < /dev/null 2>&1 \
    | grep -E "^Protocol version|^Ciphersuite|error" | tr '\n' ' ')" | tee -a "$OZET"
done
superlink_durdur

rm -rf "$FLWR_DIZINI/test_supernode"
echo; echo "Özet: $OZET"
