"""Sınıflandırma ölçütleri ve grafikler.

Pozitif sınıf = 1 = Saldırı.
  Accuracy      = (TP + TN) / N
  Precision     = TP / (TP + FP)
  Attack Recall = TP / (TP + FN)   -> gerçek saldırıların yakalanma oranı
  F1            = 2 * P * R / (P + R)
  FPR           = FP / (FP + TN)   -> gerçek normallerin yanlışlıkla alarm verme oranı
"""
import matplotlib

matplotlib.use("Agg")  # ekran gerektirmeden PNG üret
import matplotlib.pyplot as plt
import numpy as np


def olcut_hesapla(y_gercek: np.ndarray, logit: np.ndarray) -> dict:
    y = y_gercek.astype(int)
    tahmin = (logit >= 0).astype(int)  # sigmoid(logit) >= 0.5
    tp = int(((tahmin == 1) & (y == 1)).sum())
    tn = int(((tahmin == 0) & (y == 0)).sum())
    fp = int(((tahmin == 1) & (y == 0)).sum())
    fn = int(((tahmin == 0) & (y == 1)).sum())
    bol = lambda a, b: a / b if b else 0.0
    precision = bol(tp, tp + fp)
    recall = bol(tp, tp + fn)
    return {
        "accuracy": bol(tp + tn, len(y)),
        "precision": precision,
        "attack_recall": recall,
        "f1": bol(2 * precision * recall, precision + recall),
        "fpr": bol(fp, fp + tn),
        "tp": tp, "tn": tn, "fp": fp, "fn": fn,
    }


def karisiklik_matrisi_ciz(o: dict, baslik: str, yol) -> None:
    m = np.array([[o["tn"], o["fp"]], [o["fn"], o["tp"]]])
    fig, ax = plt.subplots(figsize=(4.2, 3.8))
    ax.imshow(m, cmap="Blues")
    etiket = ["Normal (0)", "Saldırı (1)"]
    ax.set_xticks([0, 1], etiket)
    ax.set_yticks([0, 1], etiket)
    ax.set_xlabel("Tahmin")
    ax.set_ylabel("Gerçek")
    for i in range(2):
        for j in range(2):
            ax.text(j, i, f"{m[i, j]}", ha="center", va="center",
                    color="white" if m[i, j] > m.max() / 2 else "black", fontsize=12)
    ax.set_title(baslik, fontsize=10)
    fig.tight_layout()
    fig.savefig(yol, dpi=150)
    plt.close(fig)


def egri_ciz(x, seriler: dict, xetiket: str, yetiket: str, baslik: str, yol) -> None:
    fig, ax = plt.subplots(figsize=(5.5, 3.6))
    for ad, deger in seriler.items():
        ax.plot(x, deger, marker="o", label=ad)
    ax.set_xlabel(xetiket)
    ax.set_ylabel(yetiket)
    ax.set_title(baslik, fontsize=10)
    ax.grid(alpha=0.3)
    ax.legend()
    fig.tight_layout()
    fig.savefig(yol, dpi=150)
    plt.close(fig)
