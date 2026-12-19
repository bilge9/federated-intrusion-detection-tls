#!/usr/bin/env python3
"""train.csv'yi 4 istemciye böler (IID, Non-IID) ve 1 numaralı istemci için
zehirlenmiş (etiket değiştirilmiş) kopyalar üretir.

Yalnızca ortak paketteki train.csv bölünür; val.csv ve test.csv sunucuda kalır.

Çıktı düzeni (istemci_verileri/ altında):
  iid/tohum42/istemci{1..4}.csv           her istemciye 5000 Normal + 5000 Saldırı
  noniid/tohum42/istemci{1..4}.csv        Normal oranı %20/%40/%60/%80, her istemci 10000 kayıt
  iid_zehir30/tohum42/istemci1.csv        IID istemci 1'in Saldırı kayıtlarının %30'u -> Normal
  iid_zehir30/tohum42/istemci{2..4}.csv   (IID dosyalarına sembolik bağ: aynı bölüştürme)
  iid_zehir30/tohum42/zehirlenen_ornekler.csv   etiketi değiştirilen sample_id listesi
  ozet.csv, manifest.json                 kayıt/sınıf sayıları ve SHA-256 değerleri

Aynı tohumda temiz, zehirli ve savunmalı koşular AYNI bölüştürmeyi kullanır
(föy kuralı): zehirli senaryolar IID bölüştürmesinin üzerine kurulur.

Kullanım:  python scripts/bolustur.py            # tohum 42, 43, 44
           python scripts/bolustur.py --tohumlar 42
"""
import argparse
import hashlib
import json
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from fedids.ortak import ISTEMCI_VERI_KOKU, ortak_bolum_df, yapilandirma  # noqa: E402

ISTEMCI_SAYISI = 4
NONIID_NORMAL_SAYILARI = [2000, 4000, 6000, 8000]  # istemci 1..4; her istemci 10000 kayıt
ZEHIR_ORANLARI = [30, 60, 100]                       # yüzde
KOTU_ISTEMCI = 1


def sha256(yol: Path) -> str:
    return hashlib.sha256(yol.read_bytes()).hexdigest()


def iid_bol(df: pd.DataFrame, rng: np.random.Generator) -> list[pd.DataFrame]:
    """Her sınıfı karıştırıp 4 eşit parçaya böler -> her istemci 5000/5000."""
    parcalar = [[] for _ in range(ISTEMCI_SAYISI)]
    for sinif in (0, 1):
        idx = rng.permutation(df.index[df["label"] == sinif].to_numpy())
        for k, p in enumerate(np.array_split(idx, ISTEMCI_SAYISI)):
            parcalar[k].append(p)
    return [df.loc[rng.permutation(np.concatenate(p))] for p in parcalar]


def noniid_bol(df: pd.DataFrame, rng: np.random.Generator) -> list[pd.DataFrame]:
    """İstemci k'ya NONIID_NORMAL_SAYILARI[k] normal, kalanı saldırı olacak şekilde böler."""
    normal = rng.permutation(df.index[df["label"] == 0].to_numpy())
    saldiri = rng.permutation(df.index[df["label"] == 1].to_numpy())
    saldiri_sayilari = [10000 - n for n in NONIID_NORMAL_SAYILARI]
    assert sum(NONIID_NORMAL_SAYILARI) == len(normal)
    assert sum(saldiri_sayilari) == len(saldiri)
    sonuc, i_n, i_s = [], 0, 0
    for n_norm, n_sal in zip(NONIID_NORMAL_SAYILARI, saldiri_sayilari):
        p = np.concatenate([normal[i_n:i_n + n_norm], saldiri[i_s:i_s + n_sal]])
        i_n, i_s = i_n + n_norm, i_s + n_sal
        sonuc.append(df.loc[rng.permutation(p)])
    return sonuc


def yaz(parcalar: list[pd.DataFrame], klasor: Path) -> None:
    klasor.mkdir(parents=True, exist_ok=True)
    for k, p in enumerate(parcalar, start=1):
        p.to_csv(klasor / f"istemci{k}.csv", index=False)


