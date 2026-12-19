"""ServerApp: koordinatör sunucu.

  * Başlangıç modelini (tohuma bağlı) oluşturur ve kaydeder.
  * Her turda 4 istemciden güncellemeleri toplar ve FedAvg ile birleştirir
    (istemcilerin eğitim örneği sayılarıyla ağırlıklı).
  * val.csv ve test.csv YALNIZCA burada durur; her turdan sonra ortak model
    merkezi olarak değerlendirilir. Model/savunma seçimi için test kullanılmaz:
    nihai model her zaman son turun modelidir.

Deneyin ayarları run config'ten gelir (pyproject.toml [tool.flwr.app.config],
`flwr run --run-config` ile değiştirilebilir).
"""
import json
import time
from pathlib import Path

import numpy as np
import pandas as pd
import torch
from flwr.app import ArrayRecord, ConfigRecord, Context, MetricRecord
from flwr.serverapp import Grid, ServerApp
from flwr.serverapp.strategy import FedAvg, FedMedian

from fedids.model import MLP, tahmin_et
from fedids.olcutler import egri_ciz, karisiklik_matrisi_ciz, olcut_hesapla
from fedids.ortak import Xy, ortak_bolum_df, tohum_ayarla, yapilandirma

app = ServerApp()


class IstemciKaydi:
    """Herhangi bir stratejiye eklenen kayıt katmanı (birleştirmeyi DEĞİŞTİRMEZ).

    Her turda her istemci için: bildirdiği örnek sayısı ve eğitim kaybı, ayrıca
    güncellemesinin o turdaki tüm güncellemelerin koordinat bazlı medyanına olan
    L2 uzaklığı. Bu uzaklık, zehirli istemcinin diğerlerinden ne kadar saptığını
    gösteren bir tanı ölçüsüdür; savunmada kullanılmaz.
    istemci_no istemcinin kendi beyanıdır; sunucunun güvendiği kimlik node_id'dir.
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.istemci_kayitlari = []
        self.birlestirme_sureleri = []

    def aggregate_train(self, server_round, replies):
        replies = [m for m in replies if m.has_content()]
        vektorler = [np.concatenate([a.numpy().ravel() for a in m.content["arrays"].values()])
                     for m in replies]
        medyan = np.median(np.stack(vektorler), axis=0) if vektorler else None
        for m, v in zip(replies, vektorler):
            met = m.content["metrics"]
            self.istemci_kayitlari.append({
                "tur": server_round, "node_id": m.metadata.src_node_id,
                "istemci_no": int(met["istemci-no"]),
                "num_examples": int(met["num-examples"]),
                "train_loss": float(met["train-loss"]),
                "medyana_uzaklik": float(np.linalg.norm(v - medyan)),
            })
        t = time.perf_counter()
        sonuc = super().aggregate_train(server_round, replies)
        self.birlestirme_sureleri.append(time.perf_counter() - t)   # savunmanın hesaplama maliyeti
        return sonuc


class KayitliFedAvg(IstemciKaydi, FedAvg):
    """FedAvg: örnek sayısıyla ağırlıklı ortalama (E2-E5)."""


class KayitliFedMedian(IstemciKaydi, FedMedian):
    """Savunma (E6): koordinat bazlı medyan. 4 istemcide her koordinat için ortadaki
    iki değerin ortalaması alınır; tek bir aykırı istemci sonucu sınırsız kaydıramaz."""


STRATEJILER = {"fedavg": KayitliFedAvg, "fedmedian": KayitliFedMedian}


@app.main()
def main(grid: Grid, context: Context) -> None:
    rc = context.run_config
    deney, tohum = str(rc["deney"]), int(rc["tohum"])
    tur_sayisi = int(rc["num-server-rounds"])
    cikti = Path(str(rc["sonuc-klasoru"])) / deney.lower() / f"tohum{tohum}"
    cikti.mkdir(parents=True, exist_ok=True)

    tohum_ayarla(tohum)
    cfg = yapilandirma(Path(str(rc["veri-koku"])))
    X_va, y_va = Xy(ortak_bolum_df("val", cfg, Path(str(rc["veri-koku"]))), cfg)
    X_te, y_te = Xy(ortak_bolum_df("test", cfg, Path(str(rc["veri-koku"]))), cfg)

    # Başlangıç ağırlıkları: tohuma bağlı, kayda alınır (föy: "başlangıç ağırlıkları kayıt altına alınacak")
    model = MLP(cfg["preprocessing"]["input_dim"])
    torch.save(model.state_dict(), cikti / "baslangic_agirliklari.pt")

    tur_kayitlari = []

    def merkezi_degerlendir(tur: int, arrays: ArrayRecord) -> MetricRecord:
        """Her turun sonunda ortak modeli sunucudaki val ve test kümelerinde ölçer."""
        model.load_state_dict(arrays.to_torch_state_dict())
        val_kaybi, val_logit = tahmin_et(model, X_va, y_va)
        test_kaybi, test_logit = tahmin_et(model, X_te, y_te)
        v, t = olcut_hesapla(y_va, val_logit), olcut_hesapla(y_te, test_logit)
        tur_kayitlari.append({"tur": tur, "zaman_sn": time.perf_counter() - t0,
                              "val_kaybi": val_kaybi, **{f"val_{k}": x for k, x in v.items()},
                              "test_kaybi": test_kaybi, **{f"test_{k}": x for k, x in t.items()}})
        print(f"[sunucu] tur {tur:2d} | val kaybı {val_kaybi:.4f} acc {v['accuracy']:.4f} "
              f"F1 {v['f1']:.4f} FPR {v['fpr']:.4f}", flush=True)
        return MetricRecord({"val_loss": val_kaybi, "val_f1": v["f1"]})

    strateji_adi = str(rc["strateji"]).lower()
    strateji = STRATEJILER[strateji_adi](
        fraction_train=1.0,       # her turda tüm istemciler
        fraction_evaluate=0.0,    # istemci tarafı değerlendirme yok; değerlendirme sunucuda
        min_train_nodes=4,
        min_available_nodes=4,    # 4 istemci bağlanmadan eğitim başlamaz
    )
    egitim_ayari = ConfigRecord({
        "lr": float(rc["lr"]), "batch-size": int(rc["batch-size"]),
        "local-epochs": int(rc["local-epochs"]), "tohum": tohum,
    })

    print(f"[sunucu] {deney} | tohum {tohum} | senaryo {rc['senaryo']} | strateji {strateji_adi} | {tur_sayisi} tur", flush=True)
    t0 = time.perf_counter()
    sonuc = strateji.start(
        grid=grid,
        initial_arrays=ArrayRecord(model.state_dict()),
        num_rounds=tur_sayisi,
        train_config=egitim_ayari,
        evaluate_fn=merkezi_degerlendir,
    )
    sure = time.perf_counter() - t0

    # --- Kayıtlar ---
    torch.save(sonuc.arrays.to_torch_state_dict(), cikti / "model.pt")
    turlar = pd.DataFrame(tur_kayitlari)
    turlar.to_csv(cikti / "turlar.csv", index=False)
    pd.DataFrame(strateji.istemci_kayitlari).to_csv(cikti / "istemci_egitimi.csv", index=False)

    son = turlar.iloc[-1]
    test = {k.removeprefix("test_"): son[k] for k in turlar.columns if k.startswith("test_")}
    test = {k: (int(x) if k in ("tp", "tn", "fp", "fn") else float(x)) for k, x in test.items()}
    with open(cikti / "test_olcutleri.json", "w", encoding="utf-8") as f:
        json.dump({"deney": deney, "tohum": tohum, "senaryo": str(rc["senaryo"]),
                   "strateji": strateji_adi, "tur_sayisi": tur_sayisi,
                   "toplam_sure_sn": round(sure, 3),
                   "birlestirme_sure_ort_ms": round(1000 * float(np.mean(strateji.birlestirme_sureleri)), 3),
                   "test_kaybi": test.pop("kaybi"), **test,
                   "run_config": {k: rc[k] for k in rc}}, f, indent=2, ensure_ascii=False)

    karisiklik_matrisi_ciz(test, f"{deney} — test, tur {tur_sayisi} (tohum {tohum})",
                           cikti / "karisiklik_matrisi.png")
    egri_ciz(turlar.tur, {"Doğrulama kaybı": turlar.val_kaybi, "Test kaybı": turlar.test_kaybi},
             "Tur", "BCE kaybı", f"{deney} kayıp eğrisi (tohum {tohum})", cikti / "kayip_egrisi.png")
    egri_ciz(turlar.tur, {"Val F1": turlar.val_f1, "Val Attack Recall": turlar.val_attack_recall,
                          "Val FPR": turlar.val_fpr},
             "Tur", "Değer", f"{deney} doğrulama ölçütleri (tohum {tohum})", cikti / "olcut_egrisi.png")

    print(f"[sunucu] Bitti: {sure:.1f} sn | TEST acc {test['accuracy']:.4f} P {test['precision']:.4f} "
          f"R {test['attack_recall']:.4f} F1 {test['f1']:.4f} FPR {test['fpr']:.4f}", flush=True)
    print(f"[sunucu] Yazıldı: {cikti}", flush=True)
