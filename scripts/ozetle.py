#!/usr/bin/env python3
"""Tüm deney sonuçlarını özetler: tablolar, anlamlılık değerlendirmesi ve grafikler.

Girdi : sonuclar/<deney>/tohum<T>/{test_olcutleri.json, turlar.csv, istemci_egitimi.csv, model.pt}
Çıktı : sonuclar/ozet/
    ana_tablo.csv / .md        her deney için ortalama ± std (tohum 42/43/44)
    karsilastirma.csv / .md    zehirleme etkisi ve savunma etkisi: eşleştirilmiş farklar
    saldiri_turu_recall.csv    saldırı ailesine göre Attack Recall (zehirleme hangi saldırıları gizliyor?)
    noniid_dagilim.md          istemci başına kayıt/sınıf sayıları
    *.png                      grafikler

Anlamlılık ölçütü (föy: "fark tohumlar arası değişkenlikten büyük mü?"):
  Aynı tohum = aynı bölüştürme ve aynı başlangıç modeli olduğundan koşular tohum bazında
  EŞLEŞTİRİLMİŞTİR. Her tohum için fark d_t = ölçüt(zehirli) - ölçüt(temiz) hesaplanır.
  Etki, |ortalama(d)| > 2 x std(temiz ölçüt, tohumlar arası) ise "değişkenlikten büyük" sayılır;
  ayrıca eşleştirilmiş t-testi (n=3, düşük güç — yorumlarken dikkat) raporlanır.
Test kümesi yalnızca raporlama içindir; hiçbir seçim test sonucuna göre yapılmaz.

Kullanım: python scripts/ozetle.py
"""
import json
import warnings
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import torch  # noqa: E402
from scipy import stats  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from fedids.model import MLP, tahmin_et  # noqa: E402
from fedids.ortak import ISTEMCI_VERI_KOKU, SONUC_KOKU, Xy, ortak_bolum_df, yapilandirma  # noqa: E402

OLCUTLER = ["accuracy", "precision", "attack_recall", "f1", "fpr", "test_kaybi"]
ETIKET = {"accuracy": "Accuracy", "precision": "Precision", "attack_recall": "Attack Recall",
          "f1": "F1", "fpr": "FPR", "test_kaybi": "Test kaybı"}
SIRA = ["E1", "E2", "E3", "E4", "E5_z30", "E5_z60", "E5_z100", "E6_z0", "E6_z30", "E6_z60", "E6_z100"]
ACIKLAMA = {
    "E1": "Merkezi", "E2": "IID, şifresiz, FedAvg", "E3": "IID, TLS, FedAvg",
    "E4": "Non-IID, TLS, FedAvg",
    "E5_z30": "IID, TLS, istemci1 %30 zehir, FedAvg", "E5_z60": "IID, TLS, istemci1 %60 zehir, FedAvg",
    "E5_z100": "IID, TLS, istemci1 %100 zehir, FedAvg",
    "E6_z0": "IID, TLS, zehir yok, FedMedian", "E6_z30": "IID, TLS, %30 zehir, FedMedian",
    "E6_z60": "IID, TLS, %60 zehir, FedMedian", "E6_z100": "IID, TLS, %100 zehir, FedMedian",
}
OZET = SONUC_KOKU / "ozet"


def sonuclari_oku() -> pd.DataFrame:
    satirlar = []
    for j in sorted(SONUC_KOKU.glob("*/tohum*/test_olcutleri.json")):
        d = json.loads(j.read_text(encoding="utf-8"))
        satirlar.append({
            "deney": d["deney"], "tohum": d["tohum"], "klasor": str(j.parent),
            **{k: d[k] for k in OLCUTLER}, **{k: d[k] for k in ("tp", "tn", "fp", "fn")},
            "sure_sn": d.get("toplam_sure_sn", d.get("egitim_suresi_sn")),
            "birlestirme_ms": d.get("birlestirme_sure_ort_ms"),
        })
    df = pd.DataFrame(satirlar)
    df["deney"] = pd.Categorical(df["deney"], [s for s in SIRA if s in set(df.deney)], ordered=True)
    return df.sort_values(["deney", "tohum"])


def ms(seri: pd.Series, basamak=4) -> str:
    if len(seri) == 1:
        return f"{seri.iloc[0]:.{basamak}f}"
    return f"{seri.mean():.{basamak}f} ± {seri.std(ddof=1):.{basamak}f}"


