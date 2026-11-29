# ml_models/

Letakkan file model hasil training di folder ini. Nama file dapat diatur lewat `.env`.

| AI | File default | Format didukung | Lokasi kode loader |
|----|--------------|-----------------|--------------------|
| AI Diagnosis Citra Selada | `best_efficientnet_v2_s_disease_lettuce_7cls.pth` | `.pth` (EfficientNetV2-S 7 kelas), `.pt` (Ultralytics YOLO / PyTorch), `.h5/.keras` (TensorFlow), `.onnx` (ONNX Runtime) | `app/modules/diagnosis/cv_detector.py` → `LettuceDiagnosisDetector.load()` |
| AI Deteksi Nutrisi Daun Selada | `best_efficientnet_b0_lettuce_kvk9v.pth` | `.pth` (PyTorch EfficientNet-B0 multilabel) | `app/modules/diagnosis/nutrient_detector.py` → `LettuceNutritionDetector.load()` |

## Kontrak model

**AI Diagnosis (klasifikasi citra daun)** – input RGB citra daun selada (`300x300`, kalibrasi temperature scaling `T=0.786`), output 7 kelas:
`["Bacterial", "Downy_mildew", "Lettuce - Anthracnose", "Powdery_mildew", "Septoria_Blight", "Healthy", "Lettuce Mosaic Virus"]`.

**AI Deteksi Nutrisi (EfficientNet-B0 multilabel)** – input RGB citra daun selada (`224x224`, normalisasi ImageNet), output probabilitas sigmoid multilabel untuk 4 kelas:
`["Defisiensi Fosfor", "Defisiensi Kalium", "Defisiensi Nitrogen", "Healthy"]`.

Selama file model belum ada, API otomatis memakai
**fallback inference** (heuristik analisis warna daun) sehingga semua endpoint tetap berfungsi.

