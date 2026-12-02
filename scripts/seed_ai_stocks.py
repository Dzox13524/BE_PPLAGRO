"""Seed dummy stok gudang, riwayat pemakaian (`keluar`), dan batch tanaman + growth records.

Jalankan dari folder `lettuce-backend-api`:
    venv\\Scripts\\python.exe -m scripts.seed_ai_stocks
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from sqlalchemy import select

from app.common.enums import UserRole
from app.core.config import settings
from app.core.database import SessionLocal, init_db
from app.modules.diagnosis.models import DiagnosisRecord
from app.modules.diagnosis.recommendations import SUPPLY_CATALOG, _match_inventory, build_stock_recommendations
from app.modules.employees.models import User
from app.modules.stocks.models import InventoryItem
from app.utils.seeder import _get_or_create_user, _seed_knowledge_base, seed_demo_inventory_and_plants


def seed_ai_recommended_stocks(min_qty: int = 10, max_qty: int = 40) -> dict[str, object]:
    """Tambahkan dummy stok, riwayat pemakaian, dan stok tanaman secara idempoten lalu verifikasi katalog AI."""
    del min_qty, max_qty
    init_db()
    db = SessionLocal()

    try:
        owner = db.scalar(select(User).where(User.role == UserRole.owner).order_by(User.id))
        if owner is None:
            owner, _ = _get_or_create_user(
                db,
                nama=settings.SEED_OWNER_NAMA,
                username=settings.SEED_OWNER_USERNAME,
                password=settings.SEED_OWNER_PASSWORD,
                role=UserRole.owner,
            )

        karyawan = db.scalar(select(User).where(User.role == UserRole.karyawan).order_by(User.id))
        if karyawan is None:
            karyawan, _ = _get_or_create_user(
                db,
                nama=settings.SEED_KARYAWAN_NAMA,
                username=settings.SEED_KARYAWAN_USERNAME,
                password=settings.SEED_KARYAWAN_PASSWORD,
                role=UserRole.karyawan,
            )

        _seed_knowledge_base(db)
        summary = seed_demo_inventory_and_plants(
            db,
            owner,
            karyawan,
            randomize_missing_ai_qty=True,
        )
        db.commit()

        # Verifikasi pemetaan terhadap seluruh SUPPLY_CATALOG
        all_items = list(db.scalars(select(InventoryItem).order_by(InventoryItem.id)).unique().all())
        for key, spec in SUPPLY_CATALOG.items():
            matched = _match_inventory(spec, all_items)
            if matched is None or float(matched.jumlah_stok or 0) <= 0:
                raise RuntimeError(f"Verifikasi gagal: '{key}' ({spec.product_name}) tidak cocok dengan stok tersedia.")

        # Verifikasi simulasi seluruh kelas penyakit & nutrisi
        test_cases = [
            ("Healthy", "Healthy"),
            ("Tip Burn", "Kekurangan Kalsium (Ca)"),
            ("Leaf Blight", "Healthy"),
            ("Downy_mildew", "Healthy"),
            ("Bacterial", "Kelebihan Nitrogen (N)"),
            ("Lettuce Mosaic Virus", "Healthy"),
            ("Powdery_mildew", "Healthy"),
            ("Septoria_Blight", "Defisiensi Kalium"),
            ("Lettuce - Anthracnose", "Defisiensi Fosfor"),
            ("Healthy", "Defisiensi Nitrogen"),
        ]
        for dis, nut in test_cases:
            dummy_rec = DiagnosisRecord(kelas_diagnosis=dis, kelas_nutrisi=nut)
            recs = build_stock_recommendations(dummy_rec, all_items)
            unavailable = [r["product_name"] for r in recs if not r["available"]]
            if unavailable:
                raise RuntimeError(f"Rekomendasi belum tersedia untuk ({dis}, {nut}): {unavailable}")

        return summary
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    result = seed_ai_recommended_stocks()
    created_items = result["created_items"]
    skipped_items = result["skipped_items"]
    created_movements = result["created_movements"]
    created_plants = result["created_plants"]
    created_growth = result["created_growth_records"]

    print(f"Stok gudang baru: {len(created_items)} item (dilewati/sudah ada: {len(skipped_items)})")
    for it in created_items:
        print(f"  - [{it.id}] {it.nama_barang} ({it.jenis.value}): {int(it.jumlah_stok)} {it.satuan} (min {int(it.stok_minimum or 0)})")
    print(f"Riwayat pemakaian (keluar) ditambahkan: {created_movements} transaksi")
    print(f"Batch tanaman ditambahkan: {len(created_plants)} batch (+ {created_growth} growth records)")
    for pl in created_plants:
        print(f"  - [{pl.id}] {pl.kode_tanaman} | {pl.nama} ({pl.varietas}) | status={pl.status.value}")
    print("Verifikasi 100% pemetaan SUPPLY_CATALOG & skenario diagnosis AI: OK")
