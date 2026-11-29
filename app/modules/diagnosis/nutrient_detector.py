"""AI Deteksi Nutrisi Daun Selada - EfficientNet-B0 Multilabel Adapter + Singleton.

Model dimuat SEKALI saat FastAPI lifespan startup (`nutrition_detector.load(...)`).

Mendukung checkpoint PyTorch EfficientNet-B0 (`best_efficientnet_b0_lettuce_kvk9v.pth`)
dengan mode klasifikasi `multilabel` (4 kelas: Defisiensi Fosfor, Defisiensi Kalium,
Defisiensi Nitrogen, Healthy), serta fallback heuristik ruang warna HSV apabila file
model belum tersedia.
"""
from __future__ import annotations

import io
import logging
import threading
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageOps

from app.core.config import BASE_DIR, settings

logger = logging.getLogger(__name__)

NUTRITION_CLASSES: list[str] = [
    "Defisiensi Fosfor",
    "Defisiensi Kalium",
    "Defisiensi Nitrogen",
    "Healthy",
]

DEFAULT_IMG_SIZE = 224
IMAGENET_MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)
IMAGENET_STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)

NUTRITION_KB: dict[str, dict[str, Any]] = {
    "Defisiensi Fosfor": {
        "display": "Defisiensi Fosfor (P)",
        "unsur_nutrisi": "Fosfor (P)",
        "description": (
            "Kekurangan unsur hara Fosfor (P) menghambat sintesis ATP/transfer energi, "
            "pertumbuhan sistem perakaran, dan pemanjangan helai daun selada."
        ),
        "symptoms": (
            "Daun tua tampak hijau gelap kusam hingga muncul semburat keunguan atau kemerahan "
            "pada tepi maupun tulang daun; pertumbuhan tanaman melambat dan ukuran tajuk mengecil."
        ),
        "recommendations": [
            "Periksa dan stabilkan pH larutan nutrisi pada rentang optimal 5.5 - 6.5 (pH terlalu tinggi/rendah mengunci serapan fosfat).",
            "Tambahkan suplemen unsur Fosfat seperti MKP (Mono Kalium Fosfat) atau seimbangkan dosis pekatan AB Mix.",
            "Pastikan suhu air tandon berada di kisaran 18 - 24°C karena suhu air terlalu dingin menghambat penyerapan Fosfor oleh akar.",
            "Cek kondisi akar (pastikan tidak busuk/cokelat) serta kelancaran aliran oksigen terlarut pada sistem hidroponik.",
        ],
    },
    "Defisiensi Kalium": {
        "display": "Defisiensi Kalium (K)",
        "unsur_nutrisi": "Kalium (K)",
        "description": (
            "Kekurangan unsur hara Kalium (K) mengganggu regulasi stomata, keseimbangan osmotik sel, "
            "dan menurunkan daya tahan jaringan daun terhadap stres lingkungan maupun patogen."
        ),
        "symptoms": (
            "Klorosis (menguning) pada tepi dan ujung daun tua yang berlanjut menjadi bercak nekrotik "
            "cokelat seperti terbakar (marginal scorch), daun terkadang menggulung ke bawah."
        ),
        "recommendations": [
            "Periksa nilai EC/PPM dan pastikan komposisi nutrisi AB Mix sayuran daun lengkap serta belum mengendap.",
            "Kuras dan ganti larutan tandon secara berkala (setiap 10 - 14 hari) untuk mencegah ketidakseimbangan rasio ion K dengan Ca/Mg.",
            "Tambahkan sumber Kalium yang sesuai (misal K2SO4 atau MKP dosis terkontrol) bila menggunakan racikan nutrisi mandiri.",
            "Jaga pH larutan tetap di 5.5 - 6.5 dan pantau sirkulasi udara greenhouse agar transpirasi tanaman stabil.",
        ],
    },
    "Defisiensi Nitrogen": {
        "display": "Defisiensi Nitrogen (N)",
        "unsur_nutrisi": "Nitrogen (N)",
        "description": (
            "Kekurangan unsur hara Nitrogen (N) menghambat pembentukan klorofil, asam amino, "
            "dan protein yang sangat dibutuhkan selada pada fase pertumbuhan vegetatif."
        ),
        "symptoms": (
            "Daun mengalami klorosis (warna hijau pucat hingga kuning merata) dimulai dari daun tua bagian bawah, "
            "pertumbuhan batang dan helai daun kerdil/kurus, serta bobot panen menurun."
        ),
        "recommendations": [
            "Naikkan konsentrasi pekatan larutan nutrisi AB Mix hingga EC 1.0 - 1.4 mS/cm (sekitar 600 - 850 ppm) sesuai umur tanaman.",
            "Pastikan stok pekatan A (yang kaya Nitrogen nitrat / Kalsium Nitrat) dicampur sesuai takaran anjuran.",
            "Kalibrasi alat ukur TDS/EC dan pH meter, lalu pastikan pH berada di 5.5 - 6.5 agar serapan nitrat maksimal.",
            "Pantau perbaikan warna daun baru dalam 3 - 5 hari setelah penyesuaian dosis nutrisi.",
        ],
    },
    "Healthy": {
        "display": "Healthy (Nutrisi Optimal / Sehat)",
        "unsur_nutrisi": "Lengkap (AB Mix Seimbang)",
        "description": (
            "Ketersediaan dan penyerapan unsur hara makro (N, P, K) maupun mikro berada dalam kondisi "
            "seimbang dan optimal untuk pertumbuhan vegetatif selada hidroponik."
        ),
        "symptoms": (
            "Helaian daun hijau segar merata, tidak tampak klorosis (menguning), tidak ada semburat ungu "
            "defisiensi fosfor, maupun nekrosis pada tepi daun."
        ),
        "recommendations": [
            "Pertahankan parameter larutan nutrisi pada pH 5.5 - 6.5 dan EC 0.8 - 1.4 mS/cm sesuai fase pertumbuhan.",
            "Lanjutkan pengecekan tandon nutrisi, tinggi air, dan TDS/EC harian secara rutin.",
            "Jaga kebersihan instalasi NFT/DFT serta suhu air di bawah 25°C untuk menjaga serapan hara tetap optimal.",
        ],
    },
}


