#!/usr/bin/env python3
"""Kaydedilmiş bir modeli (model.pt) herhangi bir CSV dosyası üzerinde değerlendirir.

Savunmada verilecek yeni test verisi için yazıldı. Eğitimdeki ön işlemenin
AYNISI uygulanır, aksi halde model başka bir "girdi dili" görür:
  * 39 özellik, ortak_yapilandirma.json'daki sırayla (sütunlar adla seçilir)
  * ortak mean/scale ile z-skor ölçekleme (yeniden HESAPLANMAZ)
  * sample_id, attack_type, label modele girmez
  * karar kuralı: logit >= 0  <=>  sigmoid(logit) >= 0.5  -> Saldırı (1)

Kabul edilen biçimler:
  * Ortak paket biçimi: 39 özellik + label (0/1) [+ attack_type] [+ sample_id]
  * Ham CICIoT2023 biçimi: 39 özellik + "Label" (BENIGN / saldırı adı) sütunu
  * Etiketsiz dosya: yalnızca tahmin dağılımı basılır

Kullanım:
  python scripts/degerlendir.py VERI.csv
  python scripts/degerlendir.py VERI.csv --model sonuclar/e6_z100/tohum42/model.pt
  python scripts/degerlendir.py VERI.csv --cikti sonuclar/yeni_test/tahminler.csv
"""
import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import torch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from fedids.model import MLP  # noqa: E402
from fedids.olcutler import olcut_hesapla  # noqa: E402
from fedids.ortak import PROJE_KOKU, olcekle, yapilandirma  # noqa: E402

VARSAYILAN_MODEL = PROJE_KOKU / "sonuclar" / "e3" / "tohum42" / "model.pt"


def etiketleri_hazirla(df: pd.DataFrame) -> pd.DataFrame:
    """label (0/1) ve attack_type sütunlarını, hangi biçimde gelirse gelsin, hazırlar."""
    if "label" not in df.columns and "Label" in df.columns:
        # Ham CICIoT2023: Label sütununda saldırının adı yazar.
        df["attack_type"] = df["Label"].astype(str).str.upper()
        df["label"] = (df["attack_type"] != "BENIGN").astype(int)
        print("Ham CICIoT2023 biçimi algılandı: Label != BENIGN -> Saldırı (1)")
    if "label" in df.columns and not pd.api.types.is_numeric_dtype(df["label"]):
        sys.exit("HATA: 'label' sütunu 0/1 olmalı; içinde sayı olmayan değerler var.")
    return df


def bozuk_satirlari_at(df: pd.DataFrame, ozellikler: list[str]) -> pd.DataFrame:
    """Sonsuz ya da eksik değer içeren satırları atar ve kaç tane atıldığını söyler."""
    X = df[ozellikler].apply(pd.to_numeric, errors="coerce")
    iyi = np.isfinite(X.to_numpy(dtype=np.float64)).all(axis=1)
    if (~iyi).any():
        print(f"UYARI: {int((~iyi).sum())} satır sonsuz/eksik değer içeriyor, değerlendirmeden çıkarıldı.")
    return df[iyi].reset_index(drop=True)


def aile_tablosu(df: pd.DataFrame) -> pd.DataFrame:
    """Saldırı ailesi başına recall: gerçek saldırıların kaçı yakalandı?"""
    s = df[df["label"] == 1].copy()
    s["aile"] = s["attack_type"].astype(str).str.split("-").str[0]
    t = s.groupby("aile").agg(sayi=("label", "size"), yakalanan=("tahmin", "sum"))
    t["kacirilan"] = t["sayi"] - t["yakalanan"]
    t["recall"] = (t["yakalanan"] / t["sayi"]).round(3)
    return t.sort_values("sayi", ascending=False)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("veri", type=Path, help="değerlendirilecek CSV dosyası")
    ap.add_argument("--model", type=Path, default=VARSAYILAN_MODEL,
                    help=f"model ağırlıkları (varsayılan: {VARSAYILAN_MODEL.relative_to(PROJE_KOKU)})")
    ap.add_argument("--cikti", type=Path, help="satır satır tahminlerin yazılacağı CSV (isteğe bağlı)")
    args = ap.parse_args()

    cfg = yapilandirma()
    ozellikler = cfg["preprocessing"]["features"]

    # 1) Veriyi oku ve denetle
    df = etiketleri_hazirla(pd.read_csv(args.veri))
    eksik = [f for f in ozellikler if f not in df.columns]
    if eksik:
        sys.exit(f"HATA: {len(eksik)} özellik sütunu yok: {eksik}")
    df = bozuk_satirlari_at(df, ozellikler)
    print(f"Veri : {args.veri}  ({len(df)} kayıt)")

    # 2) Eğitimdeki ön işlemenin aynısı: ortak ölçekleme, 39 özellik, aynı sıra
    X = olcekle(df, cfg)

    # 3) Modeli yükle ve tahmin et
    model = MLP(len(ozellikler))
    model.load_state_dict(torch.load(args.model, weights_only=True))
    model.eval()
    with torch.no_grad():
        logit = model(torch.from_numpy(X)).squeeze(1).numpy()
    df["logit"] = logit
    df["tahmin"] = (logit >= 0).astype(int)
    print(f"Model: {args.model}\n")

    # 4) Sonuçlar
    if "label" not in df.columns:
        n1 = int(df["tahmin"].sum())
        print(f"Etiket sütunu yok; yalnızca tahminler: {n1} Saldırı, {len(df) - n1} Normal")
    else:
        y = df["label"].to_numpy(dtype=np.float32)
        o = olcut_hesapla(y, logit)
        print(f"Gerçek dağılım: {int((y == 0).sum())} Normal, {int((y == 1).sum())} Saldırı\n")
        print(f"  Accuracy      {o['accuracy']:.4f}")
        print(f"  Precision     {o['precision']:.4f}")
        print(f"  Attack Recall {o['attack_recall']:.4f}")
        print(f"  F1            {o['f1']:.4f}")
        print(f"  FPR           {o['fpr']:.4f}\n")
        print("Karışıklık matrisi      tahmin Normal   tahmin Saldırı")
        print(f"  gerçek Normal       {o['tn']:>12}   {o['fp']:>14}")
        print(f"  gerçek Saldırı      {o['fn']:>12}   {o['tp']:>14}")
        if "attack_type" in df.columns and o["tp"] + o["fn"] > 0:
            print("\nSaldırı ailesine göre recall:")
            print(aile_tablosu(df).to_string())

    if args.cikti:
        args.cikti.parent.mkdir(parents=True, exist_ok=True)
        sutunlar = [c for c in ("sample_id", "attack_type", "label") if c in df.columns]
        df[sutunlar + ["logit", "tahmin"]].to_csv(args.cikti, index=False)
        print(f"\nTahminler yazıldı: {args.cikti}")


if __name__ == "__main__":
    main()
