"""Business logic AI Diagnosis - upload gambar, jalankan model CV penyakit (YOLO) +
deteksi nutrisi (EfficientNet-B0), petakan ke `disease_infos` & `nutrition_conditions`,
lalu simpan ke `diagnosis_records` (sesuai ERD `hidroponik_selada`)."""
import json
import logging
from decimal import Decimal

from fastapi import UploadFile, status
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.common.enums import PlantPart, UserRole
from app.common.exceptions import AppException, NotFoundException
from app.common.time import utcnow
from app.modules.diagnosis.cv_detector import lettuce_detector
from app.modules.diagnosis.leaf_validator import leaf_validator
from app.modules.diagnosis.models import DiagnosisRecord
from app.modules.diagnosis.nutrient_detector import nutrition_detector
from app.modules.diagnosis.recommendations import build_stock_recommendations
from app.modules.employees.models import User
from app.modules.knowledge_base.models import DiseaseInfo, NutritionCondition
from app.modules.plants import service as plant_service
from app.modules.plants.models import Plant
from app.modules.stocks.models import InventoryItem
from app.utils.file_handler import delete_file, save_upload_image

logger = logging.getLogger(__name__)


def _resolve_plant_id(db: Session, plant_id: int | None) -> int:
    """Kolom `diagnosis_records.plant_id` adalah NOT NULL di ERD.
    Jika `plant_id` tidak dikirim dari form, gunakan tanaman terbaru yang ada."""
    if plant_id is not None:
        plant_service.get_plant(db, plant_id)
        return plant_id
    first_id = db.scalar(select(Plant.id).order_by(Plant.id.desc()))
    if first_id is None:
        raise AppException(
            "plant_id wajib diisi (belum ada data tanaman pada tabel `plants`).",
            status.HTTP_400_BAD_REQUEST,
        )
    return first_id


def _match_disease_info(db: Session, label: str) -> DiseaseInfo | None:
    clean_label = label.replace("_", " ").strip()
    if "anthracnose" in clean_label.lower():
        match = db.scalar(select(DiseaseInfo).where(DiseaseInfo.nama_penyakit.ilike("%Anthracnose%")))
        if match:
            return match
    match = db.scalar(select(DiseaseInfo).where(DiseaseInfo.nama_penyakit.ilike(f"%{clean_label}%")))
    if not match:
        for word in clean_label.split():
            if len(word) > 3 and word.lower() != "lettuce":
                match = db.scalar(select(DiseaseInfo).where(DiseaseInfo.nama_penyakit.ilike(f"%{word}%")))
                if match:
                    break
    return match


def _match_nutrition_condition(
    db: Session, detected_labels: list[str], primary_label: str
) -> NutritionCondition | None:
    target = detected_labels[0] if detected_labels else primary_label
    low = target.lower()
    if "fosfor" in low:
        key = "Fosfor"
    elif "kalium" in low:
        key = "Kalium"
    elif "nitrogen" in low:
        key = "Kekurangan Nitrogen"
    elif "kalsium" in low:
        key = "Kalsium"
    else:
        key = "Normal"
    return db.scalar(select(NutritionCondition).where(NutritionCondition.nama_kondisi.ilike(f"%{key}%")))


def _run_combined_ai(image_bytes: bytes, nutrition_threshold: float | None):
    disease_result = lettuce_detector.predict(image_bytes)
    nutrition_result = nutrition_detector.predict(image_bytes, threshold=nutrition_threshold)
    return disease_result, nutrition_result


