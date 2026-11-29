"""Schemas `disease_infos` & `nutrition_conditions` (Basis Pengetahuan)."""
from datetime import datetime

from pydantic import BaseModel, ConfigDict


class DiseaseInfoBrief(BaseModel):
    """Ringkasan basis pengetahuan penyakit untuk disematkan pada hasil diagnosis."""

    model_config = ConfigDict(from_attributes=True)

    deskripsi: str | None = None
    gejala: str | None = None
    penanganan_awal: str | None = None


class NutritionConditionBrief(BaseModel):
    """Ringkasan kondisi nutrisi untuk disematkan pada hasil diagnosis."""

    model_config = ConfigDict(from_attributes=True)

    nama_kondisi: str
    unsur_nutrisi: str | None = None
    deskripsi: str | None = None
    gejala: str | None = None
    penanganan_awal: str | None = None


class DiseaseInfoOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    nama_penyakit: str
    deskripsi: str | None = None
    gejala: str | None = None
    penanganan_awal: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


class NutritionConditionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    nama_kondisi: str
    unsur_nutrisi: str | None = None
    deskripsi: str | None = None
    gejala: str | None = None
    penanganan_awal: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None

