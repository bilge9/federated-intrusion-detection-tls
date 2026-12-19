#!/usr/bin/env bash
# İstemci kimlik anahtarları (Aşama C2). Her istemciye AYRI bir ECDSA P-384 anahtar çifti.
#
#   anahtarlar/istemci{1..4}         özel anahtarlar (GİZLİ — yalnızca ilgili istemcide durur, teslim edilmez)
#   anahtarlar/test/kayitsiz5        negatif test (i): kayıtsız beşinci istemci
#   anahtarlar/test/sahte_istemci2   negatif test (ii): istemci 2 kılığına girmeye çalışan saldırganın anahtarı
#   acik_anahtarlar/istemci{1..4}.pub  açık anahtarlar = sunucunun güvenilir kayıt listesine girecek olanlar
#
# Flower SuperNode anahtarları OpenSSH biçiminde okur; sunucu yalnızca NIST eğrilerini kabul eder.
# Kullanım: ./calistir/anahtar_uret.sh [--yeniden]
set -euo pipefail
PROJE="$(cd "$(dirname "$0")/.." && pwd)"
A="$PROJE/anahtarlar"
ACIK="$PROJE/acik_anahtarlar"

if [[ "${1:-}" == "--yeniden" ]]; then rm -rf "$A" "$ACIK"; fi
if [[ -f "$A/istemci1" ]]; then echo "Anahtarlar zaten var: $A (yeniden üretmek için --yeniden)"; exit 0; fi

umask 077
mkdir -p "$A/test" "$ACIK"

uret() {  # $1 = dosya, $2 = yorum
  # -N "": parolasız (Flower SuperNode parolalı anahtarı okuyamıyor; bkz. README / rapor)
  ssh-keygen -q -t ecdsa -b 384 -N "" -C "$2" -f "$1"
}

for k in 1 2 3 4; do
  uret "$A/istemci$k" "bgt-istemci$k"
  cp "$A/istemci$k.pub" "$ACIK/istemci$k.pub"
done
uret "$A/test/kayitsiz5"      "bgt-kayitsiz5"
uret "$A/test/sahte_istemci2" "bgt-istemci2-sahte"

chmod 700 "$A" "$A/test"
chmod 600 "$A"/istemci? "$A"/test/kayitsiz5 "$A"/test/sahte_istemci2
chmod 755 "$ACIK"; chmod 644 "$ACIK"/*.pub

echo "Parmak izleri (kayıt doğrulaması için):"
for f in "$ACIK"/*.pub "$A"/test/*.pub; do ssh-keygen -l -f "$f"; done
echo
echo "Özel anahtarlar: $A  (GİZLİ — .gitignore'da, teslim edilmez)"
echo "Açık anahtarlar: $ACIK"
