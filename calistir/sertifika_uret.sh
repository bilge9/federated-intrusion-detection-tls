#!/usr/bin/env bash
# Laboratuvar PKI'si: kendi CA'mız + sunucu sertifikası + negatif test sertifikaları.
#
#   sertifikalar/ca.crt              Güvenilen kök CA (istemcilere dağıtılan TEK dosya, gizli değil)
#   sertifikalar/ca.key              CA özel anahtarı (GİZLİ — teslim edilmez)
#   sertifikalar/sunucu.crt / .key   SuperLink sertifikası, CA imzalı, SAN = localhost, 127.0.0.1
#   sertifikalar/test/sahte_ca.*     Güvenilmeyen başka bir CA (saldırgan)
#   sertifikalar/test/sahte.crt/.key Sahte CA imzalı sunucu sertifikası (ad doğru, zincir yanlış)
#   sertifikalar/test/yanlis-ad.crt/.key  Gerçek CA imzalı ama SAN = baska-sunucu.example
#
# Kullanım: ./calistir/sertifika_uret.sh        (var olanların üzerine yazmaz)
#           ./calistir/sertifika_uret.sh --yeniden   (hepsini sil ve baştan üret)
set -euo pipefail
PROJE="$(cd "$(dirname "$0")/.." && pwd)"
D="$PROJE/sertifikalar"
GUN=365

if [[ "${1:-}" == "--yeniden" ]]; then rm -rf "$D"; fi
if [[ -f "$D/ca.key" && -f "$D/sunucu.key" ]]; then echo "Sertifikalar zaten var: $D (yeniden üretmek için --yeniden)"; exit 0; fi
# Depodan/teslimden gelen kopyada .crt dosyaları vardır ama özel anahtarlar (teslim edilmez) yoktur:
# anahtarsız sertifika kullanılamaz, bu yüzden PKI baştan üretilir.
rm -rf "$D"

umask 077                        # oluşan dosyalar yalnızca sahibince okunabilsin
mkdir -p "$D/test"

# Ortak uç-sertifika uzantıları: CA değil, yalnızca sunucu kimlik doğrulaması için
uzanti() {  # $1 = SAN listesi
  cat <<EOF
basicConstraints=critical,CA:FALSE
keyUsage=critical,digitalSignature
extendedKeyUsage=serverAuth
subjectAltName=$1
subjectKeyIdentifier=hash
authorityKeyIdentifier=keyid,issuer
EOF
}

ca_uret() {  # $1 = dosya öneki, $2 = CN
  openssl ecparam -name prime256v1 -genkey -noout -out "$1.key"
  openssl req -x509 -new -key "$1.key" -sha256 -days $GUN -out "$1.crt" \
    -subj "/C=TR/O=BGT Lab/CN=$2" \
    -addext "basicConstraints=critical,CA:TRUE,pathlen:0" \
    -addext "keyUsage=critical,keyCertSign,cRLSign"
}

sunucu_uret() {  # $1 = dosya öneki, $2 = CN, $3 = SAN, $4 = imzalayan CA öneki
  openssl ecparam -name prime256v1 -genkey -noout -out "$1.key"
  openssl req -new -key "$1.key" -out "$1.csr" -subj "/C=TR/O=BGT Lab/CN=$2"
  openssl x509 -req -in "$1.csr" -CA "$4.crt" -CAkey "$4.key" -CAcreateserial \
    -sha256 -days $GUN -out "$1.crt" -extfile <(uzanti "$3")
  rm -f "$1.csr"
}

echo ">> Gerçek CA ve sunucu sertifikası"
ca_uret     "$D/ca"     "BGT Lab Kok CA"
sunucu_uret "$D/sunucu" "localhost" "DNS:localhost,IP:127.0.0.1" "$D/ca"

echo ">> Negatif test: güvenilmeyen CA ile imzalı sunucu"
ca_uret     "$D/test/sahte_ca" "Sahte Kok CA"
sunucu_uret "$D/test/sahte" "localhost" "DNS:localhost,IP:127.0.0.1" "$D/test/sahte_ca"

echo ">> Negatif test: gerçek CA imzalı ama ad uyuşmuyor"
sunucu_uret "$D/test/yanlis-ad" "baska-sunucu.example" "DNS:baska-sunucu.example" "$D/ca"

# Sertifikalar (açık bilgi) herkesçe okunabilir; anahtarlar yalnızca sahibince.
chmod 644 "$D"/*.crt "$D"/test/*.crt
chmod 600 "$D"/*.key "$D"/test/*.key
chmod 755 "$D" "$D/test"

echo
echo ">> Doğrulama:"
openssl verify -CAfile "$D/ca.crt" "$D/sunucu.crt"
openssl x509 -in "$D/sunucu.crt" -noout -subject -issuer -dates -ext subjectAltName
echo
echo "Hazır: $D   (*.key dosyaları GİZLİDİR, teslim edilmez)"
