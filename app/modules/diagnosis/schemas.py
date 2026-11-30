"""Schemas AI Diagnosis Kesehatan & Nutrisi Tanaman (`diagnosis_records`) sesuai ERD `hidroponik_selada`."""
import json
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, computed_field

from app.modules.diagnosis.nutrient_detector import NUTRITION_KB
from app.modules.diagnosis.recommendations import extract_disease_symptoms, extract_nutrition_symptoms
from app.modules.knowledge_base.schemas import DiseaseInfoBrief, NutritionConditionBrief
from app.utils.file_handler import build_public_url


def _safe_json_loads(raw: str | None, fallback: Any) -> Any:
    if not raw:
        return fallback
    try:
        return json.loads(raw)
    except Exception:
        return fallback


class StockRecommendationItem(BaseModel):
    inventory_item_id: int | None = None
    product_name: str
    inventory_name: str | None = None
    available: bool
    action_label: str
    jumlah_stok: float | None = None
    satuan: str | None = None
    is_low_stock: bool = False
    for_conditions: list[str] = Field(default_factory=list)
    reason: str
    usage_tip: str


class DiagnosisStatsOut(BaseModel):
    total: int
    healthy_count: int
    health_percentage: float
    stats_by_label: dict[str, int] = Field(default_factory=dict)


class _DiagnosisBase(BaseModel):
    model_config = ConfigDict(from_attributes=True, protected_namespaces=())

    id: int
    plant_id: int
    kode_tanaman: str | None = None
    nama_tanaman: str | None = None
    diagnosed_by_nama: str | None = None
    tanggal_diagnosis: datetime
    image_path: str = Field(exclude=True)
    kelas_diagnosis: str
    confidence: float | None = None
    kelas_nutrisi: str | None = None
    status_nutrisi: str | None = None
    nutrition_confidence: float | None = None
    nutrition_predictions_json: str | None = Field(default=None, exclude=True)
    keterangan: str | None = None
    rekomendasi: str | None = None

    disease_info_rel: DiseaseInfoBrief | None = None
    nutrition_condition_rel: NutritionConditionBrief | None = None
    stock_recommendations: list[StockRecommendationItem] = Field(default_factory=list)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def image_url(self) -> str | None:
        return build_public_url(self.image_path)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def nutrition_top_predictions(self) -> list[dict[str, Any]]:
        parsed = _safe_json_loads(self.nutrition_predictions_json, [])
        return parsed if isinstance(parsed, list) else []

    @computed_field  # type: ignore[prop-decorator]
    @property
    def nutrition_result(self) -> str | None:
        if not self.kelas_nutrisi:
            return None
        labels = [s.strip() for s in self.kelas_nutrisi.split(",") if s.strip()]
        if not labels:
            return None
        return " + ".join(NUTRITION_KB.get(lbl, {}).get("display", lbl) for lbl in labels)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def disease_symptoms(self) -> str | None:
        return extract_disease_symptoms(self)  # type: ignore[arg-type]

    @computed_field  # type: ignore[prop-decorator]
    @property
    def nutrition_symptoms(self) -> str | None:
        return extract_nutrition_symptoms(self)  # type: ignore[arg-type]

    @computed_field  # type: ignore[prop-decorator]
    @property
    def disease_warning(self) -> str | None:
        raw = str(self.keterangan or "").strip()
        if not raw:
            return None
        for seg in raw.split("|"):
            s = seg.strip()
            if s.lower().startswith("peringatan ai:"):
                return s.split(":", 1)[1].strip() or None
        return None

    @computed_field  # type: ignore[prop-decorator]
    @property
    def nutrient_condition(self) -> str:
        if self.nutrition_condition_rel:
            nc = self.nutrition_condition_rel
            unsur = f" ({nc.unsur_nutrisi})" if nc.unsur_nutrisi else ""
            if self.kelas_nutrisi and "," in self.kelas_nutrisi:
                return f"{self.nutrition_result or self.kelas_nutrisi} — {nc.deskripsi or ''}".strip(" —")
            return f"{nc.nama_kondisi}{unsur}: {nc.deskripsi or ''}".strip(": ")
        return self.nutrition_result or self.kelas_nutrisi or "Normal"


class DiagnosisOut(_DiagnosisBase):
    """Representasi hasil diagnosis lengkap (dipakai `POST /predict` & `GET /diagnosis/{id}`)."""

    model: str
    versi_model: str | None = None
    nutrition_model: str | None = None
    nutrition_versi_model: str | None = None


class DiagnosisListItem(_DiagnosisBase):
    """Item riwayat diagnosis ringkas untuk `GET /diagnosis/history`."""
