"""Validasi citra input agar foto non-selada (seperti foto manusia atau objek lain) ditolak sebelum diagnosis."""
from __future__ import annotations

import io
import logging
import threading
from typing import Any

from fastapi import status
from PIL import Image, ImageOps

from app.common.exceptions import AppException
from app.modules.diagnosis.cv_detector import LettuceDiagnosisDetector

logger = logging.getLogger(__name__)

# Kelas COCO yang masih wajar muncul di sekitar pot/instalasi selada hidroponik
_ALLOWED_COCO_LABELS = {"potted plant", "broccoli", "vase", "bowl"}


class LeafImageValidator:
    """Singleton validator 2-lapis: deteksi objek non-tanaman (SSDLite COCO) + cakupan warna vegetasi."""

    _instance: "LeafImageValidator | None" = None
    _lock = threading.Lock()

    def __new__(cls) -> "LeafImageValidator":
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
        self._detector: Any = None
        self._transforms: Any = None
        self._categories: list[str] = []
        self.is_loaded = False
        self._initialized = True

    def load(self) -> None:
        """Muat SSDLite320 MobileNetV3 (COCO) sekali saat startup."""
        try:
            from torchvision.models.detection import (
                SSDLite320_MobileNet_V3_Large_Weights,
                ssdlite320_mobilenet_v3_large,
            )

            weights = SSDLite320_MobileNet_V3_Large_Weights.DEFAULT
            self._detector = ssdlite320_mobilenet_v3_large(weights=weights).eval()
            self._transforms = weights.transforms()
            self._categories = list(weights.meta.get("categories", []))
            logger.info("[LeafGate] SSDLite320 MobileNetV3-Large berhasil dimuat untuk validasi non-selada.")
        except Exception as exc:
            logger.warning("[LeafGate] SSDLite tidak dapat dimuat (%s) - memakai validasi warna daun saja.", exc)
            self._detector = None
        self.is_loaded = True

    @property
    def mode(self) -> str:
        return "SSDLITE+COLOR_GATE" if self._detector is not None else "COLOR_GATE_ONLY"

    def _detect_non_leaf_object(self, image: Image.Image) -> str | None:
        """Kembalikan kategori objek non-selada jika terdeteksi dominan, atau None jika aman."""
        if self._detector is None or self._transforms is None:
            return None

        import torch

        img_area = max(float(image.width * image.height), 1.0)
        with torch.no_grad():
            out = self._detector([self._transforms(image)])[0]

        for label_id, score, box in zip(out["labels"], out["scores"], out["boxes"]):
            sc = float(score)
            if sc < 0.55:
                continue
            idx = int(label_id)
            cat = self._categories[idx] if idx < len(self._categories) else "object"
            area_ratio = float((box[2] - box[0]) * (box[3] - box[1])) / img_area

            if cat == "person":
                if (sc >= 0.55 and area_ratio >= 0.10) or (sc >= 0.75 and area_ratio >= 0.06):
                    return "person"
            elif cat not in _ALLOWED_COCO_LABELS and sc >= 0.55 and area_ratio >= 0.12:
                return cat
        return None

    def validate(self, image_bytes: bytes) -> None:
        """Tolak gambar bila bukan daun selada (raise AppException 422)."""
        image = Image.open(io.BytesIO(image_bytes))
        image = ImageOps.exif_transpose(image).convert("RGB")

        detected_obj = self._detect_non_leaf_object(image)
        if detected_obj == "person":
            raise AppException(
                "Foto terdeteksi sebagai manusia/orang, bukan daun selada. Harap unggah foto daun selada.",
                status.HTTP_422_UNPROCESSABLE_ENTITY,
            )
        if detected_obj is not None:
            raise AppException(
                f"Foto terdeteksi sebagai objek lain ({detected_obj}), bukan daun selada. Harap unggah foto daun selada.",
                status.HTTP_422_UNPROCESSABLE_ENTITY,
            )

        features = LettuceDiagnosisDetector._extract_color_features(image)
        plant_cov = features["plant_coverage"]
        green_cov = plant_cov * features["green_ratio"]
        yellow_cov = plant_cov * features["yellow_ratio"]

        if plant_cov < 0.10 or (green_cov < 0.06 and yellow_cov < 0.08):
            raise AppException(
                "Foto tidak terdeteksi sebagai daun selada. Pastikan foto menampilkan daun selada dengan jelas.",
                status.HTTP_422_UNPROCESSABLE_ENTITY,
            )


leaf_validator = LeafImageValidator()
