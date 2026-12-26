# Şifreli İletişim Kullanan Federe Öğrenme Tabanlı Saldırı Tespiti

Bilgisayar Güvenliğinin Temelleri dönem ödevi. 1 koordinatör sunucu + 4 bağımsız istemci,
Flower 1.44.0, TLS, istemci kimlik doğrulaması, model zehirleme ve savunma.

## Klasör yapısı

```
BGT/
├── FL_TLS_Ortak_Veri_v1/     ders kapsamında paylaşılan ortak paket (DEĞİŞTİRİLMEZ)
└── fl_ids/                   bu proje
    ├── fedids/               ortak kod: veri yükleme/ölçekleme, MLP, ölçütler
    ├── scripts/              çalıştırılabilir betikler (bölüştürme, E1, özet, değerlendirme, ...)
    ├── istemci_verileri/     istemci bölüştürmeleri (betikle üretilir)
    ├── sonuclar/             deney çıktıları
    └── requirements.lock.txt sürüm kilidi (flwr==1.44.0)
```

## Kurulum (Ubuntu 24.04, Python 3.12)

```bash
cd fl_ids
python3 -m venv .venv
echo 'unset PYTHONPATH' >> .venv/bin/activate   # sistemdeki ROS vb. paketler karışmasın
source .venv/bin/activate
pip install -r requirements.lock.txt --extra-index-url https://download.pytorch.org/whl/cpu
```

Ortak paketin bütünlüğü:

```bash
cd ../FL_TLS_Ortak_Veri_v1 && sha256sum -c SHA256SUMS.txt
```

## Sıfırdan çalıştırma

```bash
python scripts/bolustur.py        # IID / Non-IID / zehirli istemci verileri (tohum 42, 43, 44)
python scripts/e1_merkezi.py      # E1: merkezi MLP (tohum 42)
```

### Federe deneyler (her komut ayrı terminalde)

Her süreç bağımsızdır: 1 SuperLink (koordinatör) + 4 SuperNode (istemci).
SuperLink `127.0.0.1:9092` üzerinde dinler; istemci *k*'nın yerel Runtime API portu `9100+k`'dır.

```bash
./calistir/superlink.sh sifresiz          # Terminal 1: sunucu
./calistir/supernode.sh 1 sifresiz        # Terminal 2..5: istemciler 1-4
./calistir/supernode.sh 2 sifresiz
./calistir/supernode.sh 3 sifresiz
./calistir/supernode.sh 4 sifresiz
./calistir/yakala.sh e2_sifresiz          # (isteğe bağlı) paket yakalama, Ctrl+C ile durdur
./calistir/deney.sh sifresiz E2 iid 42    # deneyi başlat
```

Çıktılar `sonuclar/<deney>/tohum<t>/` altına yazılır: `turlar.csv` (tur bazlı val/test ölçütleri),
`istemci_egitimi.csv` (istemci başına tur kaybı), `test_olcutleri.json`, `model.pt`,
`baslangic_agirliklari.pt`, grafikler.

### TLS (E3–E6)

```bash
./calistir/sertifika_uret.sh              # lab CA + sunucu sertifikası (+ negatif test sertifikaları)
./calistir/superlink.sh tls               # Terminal 1
./calistir/supernode.sh 1 tls             # Terminal 2..5 (istemciler yalnızca sertifikalar/ca.crt'ye güvenir)
./calistir/yakala.sh e3_tls               # (isteğe bağlı)
./calistir/deney.sh tls E3 iid 42
./calistir/tls_testleri.sh                # yanlış/güvenilmeyen sertifika ret testleri -> sonuclar/tls_testleri/
python scripts/pcap_kanit.py              # şifresiz vs TLS yakalamada model ağırlığı baytlarını arar
```

### İstemci kimlik doğrulaması (Aşama C2, E3–E6'da açık)

TLS modunda SuperLink `--enable-supernode-auth` ile çalışır: yalnızca yöneticinin önceden
kaydettiği açık anahtarlara sahip istemciler kabul edilir. Her istemci her isteğe açık anahtarını,
bir zaman damgasını ve zaman damgasının ECDSA P-384 imzasını ekler.

