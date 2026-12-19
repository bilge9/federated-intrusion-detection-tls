#!/usr/bin/env bash
# Tüm çalıştırma betiklerinin ortak ayarları. Doğrudan çalıştırılmaz, "source" edilir.
PROJE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VERI_KOKU="$(cd "$PROJE/../FL_TLS_Ortak_Veri_v1" && pwd)"
SUPERLINK_ADRES="127.0.0.1"
SUPERLINK_PORT=9092                # SuperLink'in tek HTTP(S) portu (Fleet + Control API)
SUPERNODE_PORT_TABANI=9100         # istemci k'nın yerel Runtime API portu = 9100 + k
FLWR_DIZINI="$PROJE/.flwr"         # Flower durum/yapılandırma dosyaları proje içinde kalsın
GUNLUK_DIZINI="$PROJE/sonuclar/gunlukler"

unset PYTHONPATH                   # sistemdeki ROS paketleri karışmasın
source "$PROJE/.venv/bin/activate"
export FLWR_TELEMETRY_ENABLED=0    # Flower'ın dışarıya telemetri göndermesini kapat
mkdir -p "$GUNLUK_DIZINI"
SERTIFIKA_DIZINI="$PROJE/sertifikalar"
KOK_CA="$SERTIFIKA_DIZINI/ca.crt"   # istemcilerin güvendiği TEK kök sertifika
ANAHTAR_DIZINI="$PROJE/anahtarlar"      # istemci özel anahtarları (GİZLİ)
ACIK_ANAHTAR_DIZINI="$PROJE/acik_anahtarlar"

# flwr CLI'nin (yönetici) SuperLink bağlantı ayarları: .flwr/cli/config.toml
cli_yapilandir() {
  export FLWR_HOME="$FLWR_DIZINI/cli"
  mkdir -p "$FLWR_HOME"
  cat > "$FLWR_HOME/config.toml" <<TOML
[superlink]
default = "tls"

[superlink.sifresiz]
address = "$SUPERLINK_ADRES:$SUPERLINK_PORT"
insecure = true

[superlink.tls]
address = "$SUPERLINK_ADRES:$SUPERLINK_PORT"
root-certificates = "$KOK_CA"
TOML
}