async def create_diagnosis(
    db: Session,
    file: UploadFile,
    user: User,
    *,
    plant_id: int | None = None,
    plant_part: PlantPart = PlantPart.daun,
    sumber_data: str | None = "upload_aplikasi",
    threshold: float | None = None,
    keterangan_tambahan: str | None = None,
) -> DiagnosisRecord:
    resolved_plant_id = _resolve_plant_id(db, plant_id)

    saved = await save_upload_image(file, subdir="diagnosis")
    try:
        await run_in_threadpool(leaf_validator.validate, saved.content)
        disease_res, nut_res = await run_in_threadpool(_run_combined_ai, saved.content, threshold)
    except AppException:
        delete_file(saved.relative_path)
        raise
    except Exception as exc:
        logger.exception("Diagnosis gagal: %s", exc)
        delete_file(saved.relative_path)
        raise AppException("Gagal memproses gambar untuk diagnosis.", status.HTTP_422_UNPROCESSABLE_ENTITY)

    disease_row = _match_disease_info(db, disease_res.diagnosis_label)
    primary_nut = nut_res.top_predictions[0]["label"] if nut_res.top_predictions else nut_res.kelas_nutrisi
    nutrition_row = _match_nutrition_condition(db, nut_res.detected_labels, primary_nut)

    ket_parts = [
        f"[Penyakit] {disease_res.diagnosis_result} ({disease_res.confidence:.1%})",
        f"[Nutrisi] {nut_res.nutrition_result} ({nut_res.confidence:.1%})",
        f"Komposisi warna daun: hijau ±{disease_res.image_analysis.get('green_ratio', 0):.0%}, "
        f"menguning ±{disease_res.image_analysis.get('yellow_ratio', 0):.0%}, "
        f"kecokelatan ±{disease_res.image_analysis.get('brown_ratio', 0):.0%}.",
    ]
    if disease_res.warning_note:
        ket_parts.append(f"Peringatan AI: {disease_res.warning_note}")
    if keterangan_tambahan:
        ket_parts.insert(0, f"Catatan: {keterangan_tambahan}")
    ket = " | ".join(ket_parts)

    combined_recs: list[str] = []
    for item in [*disease_res.treatment_recommendations, *nut_res.recommendations]:
        if item not in combined_recs:
            combined_recs.append(item)
    rekom = " ".join(f"{i}) {t}" for i, t in enumerate(combined_recs, 1))

    record = DiagnosisRecord(
        plant_id=resolved_plant_id,
        diagnosed_by=user.id,
        tanggal_diagnosis=utcnow(),
        image_path=saved.relative_path,
        plant_part=plant_part,
        kelas_diagnosis=disease_res.diagnosis_label,
        confidence=Decimal(f"{disease_res.confidence:.5f}"),
        kelas_nutrisi=nut_res.kelas_nutrisi[:150],
        status_nutrisi=nut_res.status_nutrisi[:50],
        nutrition_confidence=Decimal(f"{nut_res.confidence:.5f}"),
        nutrition_predictions_json=json.dumps(nut_res.top_predictions, ensure_ascii=False),
        disease_info_id=disease_row.id if disease_row else None,
        nutrition_condition_id=nutrition_row.id if nutrition_row else None,
        model=(disease_res.model_source or "YOLO")[:50],
        versi_model=disease_res.model_version[:50],
        nutrition_model=(nut_res.model_source or "efficientnet_b0")[:50],
        nutrition_versi_model=nut_res.model_version[:100],
        sumber_data=sumber_data,
        keterangan=ket,
        rekomendasi=rekom,
    )
    try:
        db.add(record)
        db.commit()
    except Exception:
        db.rollback()
        delete_file(saved.relative_path)
        raise
    db.refresh(record)
    return record


def list_diagnoses(
    db: Session, *, page: int, per_page: int, plant_id: int | None = None,
    kelas_diagnosis: str | None = None, mine_only: bool = False, user: User | None = None,
) -> tuple[list[DiagnosisRecord], int]:
    stmt = select(DiagnosisRecord)
    if plant_id is not None:
        stmt = stmt.where(DiagnosisRecord.plant_id == plant_id)
    if kelas_diagnosis:
        stmt = stmt.where(DiagnosisRecord.kelas_diagnosis == kelas_diagnosis)
    if mine_only and user is not None:
        stmt = stmt.where(DiagnosisRecord.diagnosed_by == user.id)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    items = db.scalars(
        stmt.order_by(DiagnosisRecord.tanggal_diagnosis.desc(), DiagnosisRecord.id.desc())
        .offset((page - 1) * per_page)
        .limit(per_page)
    ).unique().all()
    return list(items), total


def diagnosis_stats(db: Session) -> dict[str, int]:
    rows = db.execute(
        select(DiagnosisRecord.kelas_diagnosis, func.count(DiagnosisRecord.id))
        .group_by(DiagnosisRecord.kelas_diagnosis)
    )
    return {label: count for label, count in rows}


def diagnosis_stats_summary(db: Session) -> dict[str, object]:
    stats = diagnosis_stats(db)
    total = sum(stats.values())
    healthy = int(stats.get("Healthy", 0))
    return {
        "total": total,
        "healthy_count": healthy,
        "health_percentage": round((healthy / total) * 100, 1) if total > 0 else 0.0,
        "stats_by_label": stats,
    }


def get_diagnosis(db: Session, diagnosis_id: int) -> DiagnosisRecord:
    record = db.get(DiagnosisRecord, diagnosis_id)
    if record is None:
        raise NotFoundException(f"Diagnosis dengan id {diagnosis_id} tidak ditemukan.")
    return record


def enrich_diagnosis_context(db: Session, records: list[DiagnosisRecord]) -> None:
    """Lampirkan rekomendasi barang (`stock_recommendations`) berbasis stok gudang aktual."""
    if not records:
        return
    inventory_items = list(db.scalars(select(InventoryItem).order_by(InventoryItem.id)).unique().all())
    for rec in records:
        setattr(rec, "stock_recommendations", build_stock_recommendations(rec, inventory_items))


def delete_diagnosis(db: Session, diagnosis_id: int, user: User) -> None:
    record = get_diagnosis(db, diagnosis_id)
    if user.role != UserRole.owner and record.diagnosed_by != user.id:
        raise AppException("Anda hanya dapat menghapus diagnosis milik sendiri.", status.HTTP_403_FORBIDDEN)
    path = record.image_path
    db.delete(record)
    db.commit()
    delete_file(path)