```bash
./calistir/anahtar_uret.sh                # istemci başına ayrı anahtar çifti (anahtarlar/ GİZLİ, acik_anahtarlar/ açık)
./calistir/superlink.sh tls               # Terminal 1 (kayıtlar .flwr/superlink/durum.db'de kalıcı)
./calistir/kayit.sh ekle                  # 4 açık anahtarı güvenilir kayda ekle (bir kez yeterli)
./calistir/kayit.sh listele
./calistir/supernode.sh 1 tls             # ... 2, 3, 4 — her istemci kendi anahtarıyla
./calistir/kimlik_testleri.sh             # 4 olumlu + 3 olumsuz test -> sonuclar/kimlik_testleri/ozet.txt
./calistir/kayit.sh sil 4                 # yetki kaldırma
```

`sertifikalar/*.key` ve `anahtarlar/` gizlidir, `.gitignore` ile dışarıda tutulur ve teslim edilmez.
İstemcilere dağıtılan tek dosya açık bilgi olan `ca.crt`'dir.

### Deney matrisi E3–E6 ve özet (Aşama D/E)

```bash
./calistir/matris.sh                      # 9 deney x 3 tohum = 27 koşu (~70 dk); yarıda kalırsa kaldığı yerden sürer
./calistir/matris.sh --yeniden            # hepsini baştan çalıştır
python scripts/ozetle.py                  # tablolar + grafikler -> sonuclar/ozet/
```

`matris.sh` SuperLink'i (TLS + kimlik doğrulama) başlatır, kayıt eksikse açık anahtarları kaydeder;
zehir oranı her değiştiğinde istemcileri yeniden başlatır (zehir oranı istemci 1'in kendi
`--node-config zehir-orani` ayarıdır). E6 savunması koordinat bazlı medyandır (`strateji=fedmedian`).
Anlamlılık: tohum bazında eşleştirilmiş fark, eşik = max(2 × tohumlar arası std, 2 test örneği).

**Kayıt (Control API) zayıflığının gösterimi.** Flower 1.44 açık kaynak sürümünde SuperNode
kaydını yapan Control API'de yönetici kimlik doğrulaması yoktur (OIDC yalnızca Enterprise
sürümde) ve Fleet API ile aynı portta çalışır. İzole lab ortamında, yalnızca `ca.crt` (açık) ve
kendi anahtar çiftine sahip bir saldırganın kendi düğümünü kaydedebildiği (S1–S2), kayıtlı
düğümleri listeleyebildiği (S3) ve çalışan meşru bir istemciyi kayıttan silip hizmet dışı
bırakabildiği (S4) `flwr supernode register/ls/unregister` komutlarıyla canlı gösterilmiştir.
Kanıt: `sonuclar/kayit_saldirisi/` (ozet.txt, sunucu/istemci günlükleri). Tehdit modeli: güvenilir
açık anahtar kaydının bütünlüğü bu sürümde Control API'ye ağ erişiminin kısıtlanmasına dayanır;
gerçek kurulumda Control API ayrı ağ, mTLS'li ters vekil veya OIDC ile korunmalıdır.

> Not: Flower 1.44'te Fleet/Control/Runtime API'leri tek bir HTTP portunda, **HTTP/1.1 + protobuf**
> gövdeleriyle (`application/protobuf`) çalışır (eski sürümlerdeki gRPC/HTTP2 değil).
> Wireshark'ta 9092 portunu **Decode As → HTTP** ile çözümleyiniz.

### Kaydedilmiş bir modeli yeni bir veri dosyasında değerlendirme

```bash
python scripts/degerlendir.py YENI_TEST.csv                                         # varsayılan: E3 tohum 42 modeli
python scripts/degerlendir.py YENI_TEST.csv --model sonuclar/e6_z100/tohum42/model.pt
python scripts/degerlendir.py YENI_TEST.csv --cikti sonuclar/yeni_test/tahminler.csv  # satır satır tahminler
```

Eğitimdeki ön işlemenin aynısı uygulanır (39 özellik adla ve sırayla seçilir, ortak `mean/scale`
ile ölçeklenir, karar `logit ≥ 0`). Ortak paket biçimi (`label` 0/1, `attack_type`), ham CICIoT2023
biçimi (`Label` = BENIGN / saldırı adı) ve etiketsiz dosya kabul edilir; sonsuz/eksik değerli
satırlar atılıp sayısı bildirilir. Etiket varsa ölçütler, karışıklık matrisi ve saldırı ailesi
başına recall basılır.

## Deney kuralları (özet)

