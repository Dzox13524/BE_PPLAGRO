"""Fine-tuning EfficientNetV2-S dengan augmentasi multi-skala & pencahayaan kebun hidroponik.

Penggunaan:
    python scripts/finetune_disease_model.py --data-dir path/ke/dataset_train --val-dir path/ke/dataset_val

Struktur folder dataset (ImageFolder):
    dataset_train/
      Bacterial/
      Downy_mildew/
      Healthy/
      Lettuce - Anthracnose/
      Lettuce Mosaic Virus/
      Powdery_mildew/
      Septoria_Blight/
      Cercospora_Mata_Kodok/   (opsional jika ingin tambah kelas mata kodok)
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import torch
import torch.nn as nn
from torch.utils.data import DataLoader
from torchvision import datasets, models, transforms

MEAN = [0.485, 0.456, 0.406]
STD = [0.229, 0.224, 0.225]


def build_transforms(img_size: int) -> tuple[transforms.Compose, transforms.Compose]:
    """Augmentasi training untuk menangani jarak foto jauh/dekat dan silau pipa PVC putih."""
    train_tf = transforms.Compose([
        transforms.RandomResizedCrop(img_size, scale=(0.30, 1.0), ratio=(0.8, 1.25)),
        transforms.RandomHorizontalFlip(p=0.5),
        transforms.RandomVerticalFlip(p=0.25),
        transforms.RandomRotation(degrees=20),
        transforms.ColorJitter(brightness=0.30, contrast=0.30, saturation=0.25, hue=0.04),
        transforms.ToTensor(),
        transforms.Normalize(mean=MEAN, std=STD),
        transforms.RandomErasing(p=0.15, scale=(0.02, 0.08)),
    ])
    val_tf = transforms.Compose([
        transforms.Resize((img_size, img_size)),
        transforms.ToTensor(),
        transforms.Normalize(mean=MEAN, std=STD),
    ])
    return train_tf, val_tf


def build_model(num_classes: int, base_ckpt: Path | None, dropout: float = 0.35) -> nn.Module:
    net = models.efficientnet_v2_s(weights=models.EfficientNet_V2_S_Weights.DEFAULT if not base_ckpt else None)
    if base_ckpt and base_ckpt.exists():
        ckpt = torch.load(str(base_ckpt), map_location="cpu", weights_only=False)
        state = ckpt.get("state_dict") or ckpt.get("model_state_dict") or {}
        old_classes = ckpt.get("class_names") or []
        in_features = net.classifier[1].in_features
        net.classifier = nn.Sequential(nn.Dropout(p=dropout, inplace=True), nn.Linear(in_features, len(old_classes) or num_classes))
        if state:
            net.load_state_dict(state, strict=False)
        if len(old_classes) != num_classes:
            net.classifier = nn.Sequential(nn.Dropout(p=dropout, inplace=True), nn.Linear(in_features, num_classes))
    else:
        in_features = net.classifier[1].in_features
        net.classifier = nn.Sequential(nn.Dropout(p=dropout, inplace=True), nn.Linear(in_features, num_classes))
    return net


def calibrate_temperature(logits: torch.Tensor, labels: torch.Tensor) -> float:
    temp = nn.Parameter(torch.ones(1))
    opt = torch.optim.LBFGS([temp], lr=0.05, max_iter=50)
    criterion = nn.CrossEntropyLoss()

    def _closure():
        opt.zero_grad()
        loss = criterion(logits / temp.clamp(min=0.1, max=5.0), labels)
        loss.backward()
        return loss

    opt.step(_closure)
    return float(temp.clamp(min=0.1, max=5.0).item())


def main() -> None:
    parser = argparse.ArgumentParser(description="Fine-tuning EfficientNetV2-S penyakit selada dengan augmentasi")
    parser.add_argument("--data-dir", type=Path, required=True, help="Folder ImageFolder data latih")
    parser.add_argument("--val-dir", type=Path, required=True, help="Folder ImageFolder data validasi")
    parser.add_argument("--base-ckpt", type=Path, default=Path("ml_models/best_efficientnet_v2_s_disease_lettuce_7cls.pth"))
    parser.add_argument("--out-ckpt", type=Path, default=Path("ml_models/best_efficientnet_v2_s_disease_lettuce_finetuned.pth"))
    parser.add_argument("--epochs", type=int, default=15)
    parser.add_argument("--batch-size", type=int, default=16)
    parser.add_argument("--lr", type=float, default=2e-4)
    parser.add_argument("--img-size", type=int, default=300)
    args = parser.parse_args()

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    train_tf, val_tf = build_transforms(args.img_size)
    train_ds = datasets.ImageFolder(str(args.data_dir), transform=train_tf)
    val_ds = datasets.ImageFolder(str(args.val_dir), transform=val_tf)

    train_loader = DataLoader(train_ds, batch_size=args.batch_size, shuffle=True, num_workers=2)
    val_loader = DataLoader(val_ds, batch_size=args.batch_size, shuffle=False, num_workers=2)

    net = build_model(len(train_ds.classes), args.base_ckpt).to(device)
    optimizer = torch.optim.AdamW(net.parameters(), lr=args.lr, weight_decay=1e-4)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=args.epochs)
    criterion = nn.CrossEntropyLoss(label_smoothing=0.05)

    best_acc = -1.0
    best_state = None
    best_logits, best_labels = None, None

    for epoch in range(1, args.epochs + 1):
        net.train()
        for imgs, targets in train_loader:
            imgs, targets = imgs.to(device), targets.to(device)
            optimizer.zero_grad()
            loss = criterion(net(imgs), targets)
            loss.backward()
            optimizer.step()
        scheduler.step()

        net.eval()
        all_logits, all_targets = [], []
        with torch.no_grad():
            for imgs, targets in val_loader:
                all_logits.append(net(imgs.to(device)).cpu())
                all_targets.append(targets)
        logits_t = torch.cat(all_logits, dim=0)
        labels_t = torch.cat(all_targets, dim=0)
        acc = float((logits_t.argmax(dim=1) == labels_t).float().mean().item())
        print(f"Epoch {epoch:02d}/{args.epochs} | val_acc={acc:.4f}")
        if acc > best_acc:
            best_acc = acc
            best_state = {k: v.cpu().clone() for k, v in net.state_dict().items()}
            best_logits, best_labels = logits_t, labels_t

    temp = calibrate_temperature(best_logits, best_labels) if best_logits is not None else 1.0
    payload = {
        "model_name": "efficientnet_v2_s",
        "task_mode": "multiclass",
        "class_names": train_ds.classes,
        "img_size": args.img_size,
        "dropout": 0.35,
        "val_acc": round(best_acc, 4),
        "temperature": round(temp, 6),
        "state_dict": best_state,
    }
    args.out_ckpt.parent.mkdir(parents=True, exist_ok=True)
    torch.save(payload, str(args.out_ckpt))
    meta_path = args.out_ckpt.parent / "disease_model_metadata.json"
    meta_path.write_text(json.dumps({
        "model_name": "efficientnet_v2_s",
        "task_mode": "multiclass",
        "img_size": args.img_size,
        "mean": MEAN,
        "std": STD,
        "class_names": train_ds.classes,
        "num_classes": len(train_ds.classes),
        "temperature": round(temp, 6),
        "low_conf_threshold": 0.55,
        "val_acc": round(best_acc, 4),
    }, indent=2), encoding="utf-8")
    print(f"Selesai -> {args.out_ckpt} (val_acc={best_acc:.4f}, T={temp:.4f})")


if __name__ == "__main__":
    main()