def ana_tablo(df: pd.DataFrame) -> pd.DataFrame:
    satirlar = []
    for deney, g in df.groupby("deney", observed=True):
        satirlar.append({"Deney": deney, "Düzen": ACIKLAMA.get(deney, ""), "n": len(g),
                         **{ETIKET[k]: ms(g[k]) for k in OLCUTLER},
                         "Süre (sn)": ms(g.sure_sn, 1),
                         "Birleştirme (ms/tur)": ms(g.birlestirme_ms.dropna(), 2) if g.birlestirme_ms.notna().any() else "—"})
    return pd.DataFrame(satirlar)


def eslestirilmis(df: pd.DataFrame, a: str, b: str, ad: str) -> list[dict]:
    """b - a farkını tohum bazında eşleştirerek hesaplar."""
    A = df[df.deney == a].set_index("tohum")
    B = df[df.deney == b].set_index("tohum")
    ortak = sorted(set(A.index) & set(B.index))
    if len(ortak) < 2:
        return []
    sonuc = []
    for k in ("attack_recall", "f1", "fpr", "accuracy", "test_kaybi"):
        d = B.loc[ortak, k].to_numpy() - A.loc[ortak, k].to_numpy()
        temel_std = A.loc[ortak, k].std(ddof=1)
        # Ölçütler sayıma dayalı olduğundan çözünürlükleri sınırlıdır: test kümesinde 2500 saldırı
        # ve 2500 normal kayıt var -> Recall/FPR'de tek örnek = 0.0004. Tohumlar arası std 0 çıksa
        # bile 1-2 örneklik fark "anlamlı" sayılmamalı. Eşik: max(2 x tohum std, 2 test örneği).
        cozunurluk = {"attack_recall": 1 / 2500, "fpr": 1 / 2500, "accuracy": 1 / 5000,
                      "f1": 1 / 5000, "test_kaybi": 0.0}[k]
        esik = max(2 * temel_std, 2 * cozunurluk)
        ornek = {"attack_recall": 2500, "fpr": 2500, "accuracy": 5000}.get(k)
        with np.errstate(all="ignore"), warnings.catch_warnings():
            warnings.simplefilter("ignore")
            t = (stats.ttest_rel(B.loc[ortak, k], A.loc[ortak, k])
                 if np.std(d) > 1e-12 else None)
        sonuc.append({
            "karşılaştırma": ad, "temel": a, "karşı": b, "ölçüt": ETIKET[k], "n": len(ortak),
            "fark_ort": d.mean(), "fark_std": d.std(ddof=1),
            "fark_örnek_sayısı": None if ornek is None else round(d.mean() * ornek, 1),
            "temel_tohum_std": temel_std, "eşik": esik,
            "anlamlı": bool(abs(d.mean()) > esik),
            "t": None if t is None else round(float(t.statistic), 2),
            "p": None if t is None else round(float(t.pvalue), 4),
        })
    return sonuc


def saldiri_ailesi(t: str) -> str:
    if t == "BENIGN": return "Normal"
    if t.startswith("DDOS"): return "DDoS"
    if t.startswith("DOS"): return "DoS"
    if t.startswith("MIRAI"): return "Mirai"
    if t.startswith("RECON") or t == "VULNERABILITYSCAN": return "Recon"
    if "SPOOFING" in t: return "Spoofing"
    if "BRUTEFORCE" in t: return "BruteForce"
    return "Web"


def tur_bazli_recall(df: pd.DataFrame, deneyler: list[str]) -> pd.DataFrame:
    """Kayıtlı nihai modelleri test kümesinde saldırı ailesine göre değerlendirir."""
    cfg = yapilandirma()
    test = ortak_bolum_df("test", cfg)
    X, y = Xy(test, cfg)
    aile = test.attack_type.map(saldiri_ailesi).to_numpy()
    satirlar = []
    for deney in deneyler:
        for _, r in df[df.deney == deney].iterrows():
            yol = Path(r.klasor) / "model.pt"
            if not yol.exists():
                continue
            m = MLP(X.shape[1]); m.load_state_dict(torch.load(yol)); _, logit = tahmin_et(m, X, y)
            tahmin = logit >= 0
            for a in ["DDoS", "DoS", "Mirai", "Recon", "Spoofing", "Web", "BruteForce"]:
                maske = aile == a
                if maske.sum():
                    satirlar.append({"deney": deney, "tohum": r.tohum, "aile": a,
                                     "n": int(maske.sum()), "recall": float(tahmin[maske].mean())})
    return pd.DataFrame(satirlar)


