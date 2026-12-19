#!/usr/bin/env bash
# SuperLink'e bir deney (run) gönderir ve günlükleri akıtır.
#   ./calistir/deney.sh sifresiz E2 iid 42
#   ./calistir/deney.sh tls      E3 iid 42
#   ./calistir/deney.sh tls      E6_z30 iid 42 fedmedian
set -euo pipefail
source "$(dirname "$0")/ortam.sh"
MOD="${1:?Kullanım: deney.sh sifresiz|tls <deney> <iid|noniid> <tohum> [fedavg|fedmedian]}"
DENEY="${2:?deney adı eksik}"
SENARYO="${3:-iid}"
TOHUM="${4:-42}"
STRATEJI="${5:-fedavg}"

cli_yapilandir   # .flwr/cli/config.toml (SuperLink adresi + güvenilen CA)

cd "$PROJE"
exec flwr run . "$MOD" --stream --run-config \
  "deney=\"$DENEY\" senaryo=\"$SENARYO\" strateji=\"$STRATEJI\" tohum=$TOHUM veri-koku=\"$VERI_KOKU\" sonuc-klasoru=\"$PROJE/sonuclar\""
