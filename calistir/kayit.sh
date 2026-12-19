#!/usr/bin/env bash
# Güvenilir açık anahtar kaydını yönetir (yönetici işlemi; SuperLink TLS modunda çalışıyor olmalı).
#
#   ./calistir/kayit.sh ekle             acik_anahtarlar/istemci{1..4}.pub dosyalarını kaydeder
#   ./calistir/kayit.sh ekle 3           yalnızca istemci 3'ü kaydeder
#   ./calistir/kayit.sh listele          sunucudaki kayıtları + yerel eşleme tablosunu gösterir
#   ./calistir/kayit.sh sil 4            istemci 4'ün yetkisini kaldırır (kayıttan siler)
#
# Asıl güvenilir kayıt SuperLink veritabanındadır. Flower `supernode ls` ad göstermediği için
# hangi node_id'nin hangi istemciye ait olduğu acik_anahtarlar/kayit.tsv dosyasında tutulur
# (istemci, node_id, anahtar parmak izi — gizli bilgi içermez).
set -euo pipefail
source "$(dirname "$0")/ortam.sh"
cli_yapilandir
ISLEM="${1:?Kullanım: kayit.sh ekle [no] | listele | sil <no>}"
TABLO="${KAYIT_TABLOSU:-$ACIK_ANAHTAR_DIZINI/kayit.tsv}"
[[ -f "$TABLO" ]] || printf "istemci\tnode_id\tparmak_izi\n" > "$TABLO"

temiz() { grep -vE "newer Flower|Upgrade:|^[╭╰]" || true; }

case "$ISLEM" in
  ekle)
    for k in ${2:-1 2 3 4}; do
      PUB="$ACIK_ANAHTAR_DIZINI/istemci$k.pub"
      IZ="$(ssh-keygen -l -f "$PUB" | awk '{print $2}')"
      echo ">> istemci$k kaydediliyor ($IZ)"
      CIKTI="$(flwr supernode register "$PUB" tls --name "istemci$k" 2>&1 | temiz)"
      echo "$CIKTI"
      ID="$(grep -oE "SuperNode [0-9]+ registered" <<< "$CIKTI" | awk '{print $2}')"
      if [[ -n "$ID" ]]; then
        sed -i "/^istemci$k\t/d" "$TABLO"
        printf "istemci%s\t%s\t%s\n" "$k" "$ID" "$IZ" >> "$TABLO"
      fi
    done ;;
  listele)
    flwr supernode ls tls 2>&1 | temiz
    echo; column -t -s $'\t' "$TABLO" ;;
  sil)
    NO="${2:?istemci no eksik}"
    ID="$(awk -F'\t' -v ad="istemci$NO" '$1 == ad {print $2}' "$TABLO")"
    [[ -n "$ID" ]] || { echo "istemci$NO kayıt tablosunda yok"; exit 1; }
    echo ">> istemci$NO (node_id=$ID) yetkisi kaldırılıyor"
    flwr supernode unregister "$ID" tls 2>&1 | temiz
    sed -i "/^istemci$NO\t/d" "$TABLO" ;;
  *) echo "Bilinmeyen işlem: $ISLEM"; exit 1 ;;
esac
