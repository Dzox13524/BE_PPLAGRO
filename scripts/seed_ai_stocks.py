"""Seed dummy stok gudang untuk seluruh obat, nutrisi, dan bahan rekomendasi AI diagnosis.

Jalankan dari folder `lettuce-backend-api`:
    venv\\Scripts\\python.exe -m scripts.seed_ai_stocks
"""
from __future__ import annotations

import random
import sys
from decimal import Decimal
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from sqlalchemy import func, select

from app.common.enums import InventoryType, StockMovementType, UserRole
from app.common.time import utcnow
from app.core.database import SessionLocal, init_db
from app.modules.diagnosis.models import DiagnosisRecord
from app.modules.diagnosis.recommendations import SUPPLY_CATALOG, _match_inventory, build_stock_recommendations
from app.modules.employees.models import User
from app.modules.stocks.models import InventoryItem, StockMovement

AI_RECOMMENDED_STOCKS: list[dict[str, object]] = [
    {
        "supply_key": "ab_mix",
        "nama_barang": "Nutrisi AB Mix Sayuran Daun",
        "jenis": InventoryType.nutrisi,
        "satuan": "pack",
        "stok_minimum": 5,
        "keterangan": "Pekatan nutrisi AB Mix sayuran daun hidroponik (5 liter)",
    },
    {
        "supply_key": "calcinit",
        "nama_barang": "Kalsium Nitrat (Calcinit)",
        "jenis": InventoryType.nutrisi,
        "satuan": "kg",
        "stok_minimum": 5,
        "keterangan": "Suplemen kalsium nitrat pencegah tip burn & sumber nitrogen nitrat",
    },
    {
        "supply_key": "mkp",
        "nama_barang": "MKP (Mono Kalium Fosfat)",
        "jenis": InventoryType.nutrisi,
        "satuan": "pack",
        "stok_minimum": 5,
        "keterangan": "Suplemen mono kalium fosfat cepat serap untuk defisiensi Fosfor & Kalium",
    },
    {
        "supply_key": "k2so4",
        "nama_barang": "Kalium Sulfat (K2SO4 / ZK)",
        "jenis": InventoryType.nutrisi,
        "satuan": "kg",
        "stok_minimum": 5,
        "keterangan": "Sumber kalium sulfat (ZK) murni untuk mengatasi defisiensi Kalium",
    },
    {
        "supply_key": "ph_buffer",
        "nama_barang": "Larutan pH Down / pH Up (Asam Fosfat / KOH)",
        "jenis": InventoryType.nutrisi,
        "satuan": "botol",
        "stok_minimum": 5,
        "keterangan": "Buffer pH (pH Down / pH Up, asam fosfat / KOH) penstabil pH tandon 5.5 - 6.5",
    },
    {
        "supply_key": "copper_bactericide",
        "nama_barang": "Bakterisida / Fungisida Tembaga (Copper)",
        "jenis": InventoryType.lainnya,
        "satuan": "botol",
        "stok_minimum": 5,
        "keterangan": "Bakterisida & fungisida berbahan tembaga (copper) / Bacillus subtilis",
    },
    {
        "supply_key": "oomycete_fungicide",
        "nama_barang": "Fungisida Oomycete (Mandipropamid / Metalaksil)",
        "jenis": InventoryType.lainnya,
        "satuan": "botol",
        "stok_minimum": 5,
        "keterangan": "Fungisida spesifik oomycete (mandipropamid / metalaksil / mancozeb) untuk embun bulu",
    },
    {
        "supply_key": "powdery_control",
        "nama_barang": "Kalium Bikarbonat / Neem Oil",
        "jenis": InventoryType.lainnya,
        "satuan": "botol",
        "stok_minimum": 5,
        "keterangan": "Fungisida kontak kalium bikarbonat, minyak nimba (neem oil) & Trichoderma",
    },
    {
        "supply_key": "sticky_trap",
        "nama_barang": "Yellow Sticky Trap (Perangkap Kutu Daun)",
        "jenis": InventoryType.lainnya,
        "satuan": "pack",
        "stok_minimum": 5,
        "keterangan": "Perangkap kuning (yellow sticky trap) pengendali vektor kutu daun",
    },
    {
        "supply_key": "healthy_seed",
        "nama_barang": "Bibit Selada Bebas Virus & Rockwool Bersih",
        "jenis": InventoryType.bibit,
        "satuan": "pack",
        "stok_minimum": 5,
        "keterangan": "Benih bibit selada sehat bersertifikat bebas virus LMV",
    },
]


def seed_ai_recommended_stocks(min_qty: int = 10, max_qty: int = 40) -> tuple[list[InventoryItem], list[str]]:
    """Tambahkan dummy stok untuk semua item rekomendasi AI bila belum ada di `inventory_items`."""
    init_db()
    db = SessionLocal()
    created: list[InventoryItem] = []
    skipped: list[str] = []

    try:
        actor = (
            db.scalar(select(User).where(User.role == UserRole.owner).order_by(User.id))
            or db.scalar(select(User).order_by(User.id))
        )
        if actor is None:
            raise RuntimeError("Belum ada user di tabel `users`. Jalankan backend atau `app.utils.seeder` terlebih dahulu.")

        existing_names = {
            (name or "").strip().lower()
            for name in db.scalars(select(InventoryItem.nama_barang)).all()
        }

        now = utcnow()
        for entry in AI_RECOMMENDED_STOCKS:
            nama = str(entry["nama_barang"]).strip()
            if nama.lower() in existing_names:
                skipped.append(nama)
                continue

            qty = Decimal(random.randint(min_qty, max_qty))
            min_stok = Decimal(int(entry["stok_minimum"]))
            item = InventoryItem(
                nama_barang=nama,
                jenis=entry["jenis"],
                satuan=str(entry["satuan"]),
                jumlah_stok=qty,
                stok_minimum=min_stok,
                keterangan=str(entry["keterangan"]),
                created_by=actor.id,
            )
            db.add(item)
            db.flush()

            db.add(
                StockMovement(
                    inventory_item_id=item.id,
                    recorded_by=actor.id,
                    petugas_nama=actor.username,
                    jenis_pergerakan=StockMovementType.masuk,
                    jumlah=qty,
                    tanggal=now,
                    keterangan="Stok awal dummy rekomendasi obat & nutrisi AI",
                )
            )
            created.append(item)
            existing_names.add(nama.lower())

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

        return created, skipped
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    created_items, skipped_items = seed_ai_recommended_stocks(10, 40)
    print(f"Berhasil membuat {len(created_items)} item stok dummy (dilewati: {len(skipped_items)}):")
    for it in created_items:
        print(f"  - [{it.id}] {it.nama_barang} ({it.jenis.value}): {int(it.jumlah_stok)} {it.satuan} (min {int(it.stok_minimum or 0)})")
    if skipped_items:
        print("Dilewati (sudah ada):", ", ".join(skipped_items))
    print("Verifikasi 100% pemetaan SUPPLY_CATALOG & skenario diagnosis AI: OK")
