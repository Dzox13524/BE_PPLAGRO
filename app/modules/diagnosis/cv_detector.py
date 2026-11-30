"""AI 2 - Lettuce Image Diagnosis (Computer Vision Adapter + Singleton).

Model dimuat SEKALI saat FastAPI lifespan startup (`lettuce_detector.load(...)`).

Dukungan Model:
1. **Ultralytics YOLO (Classification / Detection)**:
   Mendukung model YOLO format `.pt` (misal `best_lettuce_yolo26_v2.pt`).
   Mendukung Temperature Scaling post-processing menggunakan parameter dari `temperature.txt`
   untuk kalibrasi probabilitas kelas penyakit.
2. **PyTorch standard CNN** (`.pt`, `.pth`).
3. **TensorFlow/Keras** (`.h5`, `.keras`).
4. **ONNX Runtime** (`.onnx`).
5. **Fallback Heuristic** berbasis analisis ruang warna HSV untuk ketahanan sistem
   jika file model belum tersedia.
"""
from __future__ import annotations

import io
import logging
import os
import threading
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageEnhance, ImageFilter, ImageOps

from app.core.config import BASE_DIR, settings

logger = logging.getLogger(__name__)

# Atur direktori konfigurasi Ultralytics agar tidak gagal menulis ke roaming AppData
os.environ.setdefault("YOLO_CONFIG_DIR", str((BASE_DIR / ".ultralytics").resolve()))

# ---------------------------------------------------------------------------
# Label kelas model EfficientNetV2-S (model4), YOLO, dan Fallback
# ---------------------------------------------------------------------------
MODEL4_CLASSES: list[str] = [
    "Bacterial",
    "Downy_mildew",
    "Lettuce - Anthracnose",
    "Powdery_mildew",
    "Septoria_Blight",
    "Healthy",
    "Lettuce Mosaic Virus",
]

YOLO_CLASSES: list[str] = [
    "Bacterial",
    "Downy_mildew",
    "Lettuce Mosaic Virus",
    "Powdery_mildew",
    "Septoria_Blight",
]

FALLBACK_CLASSES: list[str] = [
    "Healthy",
    "Tip Burn",
    "Leaf Blight",
    "Downy Mildew",
]

_LABEL_CANONICAL_MAP: dict[str, str] = {
    "healthy": "Healthy",
    "bacterial": "Bacterial",
    "downy_mildew": "Downy_mildew",
    "downy mildew": "Downy_mildew",
    "powdery_mildew": "Powdery_mildew",
    "powdery mildew": "Powdery_mildew",
    "septoria_blight": "Septoria_Blight",
    "septoria blight": "Septoria_Blight",
    "lettuce mosaic virus": "Lettuce Mosaic Virus",
    "lettuce_mosaic_virus": "Lettuce Mosaic Virus",
    "lettuce - anthracnose": "Lettuce - Anthracnose",
    "anthracnose": "Lettuce - Anthracnose",
}


def normalize_disease_label(raw_label: str) -> str:
    clean = str(raw_label or "").strip()
    return _LABEL_CANONICAL_MAP.get(clean.lower(), clean)


# Gabungan seluruh label kelas yang didukung untuk filter & metadata
CLASS_LABELS: list[str] = list(dict.fromkeys([*MODEL4_CLASSES, *YOLO_CLASSES, *FALLBACK_CLASSES]))

IMG_SIZE = 300
IMAGENET_MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)
IMAGENET_STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)

