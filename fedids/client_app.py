"""ClientApp: her kurumun (istemcinin) kendi makinesinde çalışan yerel eğitim kodu.

Sunucudan gelen: ortak modelin ağırlıkları + eğitim ayarları (lr, batch, epoch, tohum).
Sunucuya giden:  yalnızca güncellenmiş ağırlıklar + örnek sayısı + eğitim kaybı.
HAM VERİ SUNUCUYA GÖNDERİLMEZ.

İstemcinin kim olduğu ve verisinin nerede durduğu sunucudan değil, istemcinin
kendi başlatma ayarından (SuperNode --node-config) gelir:
    istemci-no      1..4
    veri-klasoru    istemci_verileri klasörünün mutlak yolu
    yapilandirma    ortak_yapilandirma.json mutlak yolu (ortak ölçekleme parametreleri)
    zehir-orani     (yalnızca kötü niyetli istemci 1) 0 / 30 / 60 / 100
"""
from pathlib import Path

import torch
from flwr.app import ArrayRecord, Context, Message, MetricRecord, RecordDict
from flwr.clientapp import ClientApp

from fedids.model import MLP, bir_epoch_egit, veri_yukleyici
from fedids.ortak import Xy, csv_oku, yapilandirma

app = ClientApp()


def yerel_veri_yolu(node_cfg, run_cfg) -> Path:
    """Bu istemcinin yerel eğitim dosyası.

    senaryo (iid / noniid) ve tohum deneyin parçasıdır (run config);
    zehirleme ise istemcinin kendi niteliğidir (node config).
    """
    no = int(node_cfg["istemci-no"])
    senaryo = str(run_cfg["senaryo"])
    zehir = int(node_cfg.get("zehir-orani", 0))
    if zehir > 0:
        if senaryo != "iid":
            raise ValueError("Zehirleme deneyleri yalnızca IID dağılım üzerinde tanımlı (E5/E6).")
        senaryo = f"iid_zehir{zehir}"
    return Path(str(node_cfg["veri-klasoru"])) / senaryo / f"tohum{int(run_cfg['tohum'])}" / f"istemci{no}.csv"


@app.train()
def train(msg: Message, context: Context) -> Message:
    node_cfg, run_cfg = context.node_config, context.run_config
    ayar = msg.content["config"]
    istemci_no = int(node_cfg["istemci-no"])
    tur = int(ayar["server-round"])

    # Yerel veriyi oku ve ortak parametrelerle ölçekle (parametreler yeniden hesaplanmaz).
    cfg = yapilandirma(Path(str(node_cfg["yapilandirma"])).parent)
    yol = yerel_veri_yolu(node_cfg, run_cfg)
    X, y = Xy(csv_oku(yol), cfg)

    # Tekrarlanabilirlik: karıştırma sırası (tohum, tur, istemci) üçlüsüne bağlı.
    tohum = int(ayar["tohum"]) * 1000 + tur * 10 + istemci_no
    torch.manual_seed(tohum)

    # Sunucudan gelen ortak model
    model = MLP(cfg["preprocessing"]["input_dim"])
    model.load_state_dict(msg.content["arrays"].to_torch_state_dict())

    # Yerel eğitim: Adam her turda sıfırdan kurulur (optimizer durumu turlar arasında taşınmaz).
    optimizer = torch.optim.Adam(model.parameters(), lr=float(ayar["lr"]))
    yukleyici = veri_yukleyici(X, y, int(ayar["batch-size"]), karistir=True, tohum=tohum)
    for _ in range(int(ayar["local-epochs"])):
        kayip = bir_epoch_egit(model, yukleyici, optimizer)

    print(f"[istemci {istemci_no}] tur {tur}: {len(X)} örnek ({yol.parent.parent.name}), "
          f"yerel eğitim kaybı {kayip:.4f}", flush=True)

    icerik = RecordDict({
        "arrays": ArrayRecord(model.state_dict()),
        "metrics": MetricRecord({
            "num-examples": len(X),        # FedAvg ağırlığı (örnek sayısı)
            "train-loss": kayip,
            "istemci-no": istemci_no,
        }),
    })
    return Message(content=icerik, reply_to=msg)