def grafik_zehir(df: pd.DataFrame):
    oranlar = [0, 30, 60, 100]
    avg = ["E3", "E5_z30", "E5_z60", "E5_z100"]
    med = ["E6_z0", "E6_z30", "E6_z60", "E6_z100"]
    fig, eksenler = plt.subplots(1, 3, figsize=(13, 3.8))
    for ax, k in zip(eksenler, ["attack_recall", "f1", "fpr"]):
        for ad, liste, renk in (("FedAvg", avg, "#d1495b"), ("FedMedian (savunma)", med, "#2e86ab")):
            ort = [df[df.deney == d][k].mean() for d in liste]
            std = [df[df.deney == d][k].std(ddof=1) for d in liste]
            ax.errorbar(oranlar, ort, yerr=std, marker="o", capsize=4, label=ad, color=renk)
        ax.set_xticks(oranlar, [f"%{o}" for o in oranlar])
        ax.set_xlabel("İstemci 1'de Saldırı→Normal çevrilen oran")
        ax.set_title(f"Test {ETIKET[k]} (ort ± std, 3 tohum)", fontsize=10)
        ax.grid(alpha=0.3)
    eksenler[0].legend()
    fig.tight_layout(); fig.savefig(OZET / "zehirleme_ve_savunma.png", dpi=150); plt.close(fig)


def grafik_turlar(df: pd.DataFrame, deneyler: list[str], ad: str, baslik: str):
    fig, eksenler = plt.subplots(1, 3, figsize=(13, 3.6))
    for deney in deneyler:
        tablolar = [pd.read_csv(Path(k) / "turlar.csv") for k in df[df.deney == deney].klasor]
        if not tablolar:
            continue
        birlesik = pd.concat(tablolar).query("tur >= 1").groupby("tur")   # 0. tur = eğitimsiz başlangıç
        for ax, k in zip(eksenler, ["val_f1", "val_attack_recall", "val_fpr"]):
            o, s = birlesik[k].mean(), birlesik[k].std(ddof=1).fillna(0)
            ax.plot(o.index, o, marker=".", label=deney)
            ax.fill_between(o.index, o - s, o + s, alpha=0.15)
    for ax, k in zip(eksenler, ["F1", "Attack Recall", "FPR"]):
        ax.set_xlabel("Tur"); ax.set_title(f"Doğrulama {k} (ort ± std)", fontsize=10); ax.grid(alpha=0.3)
        ax.set_xlim(0.5, 10.5)
    eksenler[0].legend(fontsize=8)
    fig.suptitle(baslik, fontsize=11); fig.tight_layout()
    fig.savefig(OZET / ad, dpi=150); plt.close(fig)


def grafik_uzaklik(df: pd.DataFrame, deney: str, ad: str):
    klasorler = list(df[df.deney == deney].klasor)
    if not klasorler:
        return
    ist = pd.read_csv(Path(klasorler[0]) / "istemci_egitimi.csv")
    if "medyana_uzaklik" not in ist:
        return
    fig, ax = plt.subplots(figsize=(5.8, 3.6))
    for no, g in ist.groupby("istemci_no"):
        ax.plot(g.tur, g.medyana_uzaklik, marker="o", label=f"istemci {no}" + (" (zehirli)" if no == 1 and "z0" not in deney and deney.startswith(("E5", "E6")) else ""))
    ax.set_xlabel("Tur"); ax.set_ylabel("‖güncelleme − medyan‖₂")
    ax.set_title(f"{deney}: istemci güncellemelerinin medyana uzaklığı (tohum {df[df.deney == deney].tohum.iloc[0]})", fontsize=9)
    ax.grid(alpha=0.3); ax.legend(fontsize=8); fig.tight_layout()
    fig.savefig(OZET / ad, dpi=150); plt.close(fig)


