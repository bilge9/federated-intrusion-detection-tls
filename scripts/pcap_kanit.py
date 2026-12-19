#!/usr/bin/env python3
"""Paket yakalamalarından sayısal kanıt çıkarır (Aşama C).

"İnsan okuyamıyor" demek şifreleme kanıtı değildir: protobuf zaten ikili (binary)
bir kodlamadır. Bu yüzden içeriğin gerçekten erişilebilir olup olmadığını
somut olarak sınıyoruz:

  1. Her TCP akışının iki yönünü sırayla birleştirip ham bayt akışı elde ederiz.
  2. Sunucunun 1. turda istemcilere gönderdiği BAŞLANGIÇ MODELİNİN ilk katman
     ağırlıklarını (float32, little-endian) bu akışlarda ararız.
  3. HTTP yol adlarını ('/v1/fleet/push-object') ve protobuf içerik türünü ararız.

Şifresiz yakalamada ağırlıklar bayt bayt bulunur -> içerik pasif dinleyiciye açıktır.
TLS yakalamasında bulunmaz -> içerik AES-GCM ile şifrelenmiştir.

Kullanım: python scripts/pcap_kanit.py sonuclar/pcap/e2_sifresiz.pcapng sonuclar/pcap/e3_tls.pcapng
"""
import json
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

import torch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from fedids.ortak import SONUC_KOKU  # noqa: E402

PORT = 9092


def akislari_oku(pcap: Path) -> dict:
    """{(akış, yön): bytes} — TCP yük baytlarını sıra numarasına göre birleştirir."""
    cikti = subprocess.run(
        ["tshark", "-r", str(pcap), "-Y", "tcp.len>0", "-T", "fields",
         "-e", "tcp.stream", "-e", "tcp.dstport", "-e", "tcp.seq", "-e", "tcp.payload"],
        capture_output=True, text=True, check=True).stdout
    parcalar = defaultdict(dict)
    for satir in cikti.splitlines():
        akis, dport, seq, yuk = satir.split("\t")
        yon = "istemci->sunucu" if int(dport) == PORT else "sunucu->istemci"
        parcalar[(int(akis), yon)][int(seq)] = bytes.fromhex(yuk)
    return {k: b"".join(v[s] for s in sorted(v)) for k, v in parcalar.items()}


def main():
    pcapler = [Path(p) for p in sys.argv[1:]] or [
        SONUC_KOKU / "pcap" / "e2_sifresiz.pcapng", SONUC_KOKU / "pcap" / "e3_tls.pcapng"]

    # Aranacak imza: başlangıç modelinin ilk katmanının ilk 16 ağırlığı (64 bayt)
    sd = torch.load(SONUC_KOKU / "e2" / "tohum42" / "baslangic_agirliklari.pt")
    ilk_katman = next(iter(sd.values())).flatten()[:16].numpy().astype("<f4")
    imza = ilk_katman.tobytes()

    rapor = {"imza": f"başlangıç modeli ag.0.weight[:16] (float32 LE, {len(imza)} bayt)",
             "imza_hex": imza.hex()}
    for pcap in pcapler:
        akislar = akislari_oku(pcap)
        toplam = {y: sum(len(b) for (_, yy), b in akislar.items() if yy == y)
                  for y in ("istemci->sunucu", "sunucu->istemci")}
        bulunan = [(a, y) for (a, y), b in akislar.items() if imza in b]
        sonuc = {
            "tcp_akis_sayisi": len({a for a, _ in akislar}),
            "uygulama_baytlari": toplam,
            "agirlik_imzasi_bulunan_akis": len(bulunan),
            "agirlik_imzasi_bulunan_yon": sorted({y for _, y in bulunan}),
            "duz_metin_'/v1/fleet/push-object'": sum(b.count(b"/v1/fleet/push-object") for b in akislar.values()),
            "duz_metin_'application/protobuf'": sum(b.count(b"application/protobuf") for b in akislar.values()),
        }
        rapor[pcap.name] = sonuc
        print(f"\n== {pcap.name}")
        for k, v in sonuc.items():
            print(f"   {k}: {v}")

    cikti = SONUC_KOKU / "pcap" / "kanit_ozeti.json"
    cikti.write_text(json.dumps(rapor, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nYazıldı: {cikti}")


if __name__ == "__main__":
    main()
