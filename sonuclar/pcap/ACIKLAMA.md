# Ağ kayıtlarının açıklaması (E2 şifresiz, E3 TLS)

İki resmî kayıt `calistir/yakala.sh` ile tshark kullanılarak yerel `lo` arayüzünde, TCP 9092 portunda
alınmıştır. Yalnızca kendi laboratuvar trafiğimiz kaydedilmiştir; şifresiz koşu (E2) izole loopback
ortamındadır. Kayıtlarda anahtar veya sır yoktur.

| Dosya | Deney | Paket | Süre | TCP bağlantısı |
|---|---|---|---|---|
| `e2_sifresiz.pcapng` | E2: IID, şifresiz, FedAvg, tohum 42 | ≈17 bin | 191,6 sn | 117 |
| `e3_tls.pcapng` | E3: IID, TLS 1.3 + istemci kimlik doğrulaması, FedAvg, tohum 42 | ≈17 bin | 171,8 sn | 107 |

Önemli paketlere pcapng paket yorumu eklenmiştir (`editcap -a`; paketlerin kendisi değişmemiştir).
Wireshark'ta görmek için:

1. Dosyayı açın, **Analyze → Decode As → TCP port 9092** seçin: E2 için **HTTP**, E3 için **TLS**.
   Flower 1.44 standart dışı bir portta **HTTP/1.1 + protobuf** kullanır (eski sürümlerdeki gRPC/HTTP2 değil).
2. Görüntü filtresine `frame.comment` yazın; yorum, paket ayrıntılarında **Packet comments** altında görünür.
   Kayıt düzeyindeki not: **Statistics → Capture File Properties**.

## E2 — şifresiz (`e2_sifresiz.pcapng`)

| Paket | Ne gösteriyor |
|---|---|
| 2 | Kayıt bağlantılar açıkken başladı. İlk istek `POST /v1/runtime/acquire-task` (ServerApp → SuperLink); `content-type: application/protobuf` düz metin. |
| 7 | İstemci → sunucu `POST /v1/fleet/pull-messages`; HTTP başlıkları (Host, User-Agent, `flwr-package-version: 1.44.0`) okunuyor. |
| 127 | İstemci canlılık sinyali `POST /v1/fleet/send-node-heartbeat`. |
| 138 | İlk TCP SYN: `127.0.0.1:59232 → 127.0.0.1:9092` (hedef IP/port = SuperLink). |
| 268 | **Ağırlık imzası**: ServerApp başlangıç modelini yüklüyor, `POST /v1/runtime/push-object`. |
| 429, 556, 694, 833 | **Ağırlık imzası**: dört istemcinin `/v1/fleet/pull-object` yanıtları (10.137 bayt protobuf). |
| 1123 | İstemci → sunucu `POST /v1/fleet/push-object` (10.260 bayt): istemcinin eğittiği ağırlıklar şifresiz. |

**Neden "okunamıyor" ile yetinilmedi?** Protobuf bir *kodlamadır*, şifreleme değildir; şema bilinmese de
anahtarsız çözülebilir ve sayılar ham float32 olarak durur. Bu yüzden başlangıç modelinin
`ag.0.weight[:16]` değerlerinin 64 baytlık float32 (little-endian) dizisi doğrudan trafikte arandı:

```
82b9fa3df018083ee1a719bd35a0163eecb40fbdfa59043d12a99fbd4c98c03d
348c103e7b96f0bdee850e3e8a82f53c6b49f23d5ba7b13c44219e3dc935b9bc
```

Wireshark filtresi: `frame contains 82:b9:fa:3d:f0:18:08:3e`. E2'de **5 akışta** bulundu (yukarıdaki 5 paket).
Sonraki turların ağırlıkları farklı baytlardır; ancak kayıttaki **640 düz metin `push-object`** isteği
onların da aynı şekilde açık taşındığını gösterir. Düz metin `application/protobuf` geçen paket: 8.914.

## E3 — TLS 1.3 (`e3_tls.pcapng`)

| Paket | Ne gösteriyor |
|---|---|
| 1 | İlk TCP SYN: `127.0.0.1:38082 → 127.0.0.1:9092`. |
| 4 | **ClientHello**: `supported_versions` 0x0304 (TLS 1.3), ilk grup x25519 (0x001d). |
| 6 | **ServerHello**: TLS 1.3, `TLS_AES_256_GCM_SHA384` (0x1302), anahtar paylaşımı x25519. Sunucu sertifikası dahil sonraki her şey şifreli. |
| 8 | İstemcinin Finished mesajı (şifreli); el sıkışma tamam. |
| 9 | İlk uygulama verisi: HTTP isteği şifreli (opaque type 23); URI, başlık ve gövde okunamıyor. |
| 376 | ≈16 KB şifreli kayıt (Runtime trafiği, büyük olasılıkla başlangıç modelinin yüklenmesi). |
| 479 | İstemci → sunucu 10.269 bayt: boyutu E2'deki `push-object` isteğiyle uyumlu, içerik okunamıyor. |
| 699 | Sunucu → istemci 10.154 bayt: boyutu E2'deki `pull-object` yanıtıyla uyumlu, imza yok. |

107 bağlantının tamamında TLS 1.3 el sıkışması vardır (107 ClientHello / 107 ServerHello, hepsi 0x0304 ve
0x1302). Application Data taşıyan paket: 11.476. HTTP olarak çözülebilen paket: **0**. Ağırlık imzası:
**0 akışta**. AES-256-GCM gizlilik ve bütünlük, geçici X25519 anahtar değişimi ileri gizlilik sağlar.
Kayıtta yalnızca hedef IP/port, paket boyutları ve zamanlama görünür (trafik analizi kapsam dışıdır).

## Gönderilen/alınan veri ve ölçüm yöntemi

`scripts/pcap_kanit.py`, TCP akışlarını sıra numarasına göre birleştirir; hedef portu 9092 olan yük
baytlarını istemci → sunucu, diğerlerini sunucu → istemci sayar (ServerApp ↔ SuperLink Runtime trafiği de
aynı porttan geçtiği için dahildir). Sonuçlar `kanit_ozeti.json` dosyasındadır:

| | E2 şifresiz | E3 TLS |
|---|---|---|
| İstemci → sunucu (bayt) | 3.618.417 | 3.778.837 |
| Sunucu → istemci (bayt) | 2.667.947 | 2.895.970 |
| Toplam | 6,29 MB | 6,67 MB (+%6,2) |

Yeniden üretmek için:

```bash
python scripts/pcap_kanit.py sonuclar/pcap/e2_sifresiz.pcapng sonuclar/pcap/e3_tls.pcapng
tshark -r sonuclar/pcap/e2_sifresiz.pcapng -d tcp.port==9092,http -Y 'frame contains 82:b9:fa:3d:f0:18:08:3e'
tshark -r sonuclar/pcap/e3_tls.pcapng -d tcp.port==9092,tls -Y 'tls.handshake.type==1' | wc -l
```

`e2_sifresiz_deneme.pcapng` ilk deneme kaydıdır; raporda kullanılmamıştır.