# ---------------------------------------------------------------------------
# Basis pengetahuan penyakit selada (Knowledge Base)
# ---------------------------------------------------------------------------
DISEASE_KB: dict[str, dict[str, Any]] = {
    # --- Kelas Model YOLO ---
    "Bacterial": {
        "display": "Bacterial (Hawar Bakteri / Busuk Bakteri)",
        "disease_info": (
            "Penyakit hawar daun bakteri (Xanthomonas campestris pv. vitians atau Pseudomonas cichorii) pada selada. "
            "Gejala awal berupa bercak basah (water-soaked) kecil bersudut yang kemudian berubah warna menjadi cokelat "
            "hingga hitam, sering dikelilingi halo kekuningan. Pada kondisi lembap, bercak cepat meluas dan membusuk basah."
        ),
        "summary": "Terdeteksi infeksi bakteri pada helaian daun selada.",
        "treatments": [
            "Segera buang dan musnahkan daun atau tanaman terinfeksi agar tidak menular ke talang lain.",
            "Kurangi kelembapan lingkungan dan pastikan daun tidak terkena cipratan air atau tetesan embun pipa.",
            "Semprotkan bakterisida berbahan tembaga (copper hydroxide/oxychloride) atau agens hayati Bacillus subtilis sesuai dosis.",
            "Sterilkan netpot, talang, dan instalasi hidroponik dengan larutan klorin sebelum siklus tanam berikutnya.",
        ],
    },
    "Downy_mildew": {
        "display": "Downy Mildew (Embun Bulu)",
        "disease_info": (
            "Downy mildew disebabkan oleh oomycete Bremia lactucae. Gejala berupa bercak kuning pucat bersudut "
            "yang dibatasi tulang daun di permukaan atas helaian, dengan lapisan spora putih keabu-abuan seperti bulu halus "
            "di permukaan bawah daun. Berkembang pesat pada kelembapan tinggi (> 85%) dan suhu sejuk 15 - 20°C."
        ),
        "summary": "Terdapat indikasi infeksi embun bulu (Bremia lactucae) pada permukaan daun.",
        "treatments": [
            "Pisahkan tanaman terinfeksi dan segera pangkas daun-daun yang menunjukkan gejala.",
            "Turunkan kelembapan kanopi dengan menyalakan kipas/blower sirkulasi dan perbaiki ventilasi greenhouse.",
            "Aplikasikan fungisida spesifik oomycete (misal berbahan aktif mandipropamid atau metalaksil) sesuai anjuran.",
            "Gunakan varietas selada tahan Bremia lactucae untuk siklus penanaman selanjutnya.",
        ],
    },
    "Lettuce Mosaic Virus": {
        "display": "Lettuce Mosaic Virus (Virus Mosaik Selada)",
        "disease_info": (
            "Penyakit sistemik yang disebabkan oleh Lettuce Mosaic Virus (Potyvirus / LMV). Gejala meliputi pola mosaik belang "
            "hijau muda dan hijau tua pada daun, malformasi helai daun (berkerut/mengerut/lepuh), tepi daun bergelombang, "
            "serta pertumbuhan tanaman yang kerdil. Ditularkan melalui benih terinfeksi dan disebarkan vektor kutu daun (aphids)."
        ),
        "summary": "Terdeteksi gejala infeksi virus mosaik selada (LMV) yang memicu daun berkerut dan belang.",
        "treatments": [
            "Cabut dan musnahkan tanaman yang terinfeksi virus segera (tanaman terinfeksi virus tidak dapat diobati).",
            "Kendalikan vektor serangga (terutama kutu daun/aphids) menggunakan yellow sticky trap atau insektisida nabati/kontak.",
            "Gunakan benih bersertifikat bebas virus (LMV-free certified seeds).",
            "Bersihkan gulma di sekitar area instalasi yang berpotensi menjadi inang perantara kutu daun.",
        ],
    },
    "Powdery_mildew": {
        "display": "Powdery Mildew (Embun Tepung)",
        "disease_info": (
            "Disebabkan jamur Erysiphe cichoracearum (Golovinomyces cichoracearum). Gejala ditandai dengan munculnya bercak atau "
            "lapisan putih menyerupai bedak/tepung di permukaan daun. Daun yang terserang berat menguning, mengering, dan gugur. "
            "Jamur ini menyukai kelembapan relatif tinggi namun berkembang optimal tanpa adanya air bebas di permukaan daun."
        ),
        "summary": "Terdeteksi lapisan spora putih khas embun tepung pada permukaan daun.",
        "treatments": [
            "Pangkas dan buang helai daun yang tertutup lapisan embun tepung.",
            "Semprotkan larutan kalium bikarbonat (3 g/L) atau agen hayati Trichoderma harzianum / minyak nimba (neem oil).",
            "Hindari pemberian pupuk berkadar Nitrogen terlalu tinggi yang menyebabkan jaringan daun terlalu lunak.",
            "Tingkatkan ventilasi udara dan hindari penempatan tanaman yang terlalu rapat.",
        ],
    },
    "Septoria_Blight": {
        "display": "Septoria Blight (Hawar Daun Septoria)",
        "disease_info": (
            "Disebabkan oleh jamur Septoria lactucae. Gejala berupa bercak daun nekrotik tidak beraturan yang membesar, "
            "berwarna cokelat zaitun hingga cokelat tua dengan bintik-bintik hitam kecil (piknidia) di tengah bercak. Sering "
            "menyerang daun tua di bagian bawah terlebih dahulu dan menyebar ke atas lewat percikan air nutrisi."
        ),
        "summary": "Terdeteksi bercak nekrotik hawar Septoria dengan risiko penyebaran ke helai daun lain.",
        "treatments": [
            "Petik dan musnahkan daun-daun bagian bawah yang bergejala.",
            "Hindari penyiraman atau percikan air langsung ke atas daun (hindari overhead watering).",
            "Aplikasikan fungisida protektif berbahan tembaga atau fungisida kontak berspektrum luas sesuai petunjuk teknis.",
            "Pastikan sirkulasi udara baik dan bersihkan sisa-sisa daun mati di sekitar instalasi.",
        ],
    },
    "Lettuce - Anthracnose": {
        "display": "Anthracnose (Antraknosa Selada)",
        "disease_info": (
            "Penyakit antraknosa daun selada disebabkan oleh jamur Microdochium panattonianum (atau Colletotrichum spp.). "
            "Gejala awal berupa bercak kecil basah kecokelatan pada daun tua yang membesar menjadi bercak cokelat pucat "
            "hingga gelap dengan pusat cekung atau kering berlubang (shot-hole). Menyebar cepat lewat percikan air & kelembapan tinggi."
        ),
        "summary": "Terdeteksi bercak antraknosa akibat infeksi jamur Microdochium / Colletotrichum pada daun selada.",
        "treatments": [
            "Segera petik dan musnahkan helai daun atau tanaman yang bergejala antraknosa agar spora tidak menular.",
            "Hentikan percikan/penyiraman dari atas daun dan turunkan kelembapan greenhouse < 80% dengan ventilasi/kipas.",
            "Aplikasikan fungisida protektif berbahan aktif tembaga (copper) atau fungisida spesifik sesuai dosis label.",
            "Sterilkan talang, netpot, dan area instalasi setelah panen karena spora dapat bertahan di sisa jaringan tanaman.",
        ],
    },

    # --- Kelas Fallback / Kompatibilitas ---
    "Healthy": {
        "display": "Healthy (Sehat)",
        "disease_info": (
            "Tidak terdeteksi gejala penyakit. Daun berwarna hijau segar merata, turgor baik, "
            "tanpa bercak, klorosis, maupun nekrosis pada tepi daun."
        ),
        "summary": "Tanaman dalam kondisi sehat dan tumbuh normal.",
        "treatments": [
            "Pertahankan pH larutan 5.5 - 6.5 dan nutrisi 560 - 840 ppm (EC 0.8 - 1.2 mS/cm).",
            "Lanjutkan monitoring rutin minimal 2 kali seminggu.",
            "Jaga sirkulasi udara dan kebersihan instalasi hidroponik.",
        ],
    },
    "Tip Burn": {
        "display": "Tip Burn (Ujung Daun Terbakar)",
        "disease_info": (
            "Tip burn adalah gangguan fisiologis akibat kekurangan kalsium lokal pada jaringan daun muda yang tumbuh cepat. "
            "Gejala: tepi/ujung daun mengering, berwarna cokelat hingga hitam. Dipicu oleh transpirasi rendah, kelembapan tinggi, "
            "suhu panas, atau EC/PPM terlalu tinggi."
        ),
        "summary": "Terjadi kerusakan jaringan pada tepi daun yang menandakan distribusi kalsium terganggu.",
        "treatments": [
            "Tambahkan sumber kalsium (Calcium Nitrate / Kalsium Nitrat) pada larutan nutrisi A.",
            "Turunkan konsentrasi nutrisi bila PPM > 840 untuk mengurangi stres osmotik.",
            "Tingkatkan sirkulasi udara (kipas) agar transpirasi lancar, terutama malam hari.",
            "Hindari suhu > 26°C dengan paranet/naungan; potong daun yang terdampak parah.",
        ],
    },
    "Leaf Blight": {
        "display": "Leaf Blight (Hawar Daun)",
        "disease_info": (
            "Hawar daun disebabkan jamur atau bakteri (mis. Alternaria, Xanthomonas campestris pv. vitians). "
            "Gejala: bercak cokelat kehitaman berbentuk tidak beraturan di helaian daun yang meluas dan menyatu.",
        ),
        "summary": "Terdapat bercak nekrotik pada helaian daun yang mengindikasikan infeksi hawar.",
        "treatments": [
            "Segera buang dan musnahkan daun/tanaman yang terinfeksi agar tidak menular.",
            "Kurangi kelembapan dan hindari penyiraman dari atas daun; perbaiki jarak tanam.",
            "Aplikasikan bakterisida/fungisida tembaga atau agens hayati sesuai dosis.",
        ],
    },
    "Downy Mildew": {
        "display": "Downy Mildew (Embun Bulu)",
        "disease_info": (
            "Downy mildew disebabkan oomycete Bremia lactucae. Gejala: bercak kuning pucat bersudut "
            "dibatasi tulang daun di permukaan atas, dengan lapisan spora putih keabu-abuan di bawah daun.",
        ),
        "summary": "Terdapat bercak kuning bersudut dan indikasi lapisan keabu-abuan khas embun bulu.",
        "treatments": [
            "Pisahkan tanaman terinfeksi dan buang daun bergejala.",
            "Turunkan kelembapan (ventilasi, kipas) dan hindari daun basah lebih dari 4 jam.",
            "Aplikasikan fungisida sistemik untuk oomycete sesuai petunjuk teknis.",
        ],
    },
}