def zehirle(temiz: pd.DataFrame, oran: int, rng: np.random.Generator):
    """Saldırı (1) etiketli kayıtların oran%'ini Normal (0) yapar.

    Saldırı kayıtları tek bir rastgele sırayla dizilir, ilk %oran'ı çevrilir;
    böylece %30 ⊂ %60 ⊂ %100 (iç içe) olur ve şiddetler doğrudan karşılaştırılabilir.
    """
    saldiri_idx = rng.permutation(temiz.index[temiz["label"] == 1].to_numpy())
    n = round(len(saldiri_idx) * oran / 100)
    cevrilen = saldiri_idx[:n]
    zehirli = temiz.copy()
    zehirli.loc[cevrilen, "label"] = 0
    return zehirli, temiz.loc[cevrilen, ["sample_id", "attack_type"]]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tohumlar", type=int, nargs="+", default=[42, 43, 44])
    args = ap.parse_args()

    cfg = yapilandirma()
    train = ortak_bolum_df("train", cfg)
    print(f"train.csv: {len(train)} kayıt "
          f"(Normal {int((train.label == 0).sum())} / Saldırı {int((train.label == 1).sum())})")

    ozet, manifest = [], {"kaynak": "train.csv", "tohumlar": args.tohumlar, "dosyalar": {}}

    for tohum in args.tohumlar:
        # Her senaryo kendi alt-tohumundan beslenir: senaryo eklemek diğerlerini değiştirmez.
        iid = iid_bol(train, np.random.default_rng([tohum, 1]))
        noniid = noniid_bol(train, np.random.default_rng([tohum, 2]))
        yaz(iid, ISTEMCI_VERI_KOKU / "iid" / f"tohum{tohum}")
        yaz(noniid, ISTEMCI_VERI_KOKU / "noniid" / f"tohum{tohum}")

        senaryolar = {"iid": iid, "noniid": noniid}

        # Zehirleme yalnızca IID'nin 1. istemcisine; sıra tüm oranlar için aynı.
        for oran in ZEHIR_ORANLARI:
            ad = f"iid_zehir{oran}"
            klasor = ISTEMCI_VERI_KOKU / ad / f"tohum{tohum}"
            klasor.mkdir(parents=True, exist_ok=True)
            zehirli, cevrilen = zehirle(iid[KOTU_ISTEMCI - 1], oran, np.random.default_rng([tohum, 3]))
            zehirli.to_csv(klasor / f"istemci{KOTU_ISTEMCI}.csv", index=False)
            cevrilen.to_csv(klasor / "zehirlenen_ornekler.csv", index=False)
            for k in range(1, ISTEMCI_SAYISI + 1):
                if k == KOTU_ISTEMCI:
                    continue
                bag = klasor / f"istemci{k}.csv"
                if bag.is_symlink() or bag.exists():
                    bag.unlink()
                os.symlink(Path("..") / ".." / "iid" / f"tohum{tohum}" / f"istemci{k}.csv", bag)
            senaryolar[ad] = [zehirli] + iid[1:]

        for ad, parcalar in senaryolar.items():
            for k, p in enumerate(parcalar, start=1):
                yol = ISTEMCI_VERI_KOKU / ad / f"tohum{tohum}" / f"istemci{k}.csv"
                n0, n1 = int((p.label == 0).sum()), int((p.label == 1).sum())
                ozet.append({"senaryo": ad, "tohum": tohum, "istemci": k, "toplam": len(p),
                             "normal_0": n0, "saldiri_1": n1,
                             "normal_orani": round(n0 / len(p), 4)})
                manifest["dosyalar"][str(yol.relative_to(ISTEMCI_VERI_KOKU))] = sha256(yol)

        # Güvenlik denetimi: aynı senaryoda istemciler ayrık olmalı ve train'i tam kapsamalı.
        for ad in ("iid", "noniid"):
            ids = np.concatenate([p.sample_id.to_numpy() for p in senaryolar[ad]])
            assert len(ids) == len(set(ids)) == len(train), f"{ad}: çakışan/eksik kayıt!"

    ozet_df = pd.DataFrame(ozet)
    ozet_df.to_csv(ISTEMCI_VERI_KOKU / "ozet.csv", index=False)
    with open(ISTEMCI_VERI_KOKU / "manifest.json", "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2, ensure_ascii=False)

    print(f"\nTohum {args.tohumlar[0]} için istemci dağılımı:")
    print(ozet_df[ozet_df.tohum == args.tohumlar[0]].drop(columns="tohum").to_string(index=False))
    print(f"\nYazıldı: {ISTEMCI_VERI_KOKU}")


if __name__ == "__main__":
    main()
