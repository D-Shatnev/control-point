"""
Бинарный классификатор страниц: есть таблица / нет таблицы.

Основа: ResNet-18, предобученный на ImageNet, с заменённым
последним слоем на 2 класса.

Ожидаемая структура датасета:
    data/
        train/
            has_table/     *.png
            no_table/      *.png
        val/
            has_table/     *.png
            no_table/      *.png
"""

import io
import logging
from pathlib import Path

import torch
import torch.nn as nn
from torch.utils.data import DataLoader
from torchvision import datasets, models, transforms
from PIL import Image


logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("table-clf")


# ---------------------------------------------------------------------------
# Конфигурация
# ---------------------------------------------------------------------------

IMAGE_SIZE = 384          # стандарт для ResNet
BATCH_SIZE = 32
NUM_EPOCHS = 15
LEARNING_RATE = 1e-3
DEVICE = torch.device("cuda" if torch.cuda.is_available() else "cpu")

CLASSES = ["no_table", "has_table"]  # порядок важен: 0=no_table, 1=has_table


# ---------------------------------------------------------------------------
# Трансформации
# ---------------------------------------------------------------------------

train_transform = transforms.Compose([
    transforms.Resize((IMAGE_SIZE, IMAGE_SIZE)),
    transforms.RandomHorizontalFlip(),
    transforms.ColorJitter(brightness=0.1, contrast=0.1),
    transforms.ToTensor(),
    transforms.Normalize(mean=[0.485, 0.456, 0.406],
                         std=[0.229, 0.224, 0.225]),
])

val_transform = transforms.Compose([
    transforms.Resize((IMAGE_SIZE, IMAGE_SIZE)),
    transforms.ToTensor(),
    transforms.Normalize(mean=[0.485, 0.456, 0.406],
                         std=[0.229, 0.224, 0.225]),
])


# ---------------------------------------------------------------------------
# Модель
# ---------------------------------------------------------------------------

def build_model() -> nn.Module:
    """ResNet-18 с заменённым последним слоем на бинарную классификацию."""
    model = models.resnet18(weights=models.ResNet18_Weights.DEFAULT)
    # Замораживаем backbone — обучаем только голову
    for param in model.parameters():
        param.requires_grad = False
    model.fc = nn.Linear(model.fc.in_features, 2)
    return model.to(DEVICE)


# ---------------------------------------------------------------------------
# Обучение
# ---------------------------------------------------------------------------

def train(data_dir: str | Path, output_path: str | Path) -> None:
    data_dir = Path(data_dir)

    train_ds = datasets.ImageFolder(data_dir / "train", transform=train_transform)
    val_ds = datasets.ImageFolder(data_dir / "val", transform=val_transform)

    log.info(f"Классы: {train_ds.classes}")
    log.info(f"Train: {len(train_ds)}, Val: {len(val_ds)}")

    train_loader = DataLoader(train_ds, batch_size=BATCH_SIZE, shuffle=True, num_workers=2)
    val_loader = DataLoader(val_ds, batch_size=BATCH_SIZE, shuffle=False, num_workers=2)

    model = build_model()
    criterion = nn.CrossEntropyLoss()
    optimizer = torch.optim.Adam(model.fc.parameters(), lr=LEARNING_RATE)

    best_val_acc = 0.0
    output_path = Path(output_path)

    for epoch in range(NUM_EPOCHS):
        # --- Train ---
        model.train()
        train_loss = 0.0
        train_correct = 0
        train_total = 0

        for images, labels in train_loader:
            images, labels = images.to(DEVICE), labels.to(DEVICE)
            optimizer.zero_grad()
            outputs = model(images)
            loss = criterion(outputs, labels)
            loss.backward()
            optimizer.step()

            train_loss += loss.item() * images.size(0)
            preds = outputs.argmax(dim=1)
            train_correct += (preds == labels).sum().item()
            train_total += labels.size(0)

        train_acc = train_correct / train_total
        train_loss /= train_total

        # --- Val ---
        model.eval()
        val_correct = 0
        val_total = 0
        with torch.no_grad():
            for images, labels in val_loader:
                images, labels = images.to(DEVICE), labels.to(DEVICE)
                outputs = model(images)
                preds = outputs.argmax(dim=1)
                val_correct += (preds == labels).sum().item()
                val_total += labels.size(0)

        val_acc = val_correct / val_total

        log.info(
            f"Epoch {epoch + 1}/{NUM_EPOCHS} | "
            f"train_loss={train_loss:.4f} train_acc={train_acc:.3f} | "
            f"val_acc={val_acc:.3f}"
        )

        if val_acc > best_val_acc:
            best_val_acc = val_acc
            torch.save({
                "model_state": model.state_dict(),
                "classes": train_ds.classes,
                "image_size": IMAGE_SIZE,
            }, output_path)
            log.info(f"  Сохранена лучшая модель (val_acc={val_acc:.3f})")

    log.info(f"Готово. Лучшая val_acc={best_val_acc:.3f}. Модель: {output_path}")


# ---------------------------------------------------------------------------
# Инференс
# ---------------------------------------------------------------------------

class TableClassifier:
    def __init__(self, model_path: str | Path):
        checkpoint = torch.load(model_path, map_location=DEVICE)
        self.classes = checkpoint["classes"]
        self.image_size = checkpoint.get("image_size", IMAGE_SIZE)

        self.model = models.resnet18(weights=None)
        self.model.fc = nn.Linear(self.model.fc.in_features, len(self.classes))
        self.model.load_state_dict(checkpoint["model_state"])
        self.model.to(DEVICE)
        self.model.eval()

        self.transform = transforms.Compose([
            transforms.Resize((self.image_size, self.image_size)),
            transforms.ToTensor(),
            transforms.Normalize(mean=[0.485, 0.456, 0.406],
                                 std=[0.229, 0.224, 0.225]),
        ])

    @torch.no_grad()
    def predict(self, image_bytes: bytes) -> tuple[bool, float]:
        """
        Возвращает (has_table, confidence).
        has_table=True, если модель уверена, что на странице таблица.
        """
        img = Image.open(io.BytesIO(image_bytes)).convert("RGB")
        tensor = self.transform(img).unsqueeze(0).to(DEVICE)
        logits = self.model(tensor)
        probs = torch.softmax(logits, dim=1)[0]
        idx = probs.argmax().item()
        has_table = self.classes[idx] == "has_table"
        return has_table, probs[idx].item()


# ---------------------------------------------------------------------------
# Точка входа
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    # Обучение
    train(data_dir="data", output_path="./table_classifier.pt")

    # Проверка на одной картинке
    clf = TableClassifier("table_classifier.pt")
    with open("page_57.png", "rb") as f:
        has_table, conf = clf.predict(f.read())
    print(f"has_table={has_table}, confidence={conf:.3f}")