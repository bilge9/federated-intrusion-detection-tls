#!/usr/bin/env bash
# Deney matrisi E3–E6 (TLS + istemci kimlik doğrulaması AÇIK), tohumlar 42/43/44.
#
#   Deney    Veri     Kötü niyetli istemci 1     Birleştirme
#   E3       IID      yok                        FedAvg
#   E4       Non-IID  yok                        FedAvg
#   E5_z30   IID      %30 Saldırı -> Normal      FedAvg
#   E5_z60   IID      %60                        FedAvg
#   E5_z100  IID      %100                       FedAvg
#   E6_z0    IID      yok  (savunmanın temiz veride maliyeti)   FedMedian
#   E6_z30   IID      %30                        FedMedian
#   E6_z60   IID      %60                        FedMedian
#   E6_z100  IID      %100                       FedMedian
#
# Zehir oranı istemci 1'in KENDİ ayarıdır (--node-config zehir-orani); oran değiştiğinde
# istemciler yeniden başlatılır. Aynı tohumda temiz/zehirli/savunmalı koşular aynı
# bölüştürmeyi kullanır (istemci_verileri/iid*/tohumT).
#
# Kullanım: ./calistir/matris.sh              (tamamlanmış koşuları atlar; kaldığı yerden devam eder)
#           ./calistir/matris.sh --yeniden    (hepsini baştan çalıştırır)
#           TOHUMLAR="42" ./calistir/matris.sh
set -uo pipefail
source "$(dirname "$0")/ortam.sh"
YENIDEN=0; [[ "${1:-}" == "--yeniden" ]] && YENIDEN=1
TOHUMLAR=(${TOHUMLAR:-42 43 44})
G="$GUNLUK_DIZINI/matris"; mkdir -p "$G"
ILERLEME="$G/ilerleme.log"

# deney  senaryo  zehir  strateji   (zehir oranına göre sıralı: yeniden başlatma sayısı az olsun)
KOSULAR=(
  "E3      iid     0   fedavg"
  "E4      noniid  0   fedavg"
  "E6_z0   iid     0   fedmedian"
  "E5_z30  iid     30  fedavg"
  "E6_z30  iid     30  fedmedian"
  "E5_z60  iid     60  fedavg"
  "E6_z60  iid     60  fedmedian"
  "E5_z100 iid     100 fedavg"
  "E6_z100 iid     100 fedmedian"
)

SL_PID=""; SN_PIDLER=()
log() { echo "[$(date +%H:%M:%S)] $*" | tee -a "$ILERLEME"; }

istemcileri_durdur() {
  for p in "${SN_PIDLER[@]}"; do kill "$p" 2>/dev/null; done
  for p in "${SN_PIDLER[@]}"; do wait "$p" 2>/dev/null; done
  SN_PIDLER=()
}
temizle() { istemcileri_durdur; [[ -n "$SL_PID" ]] && kill "$SL_PID" 2>/dev/null; wait 2>/dev/null; }
trap temizle EXIT

cevrimici_sayisi() {
  cli_yapilandir
  flwr supernode ls tls --format json 2>/dev/null \
    | python3 -c "import json,sys; print(sum(n['status']=='online' for n in json.load(sys.stdin)['nodes']))" 2>/dev/null \
    || echo 0
}

istemcileri_baslat() {  # $1 = istemci 1'in zehir oranı
  istemcileri_durdur; sleep 2
  for k in 1 2 3 4; do
    z=0; [[ $k == 1 ]] && z="$1"
    "$PROJE/calistir/supernode.sh" "$k" tls "$z" > "$G/istemci${k}_z$1.log" 2>&1 &
    SN_PIDLER+=($!)
  done
  for _ in $(seq 40); do [[ "$(cevrimici_sayisi)" == 4 ]] && return 0; sleep 1; done
  log "HATA: 4 istemci çevrimiçi olmadı (zehir=%$1)"; exit 1
}

# --- Sunucu ve kayıt -----------------------------------------------------------
"$PROJE/calistir/superlink.sh" tls > "$G/superlink.log" 2>&1 & SL_PID=$!
for _ in $(seq 30); do grep -q "Uvicorn running" "$G/superlink.log" && break; sleep 0.5; done
cli_yapilandir
KAYITLI=$(flwr supernode ls tls --format json 2>/dev/null | python3 -c "import json,sys; print(len(json.load(sys.stdin)['nodes']))" 2>/dev/null || echo 0)
if [[ "$KAYITLI" -lt 4 ]]; then
  log "Kayıt eksik ($KAYITLI/4) -> açık anahtarlar kaydediliyor"
  rm -f "$ACIK_ANAHTAR_DIZINI/kayit.tsv"
  "$PROJE/calistir/kayit.sh" ekle >> "$G/kayit.log" 2>&1
fi

# --- Koşular -------------------------------------------------------------------
toplam=$(( ${#KOSULAR[@]} * ${#TOHUMLAR[@]} )); sira=0; aktif_zehir=""
log "Matris başlıyor: ${#KOSULAR[@]} deney x ${#TOHUMLAR[@]} tohum = $toplam koşu"
for satir in "${KOSULAR[@]}"; do
  read -r DENEY SENARYO ZEHIR STRATEJI <<< "$satir"
  for T in "${TOHUMLAR[@]}"; do
    sira=$((sira + 1))
    hedef="$PROJE/sonuclar/${DENEY,,}/tohum$T/test_olcutleri.json"
    if [[ $YENIDEN == 0 && -f "$hedef" ]]; then log "($sira/$toplam) $DENEY t$T: zaten var, atlandı"; continue; fi
    if [[ "$aktif_zehir" != "$ZEHIR" ]]; then
      log "İstemciler başlatılıyor: istemci 1 zehir=%$ZEHIR"
      istemcileri_baslat "$ZEHIR"; aktif_zehir="$ZEHIR"
    fi
    log "($sira/$toplam) $DENEY | $SENARYO | zehir %$ZEHIR | $STRATEJI | tohum $T"
    "$PROJE/calistir/deney.sh" tls "$DENEY" "$SENARYO" "$T" "$STRATEJI" > "$G/${DENEY}_t$T.log" 2>&1
    if [[ -f "$hedef" ]] && grep -q "\[sunucu\] Bitti" "$G/${DENEY}_t$T.log"; then
      log "     $(grep '\[sunucu\] Bitti' "$G/${DENEY}_t$T.log" | sed 's/.*Bitti: //')"
    else
      log "     HATA: sonuç yok, günlük: $G/${DENEY}_t$T.log"
    fi
  done
done
log "Matris tamamlandı."