| Ayar | Değer |
|---|---|
| Model | MLP 39–64–32–1, ReLU, tek logit, BCEWithLogitsLoss, karar: logit ≥ 0 |
| Optimizasyon | Adam, lr 0,001, batch 128 |
| E1 | 10 epoch, model seçimi yok (10. epoch modeli) |
| Federe | 10 tur, turda 1 yerel epoch, FedAvg (örnek sayısıyla ağırlıklı) |
| Tohumlar | 42 (E1, E2), 42/43/44 (E3–E6) |
| Ölçekleme | `ortak_yapilandirma.json` mean/scale, yeniden hesaplanmaz |
| val / test | yalnızca sunucuda; test yalnızca nihai değerlendirmede |

## Ortam (deneylerin yapıldığı makine)

| | |
|---|---|
| İşletim sistemi | Ubuntu 24.04.5 LTS, Linux 7.0.0-44-generic |
| İşlemci | 13th Gen Intel Core i7-13700H (20 iş parçacığı) |
| Bellek | 16 GB (işletim sisteminin gördüğü 15,6 GB) |
| GPU | kullanılmadı (PyTorch CPU sürümü) |
| Python | 3.12.3 |
| Ana paketler | flwr 1.44.0, torch 2.15.0+cpu, numpy 2.5.5, pandas 3.1.2, scikit-learn 1.10.0, scipy 1.18.1, cryptography 50.0.2, matplotlib 3.11.2 (tamamı `requirements.lock.txt`) |
| Araçlar | OpenSSL 3.0.13, TShark (Wireshark) 4.2.2 |
| Ağ | tek makine, loopback (`127.0.0.1`), SuperLink portu 9092 |

Deneylerin tamamı bu makinede yapıldı; çalışma süreleri makinenin o anki yüküne göre değişir
(ör. E1 eğitimi 6–12 sn), ölçütler ise aynı tohumla birebir tekrarlanır.

## Kanıtlar ve gizli bilgiler

| Klasör | İçerik |
|---|---|
| `sonuclar/pcap/` | açıklamalı iki ağ kaydı (`e2_sifresiz.pcapng`, `e3_tls.pcapng`), `kanit_ozeti.json`, `ACIKLAMA.md` |
| `sonuclar/tls_testleri/` | sertifika testleri P1, N1–N4: sunucu/istemci günlükleri, `openssl s_client` çıktıları, `ozet.txt` |
| `sonuclar/kimlik_testleri/` | kimlik doğrulama testleri P1–P4, N1–N3: günlükler, `imza_testi.json`, `ozet.txt` |
| `sonuclar/kayit_saldirisi/` | Control API kayıt zayıflığının gösterimi |
| `sonuclar/<deney>/tohum<t>/` | `turlar.csv`, `istemci_egitimi.csv`, `test_olcutleri.json`, `model.pt`, `baslangic_agirliklari.pt`, grafikler |
| `sonuclar/ozet/` | ana tablo (ortalama ± std), eşleştirilmiş karşılaştırmalar, aile bazlı recall, grafikler |

Özel anahtarlar (`anahtarlar/`, `sertifikalar/*.key`), erişim belirteçleri ve parolalar depoda ve teslim
dosyalarında **yoktur** (`.gitignore`). Depoda yalnızca açık anahtarlar (`acik_anahtarlar/*.pub`) ve
sertifikalar (`*.crt`) bulunur; özel anahtarlar `calistir/sertifika_uret.sh` ve
`calistir/anahtar_uret.sh` ile her kurulumda yeniden üretilir.

## Yapay zekâ araçlarının kullanımı

Projede Anthropic'in Claude Code aracı (Claude Opus modeli) kullanılmıştır. Araç; kodun yazılmasında
(`fedids/`, `scripts/`, `calistir/`), sertifika ve anahtar üretim betiklerinde, deneylerin
otomasyonunda, paket kaydı analizinde, istatistiksel özetin ve grafiklerin hazırlanmasında, bu
README'nin ve raporun taslağının yazılmasında kullanılmıştır. Proje ekibi gereksinimleri belirlemiş,
kodu ve deney düzenini adım adım inceleyip anlamış, prova koşularıyla resmî sonuçların birebir
tekrarlandığını doğrulamış, paket kayıtlarını Wireshark'ta ve sertifikaları openssl ile incelemiş,
sonuçları yorumlamış ve raporu gözden geçirmiştir. Sürüm denetimi ve depo yönetimi ekip tarafından
yapılmıştır.
