#!/usr/bin/env bash
# Aşama C2 — istemci kimlik doğrulaması ve yetkilendirme testleri (TLS AÇIK, kimlik doğrulama AÇIK).
#
#   P1..P4  Kayıtlı istemciler 1-4 kendi özel anahtarlarıyla bağlanır          -> KABUL
#   N1 (i)   Kayıtsız beşinci istemci (anahtarlar/test/kayitsiz5)              -> RED
#   N2 (ii)  Yanlış özel anahtar:
#            a) istemci 2 olarak, ama başka bir özel anahtarla SuperNode açmak  -> RED
#            b) istemci 2'nin açık anahtarını öne sürüp sahte imza atmak        -> 401 (imza_testi.py)
#   N3 (iii) Yetkisi kaldırılmış istemci: istemci 4 kayıttan silinir;
#            a) çalışmakta olan istemci 4'ün sonraki istekleri reddedilir
#            b) istemci 4 yeniden bağlanmaya çalışır                            -> RED
#
# Testler ayrı bir kayıt veritabanında çalışır; asıl kayıt (.flwr/superlink/durum.db) etkilenmez.
# Kanıtlar: sonuclar/kimlik_testleri/{sunucu.log, istemci*.log, imza_testi.json, ozet.txt}
set -uo pipefail
source "$(dirname "$0")/ortam.sh"
CIKTI="$PROJE/sonuclar/kimlik_testleri"
rm -rf "$CIKTI"; mkdir -p "$CIKTI"
OZET="$CIKTI/ozet.txt"

export SUPERLINK_DB="$FLWR_DIZINI/test_kimlik.db"
export KAYIT_TABLOSU="$CIKTI/kayit.tsv"
rm -f "$SUPERLINK_DB"
PIDLER=()

temizle() { for p in "${PIDLER[@]}"; do kill "$p" 2>/dev/null; done; sleep 2; rm -rf "$FLWR_DIZINI"/test_*; }
trap temizle EXIT

yaz() { echo "$*" | tee -a "$OZET"; }
node_id() { awk -F'\t' -v ad="istemci$1" '$1 == ad {print $2}' "$KAYIT_TABLOSU"; }

kotu_istemci() {  # $1 = ad, $2 = özel anahtar dosyası -> istemci günlüğü, çıkış kodu
  FLWR_HOME="$FLWR_DIZINI/test_$1" timeout 30 flower-supernode \
    --root-certificates "$KOK_CA" --auth-supernode-private-key "$2" \
    --superlink "$SUPERLINK_ADRES:$SUPERLINK_PORT" --port 9199 \
    --max-retries 2 --max-wait-time 10 \
    --node-config 'istemci-no=0 veri-klasoru="-" yapilandirma="-"' > "$CIKTI/$1.log" 2>&1
  echo $?
}

neden() { grep -oE "\[code: [0-9]+\][^.]*|Exit Code: [0-9]+|Invalid SuperNode authentication|401 Unauthorized" "$1" | sort -u | tr '\n' ' '; }

# --- Sunucu (TLS + kimlik doğrulama) ve kayıt ---------------------------------
"$PROJE/calistir/superlink.sh" tls > "$CIKTI/sunucu.log" 2>&1 & PIDLER+=($!)
for _ in $(seq 30); do grep -q "Uvicorn running" "$CIKTI/sunucu.log" && break; sleep 0.5; done
"$PROJE/calistir/kayit.sh" ekle > "$CIKTI/kayit.log" 2>&1
yaz "Kayıtlı istemciler (yönetici, flwr supernode register):"
column -t -s $'\t' "$KAYIT_TABLOSU" | sed 's/^/   /' | tee -a "$OZET"
yaz ""

# --- P1..P4 --------------------------------------------------------------------
for k in 1 2 3 4; do
  "$PROJE/calistir/supernode.sh" "$k" tls > "$CIKTI/istemci$k.log" 2>&1 & PIDLER+=($!)
  [[ $k == 4 ]] && SN4_PID=$!
done
sleep 10
for k in 1 2 3 4; do
  ID="$(node_id $k)"
  if grep -q "Activated node_id=$ID" "$CIKTI/sunucu.log" && grep -q "SuperNode ID: $ID" "$CIKTI/istemci$k.log"; then
    yaz "P$k   istemci$k (node_id=$ID)                 -> KABUL  [GEÇTİ]"
  else
    yaz "P$k   istemci$k                               -> RED    [BAŞARISIZ]"
  fi
done

# --- N1 (i) kayıtsız beşinci istemci ------------------------------------------
kod=$(kotu_istemci kayitsiz5 "$ANAHTAR_DIZINI/test/kayitsiz5")
yaz "N1   kayıtsız 5. istemci                     -> $([[ $kod != 0 ]] && echo 'RED    [GEÇTİ]' || echo 'KABUL  [BAŞARISIZ]')  $(neden "$CIKTI/kayitsiz5.log")"

# --- N2 (ii) yanlış özel anahtar ----------------------------------------------
kod=$(kotu_istemci sahte_istemci2 "$ANAHTAR_DIZINI/test/sahte_istemci2")
yaz "N2a  istemci 2 adına yanlış özel anahtar      -> $([[ $kod != 0 ]] && echo 'RED    [GEÇTİ]' || echo 'KABUL  [BAŞARISIZ]')  $(neden "$CIKTI/sahte_istemci2.log")"
python "$PROJE/scripts/imza_testi.py" "$(node_id 2)" 2>&1 | grep -vE "^[╭╰│]" > "$CIKTI/imza_testi.txt"
while read -r satir; do yaz "N2b  $satir"; done < "$CIKTI/imza_testi.txt"

# --- N3 (iii) yetkisi kaldırılmış istemci -------------------------------------
ID4="$(node_id 4)"
ONCE=$(wc -l < "$CIKTI/sunucu.log")   # yalnızca silme SONRASI satırları sayacağız
"$PROJE/calistir/kayit.sh" sil 4 >> "$CIKTI/kayit.log" 2>&1
sleep 15   # çalışan istemci 4'ün bir sonraki pull/heartbeat isteğini beklemek için
red=$(tail -n +"$((ONCE + 1))" "$CIKTI/sunucu.log" | grep -oE "/v1/fleet/[a-z-]+ HTTP/1.1\" 401" | sort | uniq -c | tr -s ' ' | tr '\n' ';')
yaz "N3a  istemci4 (node_id=$ID4) kayıttan silindi; çalışan istemci 4'ün sonraki istekleri reddedildi: ${red:-yok}"
kill "$SN4_PID" 2>/dev/null; sleep 2
kod=$(kotu_istemci yetkisiz_istemci4 "$ANAHTAR_DIZINI/istemci4")
yaz "N3b  yetkisi kaldırılmış istemci4 yeniden bağlanıyor -> $([[ $kod != 0 ]] && echo 'RED    [GEÇTİ]' || echo 'KABUL  [BAŞARISIZ]')  $(neden "$CIKTI/yetkisiz_istemci4.log")"

yaz ""
yaz "Sunucu günlüğünden kanıt satırları:"
grep -E "Activated node_id|ApiError|HTTP/1.1\" (401|412)" "$CIKTI/sunucu.log" \
  | sed -E "s/b'-----BEGIN PUBLIC KEY-----.*-----END PUBLIC KEY-----\\\\n'/<açık anahtar>/" \
  | sed 's/^/   /' | head -40 | tee -a "$OZET"
echo; echo "Özet: $OZET"