def md(df: pd.DataFrame, indeks: bool = False, basamak: int = 4) -> str:
    """Basit markdown tablo (ek paket gerektirmez)."""
    if indeks:
        df = df.reset_index()
    bicim = lambda x: (f"{x:.{basamak}f}" if isinstance(x, (float, np.floating)) and not pd.isna(x)
                       else ("" if x is None or (isinstance(x, float) and pd.isna(x)) else str(x)))
    satirlar = ["| " + " | ".join(map(str, df.columns)) + " |",
                "|" + "|".join("---" for _ in df.columns) + "|"]
    satirlar += ["| " + " | ".join(bicim(v) for v in r) + " |" for r in df.itertuples(index=False)]
    return "\n".join(satirlar)


def main():
    OZET.mkdir(parents=True, exist_ok=True)
    df = sonuclari_oku()
    df.to_csv(OZET / "tum_kosular.csv", index=False)

    tablo = ana_tablo(df)
    tablo.to_csv(OZET / "ana_tablo.csv", index=False)
    (OZET / "ana_tablo.md").write_text(md(tablo), encoding="utf-8")
    print("\n=== Ana tablo (test kümesi, son tur) ===\n" + md(tablo))

    kars = []
    for z in (30, 60, 100):
        kars += eslestirilmis(df, "E3", f"E5_z{z}", f"Zehirleme etkisi %{z} (E5 - E3)")
        kars += eslestirilmis(df, f"E5_z{z}", f"E6_z{z}", f"Savunma etkisi %{z} (E6 - E5)")
    kars += eslestirilmis(df, "E3", "E6_z0", "Savunma maliyeti, temiz veri (E6_z0 - E3)")
    kars += eslestirilmis(df, "E3", "E4", "Non-IID etkisi (E4 - E3)")
    kars = pd.DataFrame(kars)
    if len(kars):
        kars.to_csv(OZET / "karsilastirma.csv", index=False)
        (OZET / "karsilastirma.md").write_text(md(kars), encoding="utf-8")
        print("\n=== Eşleştirilmiş karşılaştırmalar ===\n" + md(kars[kars["ölçüt"].isin(["Attack Recall", "F1", "FPR", "Test kaybı"])]))

    aileler = tur_bazli_recall(df, ["E3", "E5_z30", "E5_z60", "E5_z100", "E6_z100", "E4"])
    if len(aileler):
        piv = aileler.groupby(["deney", "aile"], observed=True).recall.mean().unstack("aile")
        piv = piv[[c for c in ["DDoS", "DoS", "Mirai", "Recon", "Spoofing", "Web", "BruteForce"] if c in piv]]
        n = aileler.drop_duplicates("aile").set_index("aile").n
        piv = piv.astype(object)
        piv.loc["(test örnek sayısı)"] = [str(int(v)) for v in n.reindex(piv.columns)]
        piv.to_csv(OZET / "saldiri_turu_recall.csv")
        (OZET / "saldiri_turu_recall.md").write_text(md(piv, indeks=True, basamak=3), encoding="utf-8")
        print("\n=== Saldırı ailesine göre Attack Recall (3 tohum ort.) ===\n" + md(piv, indeks=True, basamak=3))

    oz = pd.read_csv(ISTEMCI_VERI_KOKU / "ozet.csv")
    nid = oz[(oz.senaryo.isin(["iid", "noniid"])) & (oz.tohum == 42)].drop(columns="tohum")
    (OZET / "istemci_dagilimi.md").write_text(md(nid), encoding="utf-8")

    if {"E3", "E5_z100", "E6_z100"} <= set(df.deney):
        grafik_zehir(df)
        grafik_turlar(df, ["E3", "E5_z30", "E5_z60", "E5_z100"], "turlar_zehirleme.png",
                      "FedAvg altında zehirleme şiddeti")
        grafik_turlar(df, ["E3", "E6_z0", "E5_z100", "E6_z100"], "turlar_savunma.png",
                      "Savunma (FedMedian) ve %100 zehirleme")
        grafik_uzaklik(df, "E5_z100", "uzaklik_e5_z100.png")
        grafik_uzaklik(df, "E3", "uzaklik_e3.png")
    if {"E3", "E4"} <= set(df.deney):
        grafik_turlar(df, ["E3", "E4"], "turlar_iid_noniid.png", "IID ve Non-IID")
    print(f"\nYazıldı: {OZET}")


if __name__ == "__main__":
    main()