@dataclass
class NutritionDetectionResult:
    kelas_nutrisi: str
    status_nutrisi: str
    confidence: float
    detected_labels: list[str] = field(default_factory=list)
    unsur_terkait: list[str] = field(default_factory=list)
    nutrition_result: str = ""
    nutrient_condition_summary: str = ""
    recommendations: list[str] = field(default_factory=list)
    top_predictions: list[dict[str, Any]] = field(default_factory=list)
    image_analysis: dict[str, Any] = field(default_factory=dict)
    threshold: float = 0.5
    task_mode: str = "multilabel"
    model_source: str = "FALLBACK_HEURISTIC"
    model_version: str = "hsv-nutrient-heuristic-v1"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _sigmoid(x: np.ndarray) -> np.ndarray:
    x_clip = np.clip(x, -60.0, 60.0)
    return 1.0 / (1.0 + np.exp(-x_clip))


def _softmax(x: np.ndarray) -> np.ndarray:
    e = np.exp(x - np.max(x))
    return e / e.sum()


class LettuceNutritionDetector:
    """Singleton adapter untuk model EfficientNet-B0 deteksi status nutrisi daun selada."""

    _instance: "LettuceNutritionDetector | None" = None
    _lock = threading.Lock()

    def __new__(cls) -> "LettuceNutritionDetector":
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    instance = super().__new__(cls)
                    instance._initialized = False
                    cls._instance = instance
        return cls._instance

    def __init__(self) -> None:
        if self._initialized:
            return
        self._model: Any = None
        self._backend: str | None = None
        self._classes: list[str] = list(NUTRITION_CLASSES)
        self._img_size: int = DEFAULT_IMG_SIZE
        self._task_mode: str = "multilabel"
        self._metrics: dict[str, Any] = {}
        self.model_version = "hsv-nutrient-heuristic-v1"
        self.is_loaded = False
        self._initialized = True

    def load(self, model_dir: Path | None = None) -> None:
        model_dir = model_dir or settings.ML_MODELS_DIR
        possible_dirs = [
            model_dir,
            BASE_DIR / "ml_models",
            BASE_DIR.parent / "Model3_deteksi niutrisi",
        ]
        candidate_names = [
            getattr(settings, "NUTRITION_MODEL_FILE", "best_efficientnet_b0_lettuce_kvk9v.pth"),
            "best_efficientnet_b0_lettuce_kvk9v.pth",
        ]

        model_path: Path | None = None
        for pdir in possible_dirs:
            for name in candidate_names:
                candidate = pdir / name
                if candidate.exists():
                    model_path = candidate
                    break
            if model_path:
                break

        if not model_path or not model_path.exists():
            logger.warning(
                "[AI-Nutrisi] File model nutrisi tidak ditemukan di %s - memakai fallback heuristic.",
                model_dir,
            )
            self.is_loaded = True
            return

        logger.info("[AI-Nutrisi] Memuat model EfficientNet-B0 dari %s ...", model_path)
        try:
            import torch
            import torch.nn as nn
            from torchvision import models

            ckpt = torch.load(str(model_path), map_location="cpu", weights_only=False)
            if isinstance(ckpt, dict) and "state_dict" in ckpt:
                classes = list(ckpt.get("class_names") or NUTRITION_CLASSES)
                img_size = int(ckpt.get("img_size") or DEFAULT_IMG_SIZE)
                task_mode = str(ckpt.get("task_mode") or "multilabel").lower()
                state_dict = ckpt["state_dict"]
                self._metrics = {
                    k: ckpt[k]
                    for k in ("epoch", "val_f1", "val_acc", "model_name")
                    if k in ckpt
                }
            elif isinstance(ckpt, dict):
                classes = list(NUTRITION_CLASSES)
                img_size = DEFAULT_IMG_SIZE
                task_mode = "multilabel"
                state_dict = ckpt.get("model_state_dict") or ckpt
            else:
                self._model = ckpt
                if hasattr(self._model, "eval"):
                    self._model.eval()
                self._backend = "efficientnet_b0"
                self.model_version = model_path.name
                self.is_loaded = True
                return

            net = models.efficientnet_b0(weights=None)
            in_features = net.classifier[1].in_features
            net.classifier[1] = nn.Linear(in_features, len(classes))
            net.load_state_dict(state_dict, strict=True)
            net.eval()

            self._model = net
            self._backend = "efficientnet_b0"
            self._classes = classes
            self._img_size = img_size
            self._task_mode = task_mode
            self.model_version = f"{model_path.name} (EfficientNet-B0, {task_mode})"
            logger.info(
                "[AI-Nutrisi] Model EfficientNet-B0 (%d kelas: %s, img=%d, mode=%s) berhasil dimuat.",
                len(self._classes),
                ", ".join(self._classes),
                self._img_size,
                self._task_mode,
            )
            self.is_loaded = True
            return
        except Exception as exc:
            logger.exception("[AI-Nutrisi] Gagal memuat model EfficientNet-B0: %s", exc)
            self._model, self._backend = None, None
            self.is_loaded = True

    @property
    def mode(self) -> str:
        return f"AI_MODEL:{self._backend}" if self._model is not None else "FALLBACK_HEURISTIC"

    @property
    def classes(self) -> list[str]:
        return list(self._classes)

    @property
    def task_mode(self) -> str:
        return self._task_mode

    def predict(self, image_bytes: bytes, threshold: float | None = None) -> NutritionDetectionResult:
        thr = float(threshold if threshold is not None else getattr(settings, "NUTRITION_THRESHOLD", 0.5))
        image = Image.open(io.BytesIO(image_bytes))
        image = ImageOps.exif_transpose(image).convert("RGB")
        features = self._extract_color_features(image)

        probs: np.ndarray | None = None
        source = "FALLBACK_HEURISTIC"
        version = "hsv-nutrient-heuristic-v1"
        classes = list(self._classes)

        if self._model is not None:
            try:
                probs = self._predict_with_efficientnet(image)
                source = f"AI_MODEL:{self._backend}"
                version = self.model_version
            except Exception:
                logger.exception("[AI-Nutrisi] Inference EfficientNet-B0 gagal - memakai fallback heuristic")
                probs = None

        if probs is None:
            probs = self._heuristic_probabilities(features)
            classes = list(NUTRITION_CLASSES)

        return self._build_result(probs, features, source, version, classes=classes, threshold=thr)

    def _predict_with_efficientnet(self, image: Image.Image) -> np.ndarray:
        import torch

        resized = image.resize((self._img_size, self._img_size), Image.Resampling.BILINEAR)
        arr = np.asarray(resized, dtype=np.float32) / 255.0
        arr = (arr - IMAGENET_MEAN) / IMAGENET_STD
        tensor = torch.from_numpy(arr.transpose(2, 0, 1)).unsqueeze(0)

        with torch.no_grad():
            logits = self._model(tensor).detach().cpu().numpy()[0].astype(np.float64)

        if self._task_mode == "multilabel":
            return _sigmoid(logits)
        return _softmax(logits)

    @staticmethod
    def _extract_color_features(image: Image.Image) -> dict[str, float]:
        img = image.copy()
        img.thumbnail((256, 256))
        hsv = np.asarray(img.convert("HSV"), dtype=np.float32)
        h = hsv[..., 0] * (360.0 / 255.0)
        s = hsv[..., 1] / 255.0
        v = hsv[..., 2] / 255.0

        green = (h >= 65) & (h <= 170) & (s >= 0.20) & (v >= 0.15)
        yellow = (h >= 38) & (h < 65) & (s >= 0.25) & (v >= 0.30)
        brown = (h >= 5) & (h < 38) & (s >= 0.25) & (v >= 0.10) & (v < 0.75)
        purple_red = ((h >= 260) | (h < 10)) & (s >= 0.15) & (v >= 0.10) & (v < 0.65)
        plant = green | yellow | brown | purple_red

        total = float(plant.size)
        plant_n = max(float(plant.sum()), 1.0)

        return {
            "plant_coverage": float(plant.sum()) / total,
            "green_ratio": float(green.sum()) / plant_n,
            "yellow_ratio": float(yellow.sum()) / plant_n,
            "brown_ratio": float(brown.sum()) / plant_n,
            "purple_dark_ratio": float(purple_red.sum()) / plant_n,
            "mean_plant_saturation": float(s[plant].mean()) if plant.any() else 0.0,
            "mean_plant_brightness": float(v[plant].mean()) if plant.any() else 0.0,
        }

    @staticmethod
    def _heuristic_probabilities(f: dict[str, float]) -> np.ndarray:
        g = f["green_ratio"]
        y = f["yellow_ratio"]
        b = f["brown_ratio"]
        p = f["purple_dark_ratio"]
        logits = np.array([
            -1.2 + 7.0 * p + 2.0 * max(0.0, 0.35 - f["mean_plant_brightness"]),  # Defisiensi Fosfor
            -1.1 + 7.5 * b + 1.5 * y,                                            # Defisiensi Kalium
            -1.0 + 7.5 * y - 2.0 * g,                                            # Defisiensi Nitrogen
            -0.5 + 4.5 * g - 5.0 * y - 6.0 * b - 5.0 * p,                        # Healthy
        ], dtype=np.float64)
        return _sigmoid(logits)

    def _build_result(
        self,
        probs: np.ndarray,
        f: dict[str, float],
        source: str,
        version: str,
        *,
        classes: list[str],
        threshold: float,
    ) -> NutritionDetectionResult:
        ranked: list[dict[str, Any]] = []
        for idx, p in enumerate(probs):
            label = classes[idx] if idx < len(classes) else f"Class_{idx}"
            kb = NUTRITION_KB.get(label, {})
            prob_val = round(float(p), 4)
            ranked.append({
                "label": label,
                "display": kb.get("display", label),
                "unsur_nutrisi": kb.get("unsur_nutrisi", label),
                "confidence": prob_val,
                "above_threshold": prob_val >= threshold,
            })
        ranked.sort(key=lambda item: item["confidence"], reverse=True)

        top_item = ranked[0]
        primary_label = top_item["label"]
        confidence = float(top_item["confidence"])

        healthy_prob = next((item["confidence"] for item in ranked if item["label"] == "Healthy"), 0.0)
        active_deficiencies = [
            item["label"] for item in ranked if item["label"] != "Healthy" and item["above_threshold"]
        ]

        if primary_label == "Healthy" and healthy_prob >= threshold:
            detected_labels = ["Healthy"]
            status_nutrisi = "SEHAT"
        elif active_deficiencies:
            detected_labels = active_deficiencies
            status_nutrisi = "DEFISIENSI_GANDA" if len(active_deficiencies) > 1 else "DEFISIENSI"
        else:
            detected_labels = [primary_label]
            status_nutrisi = "SEHAT" if primary_label == "Healthy" else "DEFISIENSI"

        # Gabungkan rekomendasi & unsur terkait dari semua kelas terdeteksi
        unsur_list: list[str] = []
        displays: list[str] = []
        recs: list[str] = []
        desc_parts: list[str] = []

        for lbl in detected_labels:
            kb = NUTRITION_KB.get(lbl, {})
            if kb.get("unsur_nutrisi") and kb["unsur_nutrisi"] not in unsur_list:
                unsur_list.append(kb["unsur_nutrisi"])
            displays.append(kb.get("display", lbl))
            if kb.get("description"):
                desc_parts.append(kb["description"])
            for r in kb.get("recommendations", []):
                if r not in recs:
                    recs.append(r)

        if not recs:
            recs = [
                "Periksa parameter EC (0.8 - 1.4 mS/cm) dan pH (5.5 - 6.5) larutan hidroponik.",
                "Lakukan pengecekan visual daun dan akar secara berkala.",
            ]

        display_joined = " + ".join(displays)
        kelas_summary = ", ".join(detected_labels)

        summary_parts = [
            f"Hasil deteksi nutrisi AI (EfficientNet-B0): {display_joined} "
            f"(keyakinan utama {confidence:.1%}, threshold {threshold:.0%}).",
            " ".join(desc_parts),
            (
                f"Komposisi warna daun: hijau ±{f['green_ratio']:.0%}, menguning ±{f['yellow_ratio']:.0%}, "
                f"kecokelatan ±{f['brown_ratio']:.0%}, gelap/keunguan ±{f['purple_dark_ratio']:.0%}."
            ),
            "Rekomendasi penanganan: " + " ".join(f"{i}) {r}" for i, r in enumerate(recs, 1)),
        ]
        if f["plant_coverage"] < 0.08:
            summary_parts.insert(
                1,
                "Catatan: area daun selada pada gambar relatif kecil; ambil foto lebih dekat dengan pencahayaan merata.",
            )

        return NutritionDetectionResult(
            kelas_nutrisi=kelas_summary,
            status_nutrisi=status_nutrisi,
            confidence=confidence,
            detected_labels=detected_labels,
            unsur_terkait=unsur_list,
            nutrition_result=display_joined,
            nutrient_condition_summary=" ".join(summary_parts),
            recommendations=recs,
            top_predictions=ranked,
            image_analysis={k: round(v, 4) for k, v in f.items()},
            threshold=threshold,
            task_mode=self._task_mode,
            model_source=source,
            model_version=version,
        )


nutrition_detector = LettuceNutritionDetector()
