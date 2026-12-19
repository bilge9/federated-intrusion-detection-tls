#!/usr/bin/env python3
"""E1 — Merkezi MLP eğitimi (Aşama A).

Tüm train.csv (40.000 kayıt) tek yerde: Adam, lr 0.001, batch 128, 10 epoch.
  * Her epoch: eğitim kaybı + doğrulama (val.csv) kaybı ve ölçütleri kaydedilir.
  * Model seçimi YAPILMAZ: 10. epoch sonundaki model kullanılır (sabit bütçe).
    Böylece test kümesine hiç bakılmadan karar verilmiş olur; val yalnızca izleme içindir.
  * Test kümesi yalnızca en sonda, bir kez değerlendirilir.

Kullanım:  python scripts/e1_merkezi.py [--tohum 42]
Çıktı:     sonuclar/e1/tohum42/{model.pt, gecmis.csv, test_olcutleri.json,
                                 karisiklik_matrisi.png, ogrenme_egrisi.png}
"""
import argparse
import json
import sys
import time
from pathlib import Path

import pandas as pd
import torch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from fedids.model import MLP, bir_epoch_egit, tahmin_et, veri_yukleyici  # noqa: E402
from fedids.olcutler import egri_ciz, karisiklik_matrisi_ciz, olcut_hesapla  # noqa: E402
from fedids.ortak import SONUC_KOKU, Xy, ortak_bolum_df, tohum_ayarla, yapilandirma  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tohum", type=int, default=42)
    args = ap.parse_args()

    cfg = yapilandirma()
    ayar = cfg["central_training"]
    tohum_ayarla(args.tohum)
    cikti = SONUC_KOKU / "e1" / f"tohum{args.tohum}"
    cikti.mkdir(parents=True, exist_ok=True)

    X_tr, y_tr = Xy(ortak_bolum_df("train", cfg), cfg)
    X_va, y_va = Xy(ortak_bolum_df("val", cfg), cfg)
    X_te, y_te = Xy(ortak_bolum_df("test", cfg), cfg)

    model = MLP(cfg["preprocessing"]["input_dim"])
    torch.save(model.state_dict(), cikti / "baslangic_agirliklari.pt")
    optimizer = torch.optim.Adam(model.parameters(), lr=ayar["learning_rate"])
    yukleyici = veri_yukleyici(X_tr, y_tr, ayar["batch_size"], karistir=True, tohum=args.tohum)

    print(f"E1 merkezi eğitim | tohum {args.tohum} | {ayar}")
    gecmis = []
    t0 = time.perf_counter()
    for epoch in range(1, ayar["epochs"] + 1):
        egitim_kaybi = bir_epoch_egit(model, yukleyici, optimizer)
        val_kaybi, val_logit = tahmin_et(model, X_va, y_va)
        o = olcut_hesapla(y_va, val_logit)
        gecmis.append({"epoch": epoch, "egitim_kaybi": egitim_kaybi, "val_kaybi": val_kaybi,
                       **{f"val_{k}": v for k, v in o.items()}})
        print(f"  epoch {epoch:2d} | eğitim kaybı {egitim_kaybi:.4f} | val kaybı {val_kaybi:.4f} "
              f"| val acc {o['accuracy']:.4f} F1 {o['f1']:.4f} FPR {o['fpr']:.4f}")
    egitim_suresi = time.perf_counter() - t0

    torch.save(model.state_dict(), cikti / "model.pt")
    pd.DataFrame(gecmis).to_csv(cikti / "gecmis.csv", index=False)

    # --- Nihai değerlendirme: test kümesi, tek sefer ---
    test_kaybi, test_logit = tahmin_et(model, X_te, y_te)
    t = olcut_hesapla(y_te, test_logit)
    sonuc = {"deney": "E1", "tohum": args.tohum, "egitim_suresi_sn": round(egitim_suresi, 3),
             "test_kaybi": test_kaybi, **t, "ayarlar": ayar}
    with open(cikti / "test_olcutleri.json", "w", encoding="utf-8") as f:
        json.dump(sonuc, f, indent=2, ensure_ascii=False)

    karisiklik_matrisi_ciz(t, f"E1 Merkezi MLP — test (tohum {args.tohum})",
                           cikti / "karisiklik_matrisi.png")
    df = pd.DataFrame(gecmis)
    egri_ciz(df.epoch, {"Eğitim kaybı": df.egitim_kaybi, "Doğrulama kaybı": df.val_kaybi},
             "Epoch", "BCE kaybı", f"E1 öğrenme eğrisi (tohum {args.tohum})",
             cikti / "ogrenme_egrisi.png")

    print(f"\nEğitim süresi: {egitim_suresi:.2f} sn")
    print("TEST: " + " | ".join(f"{k} {t[k]:.4f}" for k in
                                 ("accuracy", "precision", "attack_recall", "f1", "fpr")))
    print(f"Karışıklık: TN {t['tn']}  FP {t['fp']}  FN {t['fn']}  TP {t['tp']}")
    print(f"Yazıldı: {cikti}")


if __name__ == "__main__":
    main()
