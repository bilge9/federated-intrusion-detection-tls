"""MLP modeli ve eğitim/değerlendirme döngüleri (E1 ve tüm federe deneylerde ortak).

Mimari (föy, Aşama A):  39 -> 64 -> ReLU -> 32 -> ReLU -> 1 (tek logit)
Kayıp: BCEWithLogitsLoss   |   Karar: sigmoid(logit) >= 0.5  <=>  logit >= 0
"""
from collections import OrderedDict

import numpy as np
import torch
from torch import nn
from torch.utils.data import DataLoader, TensorDataset


class MLP(nn.Module):
    def __init__(self, girdi_boyutu: int = 39):
        super().__init__()
        self.ag = nn.Sequential(
            nn.Linear(girdi_boyutu, 64),
            nn.ReLU(),
            nn.Linear(64, 32),
            nn.ReLU(),
            nn.Linear(32, 1),  # tek logit; sigmoid kayıp fonksiyonunun içinde
        )

    def forward(self, x):
        return self.ag(x)


def veri_yukleyici(X: np.ndarray, y: np.ndarray, batch: int, karistir: bool, tohum: int = 0):
    ds = TensorDataset(torch.from_numpy(X), torch.from_numpy(y).unsqueeze(1))
    # Karıştırma sırası da tohuma bağlı olsun diye ayrı bir üreteç veriyoruz.
    g = torch.Generator().manual_seed(tohum)
    return DataLoader(ds, batch_size=batch, shuffle=karistir, generator=g)


def bir_epoch_egit(model: nn.Module, yukleyici: DataLoader, optimizer) -> float:
    """Bir epoch eğitir, örnek başına ortalama eğitim kaybını döndürür."""
    kayip_fn = nn.BCEWithLogitsLoss()
    model.train()
    toplam, n = 0.0, 0
    for xb, yb in yukleyici:
        optimizer.zero_grad()
        kayip = kayip_fn(model(xb), yb)
        kayip.backward()
        optimizer.step()
        toplam += kayip.item() * len(xb)
        n += len(xb)
    return toplam / n


@torch.no_grad()
def tahmin_et(model: nn.Module, X: np.ndarray, y: np.ndarray) -> tuple[float, np.ndarray]:
    """(ortalama BCE kaybı, logit dizisi) döndürür."""
    model.eval()
    logit = model(torch.from_numpy(X))
    kayip = nn.BCEWithLogitsLoss()(logit, torch.from_numpy(y).unsqueeze(1)).item()
    return kayip, logit.squeeze(1).numpy()


# --- Federe öğrenmede ağırlık alışverişi için yardımcılar ---------------------

def agirliklari_al(model: nn.Module) -> list[np.ndarray]:
    return [t.detach().cpu().numpy().copy() for t in model.state_dict().values()]


def agirliklari_yukle(model: nn.Module, agirliklar: list[np.ndarray]) -> None:
    anahtarlar = model.state_dict().keys()
    sd = OrderedDict((k, torch.tensor(v)) for k, v in zip(anahtarlar, agirliklar))
    model.load_state_dict(sd, strict=True)
