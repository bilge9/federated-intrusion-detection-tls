#!/usr/bin/env python3
"""Aşama C2 — negatif test (ii) "yanlış özel anahtar": sahte imzalı istek denemesi.

Saldırgan senaryosu: Saldırgan, kayıtlı istemci 2'nin AÇIK anahtarını bilir (açık anahtar
gizli değildir) ve TLS bağlantısı kurabilir (ca.crt de gizli değildir). İstemci 2'nin
ÖZEL anahtarına ise sahip değildir; kendi anahtarıyla imza atar.

Flower SuperNode her Fleet isteğine şu başlıkları ekler:
    flwr-public-key : açık anahtar (PEM, base64)
    flwr-timestamp  : ISO-8601 zaman damgası
    flwr-signature  : zaman damgasının ECDSA imzası (base64)
Sunucu: (1) imzayı başlıktaki açık anahtarla doğrular, (2) zaman damgası ±5 dk içinde mi bakar,
(3) açık anahtar kayıtlı node_id ile eşleşiyor mu bakar. Biri bile tutmazsa 401 döner.

Testler (hepsi istemci 2'nin kimliğiyle, istemci 2 çevrimiçiyken, heartbeat isteğiyle):
    K   Kontrol: istemci 2'nin GERÇEK özel anahtarıyla imza     -> 200 beklenir (test düzeneği doğru)
    S1  Saldırganın özel anahtarıyla imza (yanlış özel anahtar) -> 401 beklenir
    S2  İmza başlıkları hiç yok                                  -> 401 beklenir
    S3  Gerçek anahtarla ama 10 dk önceki zaman damgası (yeniden oynatma) -> 401 beklenir

Kullanım: python scripts/imza_testi.py <istemci2 node_id>
"""
import datetime
import json
import sys
from base64 import b64encode
from pathlib import Path

import httpx
from cryptography.hazmat.primitives.serialization import load_ssh_private_key
from flwr.proto.heartbeat_pb2 import SendNodeHeartbeatRequest
from flwr.proto.node_pb2 import Node
from flwr.supercore.primitives.asymmetric import public_key_to_bytes, sign_message

PROJE = Path(__file__).resolve().parent.parent
URL = "https://127.0.0.1:9092/v1/fleet/send-node-heartbeat"


def anahtar(yol: Path):
    return load_ssh_private_key(yol.read_bytes(), password=None)


def istek_gonder(node_id: int, iddia_edilen_acik, imzalayan_ozel, zaman_kaymasi_sn=0, imzasiz=False):
    govde = SendNodeHeartbeatRequest(node=Node(node_id=node_id), heartbeat_interval=30)
    basliklar = {"content-type": "application/protobuf", "accept": "application/protobuf"}
    if not imzasiz:
        ts = (datetime.datetime.now(datetime.timezone.utc)
              + datetime.timedelta(seconds=zaman_kaymasi_sn)).isoformat()
        basliklar.update({
            "flwr-public-key": b64encode(public_key_to_bytes(iddia_edilen_acik)).decode(),
            "flwr-timestamp": ts,
            "flwr-signature": b64encode(sign_message(imzalayan_ozel, ts.encode())).decode(),
        })
    # TLS: sunucu sertifikası lab CA ile DOĞRULANIR (doğrulama kapatılmaz)
    with httpx.Client(verify=str(PROJE / "sertifikalar" / "ca.crt"), timeout=10) as c:
        r = c.post(URL, content=govde.SerializeToString(), headers=basliklar)
    return r.status_code, r.text[:120]


def main():
    node_id = int(sys.argv[1])
    gercek = anahtar(PROJE / "anahtarlar" / "istemci2")
    sahte = anahtar(PROJE / "anahtarlar" / "test" / "sahte_istemci2")
    gercek_acik = gercek.public_key()

    testler = [
        ("K",  "gerçek özel anahtarla imza (kontrol)", 200, dict(imzalayan_ozel=gercek)),
        ("S1", "saldırganın özel anahtarıyla imza",     401, dict(imzalayan_ozel=sahte)),
        ("S2", "imza başlıkları yok",                    401, dict(imzalayan_ozel=gercek, imzasiz=True)),
        ("S3", "10 dk önceki zaman damgası (replay)",    401, dict(imzalayan_ozel=gercek, zaman_kaymasi_sn=-600)),
    ]
    sonuclar = []
    for ad, aciklama, beklenen, kw in testler:
        kod, metin = istek_gonder(node_id, gercek_acik, **kw)
        durum = "GEÇTİ" if kod == beklenen else "BAŞARISIZ"
        print(f"{ad:3s} {aciklama:40s} beklenen={beklenen} alınan={kod} [{durum}] {metin}")
        sonuclar.append({"test": ad, "aciklama": aciklama, "beklenen": beklenen,
                         "alinan": kod, "yanit": metin, "durum": durum})
    cikti = PROJE / "sonuclar" / "kimlik_testleri" / "imza_testi.json"
    cikti.parent.mkdir(parents=True, exist_ok=True)
    cikti.write_text(json.dumps(sonuclar, indent=2, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