@dataclass
class DiagnosisResult:
    diagnosis_label: str
    diagnosis_result: str
    confidence: float
    severity: str
    nutrient_condition: str
    disease_info: str
    plant_condition_summary: str
    treatment_recommendations: list[str] = field(default_factory=list)
    top_predictions: list[dict[str, Any]] = field(default_factory=list)
    image_analysis: dict[str, Any] = field(default_factory=dict)
    warning_note: str | None = None
    model_source: str = "FALLBACK_HEURISTIC"
    model_version: str = "hsv-color-heuristic-v1"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _softmax(x: np.ndarray) -> np.ndarray:
    e = np.exp(x - np.max(x))
    return e / e.sum()


class LettuceDiagnosisDetector:
    """Singleton adapter untuk model diagnosis citra selada berbasis YOLO & CNN."""

    _instance: "LettuceDiagnosisDetector | None" = None
    _lock = threading.Lock()

    def __new__(cls) -> "LettuceDiagnosisDetector":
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
        self._backend: str | None = None  # "efficientnet_v2_s" | "yolo" | "torch" | "keras" | "onnx"
        self._temperature: float = 1.0
        self._low_conf_threshold: float = 0.55
        self._img_size: int = IMG_SIZE
        self._mean: np.ndarray = IMAGENET_MEAN
        self._std: np.ndarray = IMAGENET_STD
        self._classes: list[str] = list(CLASS_LABELS)
        self.model_version = "hsv-color-heuristic-v1"
        self.is_loaded = False
        self._initialized = True

    @staticmethod
    def _build_torch_classifier(model_name: str, num_classes: int, dropout: float = 0.35):
        import torch.nn as nn
        from torchvision import models

        name = model_name.lower()
        if "efficientnet_v2_s" in name:
            net = models.efficientnet_v2_s(weights=None)
        elif "efficientnet_v2_m" in name:
            net = models.efficientnet_v2_m(weights=None)
        elif "efficientnet_b0" in name:
            net = models.efficientnet_b0(weights=None)
        else:
            builder = getattr(models, name, None)
            if builder is None:
                raise RuntimeError(f"Arsitektur torchvision '{model_name}' tidak dikenali.")
            net = builder(weights=None)

        in_features = net.classifier[1].in_features
        net.classifier = nn.Sequential(
            nn.Dropout(p=dropout, inplace=True),
            nn.Linear(in_features, num_classes),
        )
        return net

    # ------------------------------------------------------------------ load
    def load(self, model_dir: Path | None = None) -> None:
        import json

        model_dir = model_dir or settings.ML_MODELS_DIR
        possible_dirs = [
            model_dir,
            BASE_DIR / "ml_models",
            BASE_DIR.parent / "model4",
            BASE_DIR.parent / "model",
        ]

        # 1. Cari file model
        model_path: Path | None = None
        candidate_names = [
            getattr(settings, "DIAGNOSIS_MODEL_FILE", "best_efficientnet_v2_s_disease_lettuce_7cls.pth"),
            "best_efficientnet_v2_s_disease_lettuce_7cls.pth",
            "best_lettuce_yolo26_v2.pt",
            "lettuce_diagnosis.pt",
        ]
        for pdir in possible_dirs:
            for name in candidate_names:
                candidate = pdir / name
                if candidate.exists():
                    model_path = candidate
                    break
            if model_path:
                break

        if not model_path or not model_path.exists():
            logger.warning("[AI-2] File model diagnosis tidak ditemukan di %s - memakai fallback heuristic.", model_dir)
            self.is_loaded = True
            return

        # 2. Baca metadata opsional di sekitar model
        meta: dict[str, Any] = {}
        for meta_name in ("disease_model_metadata.json", "model_metadata.json"):
            mpath = model_path.parent / meta_name
            if mpath.exists():
                try:
                    loaded = json.loads(mpath.read_text(encoding="utf-8"))
                    if isinstance(loaded, dict):
                        meta = loaded
                        break
                except Exception as exc:
                    logger.warning("[AI-2] Gagal membaca metadata %s: %s", mpath, exc)

        suffix = model_path.suffix.lower()
        is_yolo_file = "yolo" in model_path.name.lower() or suffix == ".pt"
        logger.info("[AI-2] Memuat model diagnosis dari %s ...", model_path)

        # 3. PyTorch CNN checkpoint (mis. EfficientNetV2-S `.pth` dari model4)
        if suffix == ".pth" and not is_yolo_file:
            try:
                import torch  # noqa: WPS433

                ckpt = torch.load(str(model_path), map_location="cpu", weights_only=False)
                if isinstance(ckpt, dict) and ("state_dict" in ckpt or "model_state_dict" in ckpt):
                    model_name = str(ckpt.get("model_name") or meta.get("model_name") or "efficientnet_v2_s")
                    raw_classes = list(ckpt.get("class_names") or meta.get("class_names") or MODEL4_CLASSES)
                    classes = [normalize_disease_label(str(c)) for c in raw_classes]
                    img_size = int(ckpt.get("img_size") or meta.get("img_size") or IMG_SIZE)
                    dropout = float(ckpt.get("dropout") or 0.35)
                    temp_raw = ckpt.get("temperature") or meta.get("temperature")
                    self._temperature = float(temp_raw) if temp_raw and float(temp_raw) > 0 else 1.0
                    low_conf_raw = ckpt.get("low_conf_threshold") or meta.get("low_conf_threshold")
                    if low_conf_raw and 0.1 < float(low_conf_raw) < 0.95:
                        self._low_conf_threshold = float(low_conf_raw)

                    mean_cfg = meta.get("mean")
                    std_cfg = meta.get("std")
                    if isinstance(mean_cfg, list) and len(mean_cfg) == 3:
                        self._mean = np.array(mean_cfg, dtype=np.float32)
                    if isinstance(std_cfg, list) and len(std_cfg) == 3:
                        self._std = np.array(std_cfg, dtype=np.float32)

                    state_dict = ckpt.get("state_dict") or ckpt.get("model_state_dict")
                    net = self._build_torch_classifier(model_name, num_classes=len(classes), dropout=dropout)
                    net.load_state_dict(state_dict, strict=True)
                    net.eval()

                    self._model = net
                    self._backend = model_name
                    self._classes = classes
                    self._img_size = img_size
                    self.model_version = (
                        f"{model_path.name} ({model_name}, {len(classes)} cls, img={img_size}, T={self._temperature:.3f})"
                    )
                    logger.info(
                        "[AI-2] Model %s (%d kelas: %s, img=%d, T=%.4f) berhasil dimuat dari %s",
                        model_name,
                        len(self._classes),
                        ", ".join(self._classes),
                        self._img_size,
                        self._temperature,
                        model_path,
                    )
                    self.is_loaded = True
                    return
            except Exception as pth_err:
                logger.warning("[AI-2] Gagal memuat checkpoint PyTorch %s: %s", model_path, pth_err)

        # 4. Temperature scaling eksternal (umumnya untuk YOLO)
        temp_file = getattr(settings, "DIAGNOSIS_TEMPERATURE_FILE", "temperature.txt")
        for pdir in possible_dirs:
            tcandidate = pdir / temp_file
            if tcandidate.exists():
                try:
                    val = float(tcandidate.read_text(encoding="utf-8").strip())
                    if val > 0:
                        self._temperature = val
                        logger.info("[AI-2] Ditemukan file temperature scaling (%s): T=%.6f", tcandidate, val)
                except Exception as exc:
                    logger.warning("[AI-2] Gagal membaca temperature scaling dari %s: %s", tcandidate, exc)
                break

        # 5. Mencoba memuat model menggunakan Ultralytics YOLO
        if is_yolo_file or suffix == ".pt":
            try:
                from ultralytics import YOLO  # noqa: WPS433

                yolo = YOLO(str(model_path))
                self._model = yolo
                self._backend = "yolo"
                self._img_size = 224
                if hasattr(yolo, "names") and isinstance(yolo.names, dict):
                    self._classes = [normalize_disease_label(str(yolo.names[i])) for i in sorted(yolo.names.keys())]
                self.model_version = f"{model_path.name} (YOLO, T={self._temperature:.3f})"
                logger.info(
                    "[AI-2] Model YOLO (%d kelas: %s) berhasil dimuat dari %s dengan T=%.4f",
                    len(self._classes),
                    ", ".join(self._classes),
                    model_path,
                    self._temperature,
                )
                self.is_loaded = True
                return
            except Exception as yolo_err:
                logger.warning("[AI-2] Ultralytics YOLO load gagal: %s. Mencoba PyTorch standard...", yolo_err)

        # 6. Standard PyTorch fallback (model object utuh)
        if suffix in (".pt", ".pth"):
            try:
                import torch  # noqa: WPS433

                self._model = torch.load(str(model_path), map_location="cpu", weights_only=False)
                if hasattr(self._model, "eval"):
                    self._model.eval()
                self._backend = "torch"
                self.model_version = model_path.name
                logger.info("[AI-2] Model PyTorch berhasil dimuat dari %s", model_path)
                self.is_loaded = True
                return
            except Exception as torch_err:
                logger.warning("[AI-2] PyTorch standard load gagal: %s", torch_err)

        # 5. Keras / TensorFlow
        if suffix in (".h5", ".keras"):
            try:
                import tensorflow as tf  # noqa: WPS433

                self._model = tf.keras.models.load_model(str(model_path))
                self._backend = "keras"
                self.model_version = model_path.name
                logger.info("[AI-2] Model Keras berhasil dimuat dari %s", model_path)
                self.is_loaded = True
                return
            except Exception as keras_err:
                logger.warning("[AI-2] Keras load gagal: %s", keras_err)

        # 6. ONNX
        if suffix == ".onnx":
            try:
                import onnxruntime as ort  # noqa: WPS433

                self._model = ort.InferenceSession(str(model_path), providers=["CPUExecutionProvider"])
                self._backend = "onnx"
                self.model_version = model_path.name
                logger.info("[AI-2] Model ONNX berhasil dimuat dari %s", model_path)
                self.is_loaded = True
                return
            except Exception as onnx_err:
                logger.warning("[AI-2] ONNX load gagal: %s", onnx_err)

        logger.warning("[AI-2] Tidak dapat menginisialisasi model %s. Memakai fallback heuristic.", model_path)
        self._model, self._backend = None, None
        self.is_loaded = True

    @property
    def mode(self) -> str:
        return f"AI_MODEL:{self._backend}" if self._model is not None else "FALLBACK_HEURISTIC"

    # --------------------------------------------------------------- predict
    def predict(self, image_bytes: bytes) -> DiagnosisResult:
        image = Image.open(io.BytesIO(image_bytes))
        image = ImageOps.exif_transpose(image).convert("RGB")
        features = self._extract_color_features(image)

        probs: np.ndarray | None = None
        source, version = "FALLBACK_HEURISTIC", "hsv-color-heuristic-v1"
        classes = self._classes if (self._classes and len(self._classes) > 0) else CLASS_LABELS

        if self._model is not None:
            try:
                if self._backend == "yolo":
                    probs = self._predict_with_yolo(image)
                    source = "AI_MODEL:yolo"
                    version = self.model_version
                    classes = self._classes
                else:
                    probs = self._predict_with_cnn_multicrop(image)
                    source = f"AI_MODEL:{self._backend}"
                    version = self.model_version
            except Exception:
                logger.exception("[AI-2] Inference model gagal - memakai fallback heuristic")
                probs = None

        if probs is None:
            probs = self._heuristic_probabilities(features)
            source, version = "FALLBACK_HEURISTIC", "hsv-color-heuristic-v1"
            classes = FALLBACK_CLASSES

        return self._build_result(probs, features, source, version, classes=classes)

    # ------------------------------------------------------- YOLO inference
    def _predict_with_yolo(self, image: Image.Image) -> np.ndarray:
        results = self._model.predict(image, verbose=False)
        r = results[0]
        if hasattr(r, "probs") and r.probs is not None:
            raw_probs = r.probs.data.cpu().numpy().astype(np.float64)
        else:
            raise RuntimeError("Hasil prediksi YOLO tidak memiliki atribut `probs` (bukan model klasifikasi).")

        # Terapkan Temperature Scaling jika parameter T dikonfigurasi
        if self._temperature > 0 and abs(self._temperature - 1.0) > 1e-4:
            logits = np.log(np.clip(raw_probs, 1e-9, 1.0))
            return _softmax(logits / self._temperature)

        return raw_probs

    # ---------------------------------------------------- CNN model inference
    def _preprocess_cnn_image(self, image: Image.Image) -> np.ndarray:
        img_size = self._img_size or IMG_SIZE
        arr = np.asarray(image.resize((img_size, img_size), Image.Resampling.BILINEAR), dtype=np.float32) / 255.0
        return (arr - self._mean) / self._std

    def _logits_to_probs(self, logits: np.ndarray) -> np.ndarray:
        logits = np.asarray(logits, dtype=np.float64).ravel()
        already_prob = np.all(logits >= 0) and abs(float(logits.sum()) - 1.0) < 1e-3
        if already_prob:
            if self._temperature > 0 and abs(self._temperature - 1.0) > 1e-4:
                return _softmax(np.log(np.clip(logits, 1e-9, 1.0)) / self._temperature)
            return logits
        if self._temperature > 0 and abs(self._temperature - 1.0) > 1e-4:
            logits = logits / self._temperature
        return _softmax(logits)

    def _predict_cnn_batch(self, images: list[Image.Image]) -> list[np.ndarray]:
        arrs = np.stack([self._preprocess_cnn_image(im) for im in images], axis=0)
        if self._backend in ("torch", "efficientnet_v2_s", "efficientnet_v2_m", "efficientnet_b0"):
            import torch  # noqa: WPS433

            tensor = torch.from_numpy(arrs.transpose(0, 3, 1, 2))
            with torch.no_grad():
                output = self._model(tensor)
            raw_batch = output.detach().cpu().numpy()
        elif self._backend == "keras":
            raw_batch = np.asarray(self._model.predict(arrs, verbose=0))
        elif self._backend == "onnx":
            input_name = self._model.get_inputs()[0].name
            raw_batch = np.asarray(self._model.run(None, {input_name: arrs.transpose(0, 3, 1, 2).astype(np.float32)})[0])
        else:
            raise RuntimeError("Backend model tidak dikenal")
        return [self._logits_to_probs(row) for row in raw_batch]

    def _predict_with_cnn(self, image: Image.Image) -> np.ndarray:
        return self._predict_cnn_batch([image])[0]

    @staticmethod
    def _segment_symptom_crops(image: Image.Image) -> tuple[list[Image.Image], float]:
        """Segmentasi otomatis area gejala di dalam daun dengan filter silau pipa PVC putih."""
        w, h = image.size
        small = image.resize((256, 256), Image.Resampling.BILINEAR)
        hsv = np.asarray(small.convert("HSV"), dtype=np.float32)
        hue = hsv[..., 0] * (360.0 / 255.0)
        sat = hsv[..., 1] / 255.0
        val = hsv[..., 2] / 255.0

        green = (hue >= 65) & (hue <= 170) & (sat >= 0.20) & (val >= 0.15)
        yellow = (hue >= 38) & (hue < 65) & (sat >= 0.25) & (val >= 0.30)
        brown = (hue >= 5) & (hue < 38) & (sat >= 0.20) & (val >= 0.08) & (val < 0.78)
        plant_core = (green | yellow | brown).astype(np.uint8) * 255

        # Closing ketat (9px) agar celah daun yang memperlihatkan pipa PVC putih tidak ikut terjembatani
        mask_img = Image.fromarray(plant_core).filter(ImageFilter.MaxFilter(9)).filter(ImageFilter.MinFilter(9))
        inner_leaf = np.asarray(mask_img.filter(ImageFilter.MinFilter(7))) > 128

        # Abaikan highlight silau keras (val > 0.86) agar fokus tertuju pada serbuk/bercak di daun
        powdery = inner_leaf & (sat < 0.28) & (val >= 0.42) & (val <= 0.86)
        symptom = (
            powdery.astype(np.float32) * 1.3
            + (inner_leaf & brown).astype(np.float32) * 1.5
            + (inner_leaf & yellow).astype(np.float32) * 1.0
        )
        csum = np.pad(symptom, ((1, 0), (1, 0))).cumsum(axis=0).cumsum(axis=1)

        crops: list[Image.Image] = []
        primary_score = 0.0
        for idx, win in enumerate((96, 128)):
            box_scores = csum[win:, win:] - csum[:-win, win:] - csum[win:, :-win] + csum[:-win, :-win]
            max_score = float(box_scores.max())
            if idx == 0:
                primary_score = max_score
            if max_score >= 80.0:
                by, bx = np.unravel_index(np.argmax(box_scores), box_scores.shape)
                crops.append(
                    image.crop((
                        int((bx / 256.0) * w),
                        int((by / 256.0) * h),
                        int(((bx + win) / 256.0) * w),
                        int(((by + win) / 256.0) * h),
                    ))
                )
        return crops, primary_score

    def _predict_with_cnn_multicrop(self, image: Image.Image) -> np.ndarray:
        """Test-Time Augmentation (flip + kontras/kecerahan) + multi-crop segmentasi area gejala bebas silau."""
        w, h = image.size
        if w < 64 or h < 64:
            return self._predict_with_cnn(image)

        center = image.crop((int(w * 0.18), int(h * 0.18), int(w * 0.82), int(h * 0.82)))
        views: list[Image.Image] = [image, ImageOps.mirror(image), center]
        weights: list[float] = [0.22, 0.12, 0.16]

        symptom_crops, hotspot_score = self._segment_symptom_crops(image)
        if symptom_crops:
            c0 = symptom_crops[0]
            c0_enh = ImageEnhance.Contrast(ImageEnhance.Brightness(c0).enhance(0.92)).enhance(1.15)
            views.extend([c0, ImageOps.mirror(c0), c0_enh])
            weights.extend([0.20, 0.12, 0.10] if hotspot_score >= 600.0 else [0.10, 0.06, 0.06])
            if len(symptom_crops) > 1:
                views.append(symptom_crops[1])
                weights.append(0.08)
        else:
            views.extend([
                image.crop((0, 0, int(w * 0.65), int(h * 0.65))),
                image.crop((int(w * 0.35), 0, w, int(h * 0.65))),
                image.crop((0, int(h * 0.35), int(w * 0.65), h)),
                image.crop((int(w * 0.35), int(h * 0.35), w, h)),
            ])
            weights.extend([0.125, 0.125, 0.125, 0.125])

        weight_arr = np.array(weights, dtype=np.float64)
        weight_arr /= weight_arr.sum()
        prob_rows = np.stack(self._predict_cnn_batch(views), axis=0)
        blended = (prob_rows * weight_arr[:, None]).sum(axis=0)
        total = float(blended.sum())
        return (blended / total) if total > 0 else prob_rows[0]

    # ------------------------------------------------ fallback: color features
    @staticmethod
    def _extract_color_features(image: Image.Image) -> dict[str, float]:
        img = image.copy()
        img.thumbnail((256, 256))
        hsv = np.asarray(img.convert("HSV"), dtype=np.float32)
        h = hsv[..., 0] * (360.0 / 255.0)
        s = hsv[..., 1] / 255.0
        v = hsv[..., 2] / 255.0

        green = (h >= 65) & (h <= 170) & (s >= 0.20) & (v >= 0.15)
        yellow = (h >= 40) & (h < 65) & (s >= 0.30) & (v >= 0.35)
        brown = (h >= 5) & (h < 40) & (s >= 0.25) & (v >= 0.10) & (v < 0.75)
        dark = v < 0.15
        gray_white = (s < 0.12) & (v >= 0.55)
        plant = green | yellow | brown

        rows, cols = plant.shape
        margin = max(1, int(0.2 * min(rows, cols)))
        border = np.ones_like(plant, dtype=bool)
        border[margin:-margin, margin:-margin] = False

        total = float(plant.size)
        plant_n = max(float(plant.sum()), 1.0)
        plant_border = max(float((plant & border).sum()), 1.0)
        plant_center = max(float((plant & ~border).sum()), 1.0)

        return {
            "plant_coverage": float(plant.sum()) / total,
            "green_ratio": float(green.sum()) / plant_n,
            "yellow_ratio": float(yellow.sum()) / plant_n,
            "brown_ratio": float(brown.sum()) / plant_n,
            "brown_edge_ratio": float((brown & border).sum()) / plant_border,
            "brown_center_ratio": float((brown & ~border).sum()) / plant_center,
            "dark_ratio": float(dark.sum()) / total,
            "gray_white_ratio": float(gray_white.sum()) / total,
            "mean_plant_saturation": float(s[plant].mean()) if plant.any() else 0.0,
            "mean_plant_brightness": float(v[plant].mean()) if plant.any() else 0.0,
        }

    @staticmethod
    def _heuristic_probabilities(f: dict[str, float]) -> np.ndarray:
        g, y, b = f["green_ratio"], f["yellow_ratio"], f["brown_ratio"]
        logits = np.array([
            0.8 + 4.0 * g - 5.0 * y - 7.0 * b,                                       # Healthy
            -1.0 + 9.0 * f["brown_edge_ratio"] + 2.0 * b,                            # Tip Burn
            -1.0 + 8.0 * f["brown_center_ratio"] + 3.0 * min(f["dark_ratio"], 0.3),  # Leaf Blight
            -1.2 + 6.0 * y + 4.0 * min(f["gray_white_ratio"], 0.5),                  # Downy Mildew
        ], dtype=np.float64)
        probs = _softmax(logits * 1.5)
        if f["plant_coverage"] < 0.08:
            probs = 0.5 * probs + 0.5 * np.full_like(probs, 1.0 / len(probs))
        return probs

    # ----------------------------------------------------------- result builder
    @staticmethod
    def _analyze_nutrients(label: str, f: dict[str, float]) -> str:
        notes: list[str] = []
        if label == "Tip Burn":
            notes.append("Indikasi kekurangan Kalsium (Ca) pada jaringan daun muda; "
                         "dapat diperparah PPM/EC terlalu tinggi atau transpirasi rendah.")
        elif label == "Bacterial":
            notes.append("Gejala hawar/busuk bakteri diperparah daun terlalu sukulen akibat kelebihan Nitrogen (N). "
                         "Kurangi suplai N dan pastikan sirkulasi udara baik.")
        elif label in ("Downy_mildew", "Downy Mildew"):
            notes.append("Infeksi jamur embun bulu (Bremia lactucae). Jaga keseimbangan hara AB Mix dan kurangi kelembapan kanopi.")
        elif label == "Lettuce Mosaic Virus":
            notes.append("Gejala malformasi akibat infeksi sistemik virus mosaik (LMV); bukan defisiensi hara langsung, "
                         "namun nutrisi optimal menjaga daya tahan tanaman lain di sekitarnya.")
        elif label == "Powdery_mildew":
            notes.append("Infeksi embun tepung. Hindari kelebihan Nitrogen yang menyebabkan daun terlalu lunak dan mudah ditembus spora.")
        elif label == "Septoria_Blight":
            notes.append("Hawar daun Septoria. Pastikan kecukupan Kalium (K) untuk memperkuat ketahanan dinding sel daun terhadap penetrasi jamur.")
        elif label == "Lettuce - Anthracnose":
            notes.append("Infeksi jamur Antraknosa. Jaga keseimbangan Kalium (K) & Kalsium (Ca) untuk ketahanan kutikula daun dan kurangi kelembapan.")

        if f["yellow_ratio"] >= 0.20 and label not in ("Downy_mildew", "Downy Mildew", "Lettuce Mosaic Virus"):
            notes.append("Terdeteksi klorosis/menguning merata: kemungkinan kekurangan Nitrogen (N).")
        if (label == "Healthy" and f["green_ratio"] >= 0.9
                and f["mean_plant_brightness"] < 0.35 and f["mean_plant_saturation"] > 0.55):
            notes.append("Daun hijau sangat gelap: kemungkinan kelebihan Nitrogen.")
        if not notes:
            notes.append("Normal - ketersediaan hara dalam rentang stabil.")
        return " ".join(notes)

    @staticmethod
    def _severity(label: str, f: dict[str, float], confidence: float) -> str:
        if label == "Healthy":
            return "NONE"
        affected = f["yellow_ratio"] + f["brown_ratio"]
        if confidence >= 0.85 or affected >= 0.25:
            return "BERAT"
        if confidence >= 0.55 or affected >= 0.10:
            return "SEDANG"
        return "RINGAN"

    def _build_result(
        self,
        probs: np.ndarray,
        f: dict[str, float],
        source: str,
        version: str,
        classes: list[str] | None = None,
    ) -> DiagnosisResult:
        classes = classes or self._classes or CLASS_LABELS
        idx = int(np.argmax(probs))
        label = classes[idx] if idx < len(classes) else "Unknown"
        confidence = float(round(float(probs[idx]), 4))

        kb = DISEASE_KB.get(label)
        if not kb:
            # Fallback untuk label lain yang belum terdaftar di DISEASE_KB
            clean_display = label.replace("_", " ").title()
            kb = {
                "display": f"{clean_display} (Terdeteksi)",
                "disease_info": f"Terdeteksi indikasi penyakit selada kelas {clean_display}.",
                "summary": f"Tanaman terindikasi mengalami gejala {clean_display}.",
                "treatments": [
                    "Lakukan observasi visual menyeluruh pada permukaan daun.",
                    "Periksa stabilitas parameter larutan hidroponik (pH 5.5 - 6.5, EC 0.8 - 1.2 mS/cm).",
                    "Pisahkan tanaman terinfeksi dari talang utama untuk mencegah penularan.",
                ],
            }

        severity = self._severity(label, f, confidence)
        nutrient = self._analyze_nutrients(label, f)

        ranking: list[dict[str, Any]] = []
        for i, p in enumerate(probs):
            c_label = classes[i] if i < len(classes) else f"Class_{i}"
            c_kb = DISEASE_KB.get(c_label, {})
            c_display = c_kb.get("display", c_label.replace("_", " ").title())
            ranking.append({
                "label": c_label,
                "display": c_display,
                "confidence": round(float(p), 4),
            })
        ranking.sort(key=lambda item: item["confidence"], reverse=True)

        treatments = list(kb.get("treatments", []))
        summary_parts = [
            f"Hasil analisis AI: tanaman terdeteksi {kb['display']} dengan keyakinan {confidence:.1%}"
            + (f" (tingkat keparahan: {severity})." if severity != "NONE" else "."),
            kb["summary"],
            f"Komposisi warna daun: hijau sehat ±{f['green_ratio']:.0%}, menguning ±{f['yellow_ratio']:.0%}, "
            f"kecokelatan/nekrosis ±{f['brown_ratio']:.0%}.",
            f"Kondisi nutrisi: {nutrient}",
            "Rekomendasi penanganan: " + " ".join(f"{i}) {t}" for i, t in enumerate(treatments, 1)),
        ]
        if f["plant_coverage"] < 0.08:
            summary_parts.insert(1, "Catatan: objek tanaman pada gambar kurang terlihat jelas; "
                                    "ambil ulang foto daun dari jarak dekat dengan pencahayaan cukup.")

        low_conf = self._low_conf_threshold or 0.55
        runner_up = ranking[1] if len(ranking) > 1 else None
        non_healthy_top = next((r for r in ranking if r["label"] != "Healthy"), None)
        warning_note: str | None = None

        if confidence < low_conf:
            cand_info = (
                f" Kandidat terdekat lainnya: {runner_up['display']} ({runner_up['confidence']:.1%})."
                if runner_up and runner_up["confidence"] >= 0.10
                else ""
            )
            warning_note = (
                f"Keyakinan AI rendah ({confidence:.1%} < {low_conf:.0%}).{cand_info} "
                "Disarankan foto lebih dekat pada daun bergejala dan lakukan verifikasi visual."
            )
        elif label == "Healthy":
            has_spot_signal = (
                (non_healthy_top is not None and non_healthy_top["confidence"] >= 0.15)
                or confidence < 0.72
                or f["brown_ratio"] >= 0.03
                or f["brown_center_ratio"] >= 0.03
                or f["yellow_ratio"] >= 0.12
            )
            if has_spot_signal:
                cand_info = (
                    f" Kandidat lain yang terdeteksi: {non_healthy_top['display']} ({non_healthy_top['confidence']:.1%})."
                    if non_healthy_top and non_healthy_top["confidence"] >= 0.08
                    else ""
                )
                warning_note = (
                    f"Daun terprediksi Sehat ({confidence:.1%}), namun terdapat variasi warna/bercak lokal.{cand_info} "
                    "Bila ada bercak kecil atau gejala di luar 7 kelas model (mis. mata kodok), "
                    "silakan foto/crop lebih dekat ke area bercak dan periksa fisik daun."
                )

        if warning_note:
            summary_parts.append(warning_note)

        return DiagnosisResult(
            diagnosis_label=label,
            diagnosis_result=kb["display"],
            confidence=confidence,
            severity=severity,
            nutrient_condition=nutrient,
            disease_info=kb["disease_info"],
            plant_condition_summary=" ".join(summary_parts),
            treatment_recommendations=treatments,
            top_predictions=ranking,
            image_analysis={k: round(v, 4) for k, v in f.items()},
            warning_note=warning_note,
            model_source=source,
            model_version=version,
        )


lettuce_detector = LettuceDiagnosisDetector()
