"""Ortak yardımcılar: dosya yolları, ortak yapılandırma, veri yükleme, ölçekleme, tohum.

Kurallar (ortak paketin README'sinden):
  * Ölçekleme parametreleri YENİDEN HESAPLANMAZ; ortak_yapilandirma.json'daki
    mean/scale değerleri aynen kullanılır:  x' = (x - mean) / scale
  * Girdi = 39 özellik, yapılandırmadaki sırayla. sample_id, attack_type ve
    label girdi değildir.
"""
import json
import os
import random
from pathlib import Path

import numpy as np
import pandas as pd
import torch

# Proje kökü: .../BGT/fl_ids
PROJE_KOKU = Path(__file__).resolve().parent.parent

# Ortak veri paketi varsayılan olarak proje klasörünün yanındadır.
# Başka bir yerdeyse FL_VERI_KOKU ortam değişkeniyle gösterilebilir.
VERI_KOKU = Path(
    os.environ.get("FL_VERI_KOKU", PROJE_KOKU.parent / "FL_TLS_Ortak_Veri_v1")
).resolve()

ISTEMCI_VERI_KOKU = PROJE_KOKU / "istemci_verileri"
SONUC_KOKU = PROJE_KOKU / "sonuclar"


def yapilandirma(veri_koku: Path = VERI_KOKU) -> dict:
    """ortak_yapilandirma.json dosyasını okur."""
    with open(Path(veri_koku) / "ortak_yapilandirma.json", encoding="utf-8") as f:
        return json.load(f)


def ozellikler(cfg: dict) -> list[str]:
    """Modele girecek 39 özelliğin sıralı listesi."""
    return cfg["preprocessing"]["features"]


def olcekle(df: pd.DataFrame, cfg: dict) -> np.ndarray:
    """Ortak z-skor ölçeklemesini uygular ve (N, 39) float32 dizi döndürür."""
    p = cfg["preprocessing"]
    feats = p["features"]
    mean = np.array([p["mean"][f] for f in feats], dtype=np.float64)
    scale = np.array([p["scale"][f] for f in feats], dtype=np.float64)
    X = df[feats].to_numpy(dtype=np.float64)
    return ((X - mean) / scale).astype(np.float32)


def csv_oku(yol: Path) -> pd.DataFrame:
    return pd.read_csv(yol)


def ortak_bolum_df(bolum: str, cfg: dict, veri_koku: Path = VERI_KOKU) -> pd.DataFrame:
    """Ortak paketten 'train' | 'val' | 'test' bölümünü ham (ölçeklenmemiş) okur."""
    return csv_oku(Path(veri_koku) / cfg["dataset"]["files"][bolum])


def Xy(df: pd.DataFrame, cfg: dict) -> tuple[np.ndarray, np.ndarray]:
    """DataFrame -> (X ölçeklenmiş float32, y float32 0/1)."""
    X = olcekle(df, cfg)
    y = df[cfg["dataset"]["label_column"]].to_numpy(dtype=np.float32)
    return X, y


def tohum_ayarla(tohum: int) -> None:
    """Tekrarlanabilirlik için tüm rastgele sayı üreteçlerini sabitler."""
    random.seed(tohum)
    np.random.seed(tohum)
    torch.manual_seed(tohum)
    torch.use_deterministic_algorithms(True)
