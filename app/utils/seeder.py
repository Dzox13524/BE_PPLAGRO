"""Auto-seed sesuai ERD `hidroponik_selada`:
- `users`: 1 `owner` & 1 `karyawan`
- `disease_infos` & `nutrition_conditions`: basis pengetahuan penyakit & nutrisi selada
- `inventory_items` & `stock_movements`: contoh stok bibit & nutrisi
- `plants` & `growth_records`: contoh batch tanaman & riwayat pertumbuhan untuk demo grafik
"""
import logging
import random
import shutil
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

from PIL import Image, ImageDraw
from sqlalchemy import func, select

from app.common.enums import InventoryType, PlantPart, PlantStatus, StockMovementType, UserRole
from app.common.time import utcnow
from app.core.config import settings
from app.core.database import SessionLocal
from app.core.security import hash_password
from app.modules.diagnosis.cv_detector import lettuce_detector
from app.modules.diagnosis.models import DiagnosisRecord
from app.modules.employees.models import User
from app.modules.knowledge_base.models import DiseaseInfo, NutritionCondition
from app.modules.plants.models import GrowthRecord, Plant
from app.modules.plants.service import reference_height, reference_leaves, reference_weight
from app.modules.stocks.models import InventoryItem, StockMovement

logger = logging.getLogger(__name__)


def _get_or_create_user(db, *, nama: str, username: str, password: str, role: UserRole) -> tuple[User, bool]:
    uname = username.strip().lower()
    user = db.scalar(select(User).where(func.lower(User.username) == uname))
    if user:
        return user, False
    user = User(nama=nama, username=uname, password=hash_password(password), role=role)
    db.add(user)
    db.flush()
    return user, True


def _seed_knowledge_base(db) -> None:
    if not db.scalar(select(func.count(DiseaseInfo.id))):
        db.add_all([
            DiseaseInfo(
                nama_penyakit="Healthy (Sehat)",
                deskripsi="Tanaman selada dalam kondisi sehat, tidak terdeteksi gejala penyakit maupun gangguan fisiologis.",
                gejala="Daun hijau segar merata, turgor baik, tanpa bercak, klorosis, ataupun nekrosis di tepi daun.",
                penanganan_awal="Pertahankan pH 5.5 - 6.5, EC 0.8 - 1.2 mS/cm, sirkulasi udara baik, dan monitoring rutin.",
            ),
            DiseaseInfo(
                nama_penyakit="Tip Burn (Ujung Daun Terbakar)",
                deskripsi="Gangguan fisiologis akibat defisiensi kalsium lokal pada jaringan daun muda yang tumbuh cepat.",
                gejala="Ujung dan tepi daun muda mengering, berwarna cokelat hingga hitam, daun tampak mengeriting.",
                penanganan_awal="Tambahkan Kalsium Nitrat, turunkan EC bila terlalu pekat, tingkatkan sirkulasi udara (kipas), dan jaga suhu < 26°C.",
            ),
            DiseaseInfo(
                nama_penyakit="Leaf Blight (Hawar Daun)",
                deskripsi="Infeksi jamur/bakteri (mis. Alternaria atau Xanthomonas) yang menyebabkan nekrosis pada helaian daun.",
                gejala="Bercak cokelat kehitaman tidak beraturan pada helaian daun yang meluas dan menyatu, kadang dikelilingi halo kuning.",
                penanganan_awal="Buang daun/tanaman terinfeksi, kurangi kelembapan, hindari cipratan air ke daun, aplikasikan bakterisida/fungisida tembaga atau agen hayati.",
            ),
            DiseaseInfo(
                nama_penyakit="Downy Mildew (Embun Bulu)",
                deskripsi="Penyakit akibat oomycete Bremia lactucae yang berkembang cepat pada kondisi lembap dan sejuk.",
                gejala="Bercak kuning pucat bersudut dibatasi tulang daun di permukaan atas dan lapisan spora putih keabu-abuan di bawah daun.",
                penanganan_awal="Isolasi tanaman sakit, tingkatkan ventilasi untuk menurunkan kelembapan (< 85%), dan gunakan fungisida spesifik oomycete.",
            ),
            DiseaseInfo(
                nama_penyakit="Bacterial (Hawar Bakteri / Busuk Bakteri)",
                deskripsi="Penyakit hawar dan busuk bakteri (Xanthomonas campestris pv. vitians atau Pseudomonas cichorii) pada selada.",
                gejala="Bercak basah kecil bersudut yang kemudian berubah cokelat hingga hitam, seringkali dikelilingi halo kuning dan membusuk basah.",
                penanganan_awal="Segera buang tanaman terinfeksi, kurangi kelembapan, hindari cipratan air ke daun, dan semprotkan bakterisida tembaga atau Bacillus subtilis.",
            ),
            DiseaseInfo(
                nama_penyakit="Lettuce Mosaic Virus (Virus Mosaik Selada)",
                deskripsi="Penyakit sistemik akibat Lettuce Mosaic Virus (LMV / Potyvirus) yang ditularkan melalui benih dan vektor kutu daun (aphids).",
                gejala="Pola mosaik belang hijau tua dan hijau muda pada daun, daun berkerut atau melepuh, tepi daun bergelombang, serta pertumbuhan kerdil.",
                penanganan_awal="Cabut dan musnahkan tanaman yang terinfeksi segera, kendalikan vektor kutu daun dengan perangkap kuning atau insektisida nabati, dan gunakan benih bebas virus.",
            ),
            DiseaseInfo(
                nama_penyakit="Powdery Mildew (Embun Tepung)",
                deskripsi="Infeksi jamur Erysiphe cichoracearum (Golovinomyces cichoracearum) yang membentuk lapisan tepung putih pada permukaan daun.",
                gejala="Muncul bercak atau lapisan putih seperti bedak/tepung di permukaan helai daun; daun terserang parah akan menguning dan mengering.",
                penanganan_awal="Buang daun terdampak, semprotkan kalium bikarbonat (3 g/L) atau neem oil, perbaiki ventilasi greenhouse, dan hindari kelebihan pupuk Nitrogen.",
            ),
            DiseaseInfo(
                nama_penyakit="Septoria Blight (Hawar Daun Septoria)",
                deskripsi="Penyakit bercak dan hawar daun akibat jamur Septoria lactucae yang menyerang helaian daun selada.",
                gejala="Bercak nekrotik tidak beraturan berwarna cokelat zaitun hingga cokelat tua dengan bintik-bintik hitam kecil (piknidia) di tengah bercak.",
                penanganan_awal="Petik dan musnahkan daun tua bergejala, hindari penyiraman overhead, aplikasikan fungisida tembaga/kontak, dan bersihkan sisa daun mati.",
            ),
            DiseaseInfo(
                nama_penyakit="Lettuce - Anthracnose (Antraknosa Selada)",
                deskripsi="Penyakit antraknosa daun selada akibat jamur Microdochium panattonianum / Colletotrichum spp. yang memicu bercak berlubang.",
                gejala="Bercak kecil basah kecokelatan yang meluas menjadi cokelat pucat hingga gelap dengan pusat cekung atau kering berlubang (shot-hole).",
                penanganan_awal="Petik dan musnahkan daun terinfeksi, hentikan percikan air dari atas daun, turunkan kelembapan < 80%, dan aplikasikan fungisida tembaga sesuai dosis.",
            ),
        ])
    elif not db.scalar(select(DiseaseInfo).where(DiseaseInfo.nama_penyakit.ilike("%Anthracnose%"))):
        db.add(
            DiseaseInfo(
                nama_penyakit="Lettuce - Anthracnose (Antraknosa Selada)",
                deskripsi="Penyakit antraknosa daun selada akibat jamur Microdochium panattonianum / Colletotrichum spp. yang memicu bercak berlubang.",
                gejala="Bercak kecil basah kecokelatan yang meluas menjadi cokelat pucat hingga gelap dengan pusat cekung atau kering berlubang (shot-hole).",
                penanganan_awal="Petik dan musnahkan daun terinfeksi, hentikan percikan air dari atas daun, turunkan kelembapan < 80%, dan aplikasikan fungisida tembaga sesuai dosis.",
            )
        )

    if not db.scalar(select(func.count(NutritionCondition.id))):
        db.add_all([
            NutritionCondition(
                nama_kondisi="Normal (Nutrisi Seimbang)",
                unsur_nutrisi="Lengkap (AB Mix)",
                deskripsi="Ketersediaan dan penyerapan unsur hara makro & mikro berada pada rentang optimal.",
                gejala="Warna daun hijau cerah merata dan pertumbuhan sesuai umur.",
                penanganan_awal="Pertahankan EC 0.8 - 1.2 mS/cm (560 - 840 ppm) dan pH 5.5 - 6.5.",
            ),
            NutritionCondition(
                nama_kondisi="Kekurangan Kalsium (Ca)",
                unsur_nutrisi="Kalsium (Ca)",
                deskripsi="Transport kalsium ke jaringan daun muda terhambat (sering memicu Tip Burn).",
                gejala="Tepi daun muda mengering/cokelat (tip burn), pertumbuhan titik tumbuh terhambat.",
                penanganan_awal="Pastikan stok A (Kalsium Nitrat) cukup, jaga EC tidak terlalu tinggi, dan pasang kipas untuk membantu transpirasi.",
            ),
            NutritionCondition(
                nama_kondisi="Kekurangan Nitrogen (N)",
                unsur_nutrisi="Nitrogen (N)",
                deskripsi="Konsentrasi nutrisi terlalu rendah sehingga sintesis klorofil menurun.",
                gejala="Klorosis (menguning merata) dimulai dari daun tua bagian bawah, pertumbuhan kerdil/lambat.",
                penanganan_awal="Naikkan konsentrasi larutan AB Mix hingga EC 1.0 - 1.4 mS/cm dan periksa pH larutan.",
            ),
            NutritionCondition(
                nama_kondisi="Kekurangan Kalium (K)",
                unsur_nutrisi="Kalium (K)",
                deskripsi="Defisiensi kalium menurunkan ketahanan jaringan daun terhadap penyakit.",
                gejala="Klorosis di tepi daun tua diikuti bercak nekrotik kecokelatan.",
                penanganan_awal="Gunakan nutrisi AB Mix sayuran daun yang seimbang dan ganti larutan tandon secara berkala.",
            ),
            NutritionCondition(
                nama_kondisi="Kelebihan Nitrogen (N)",
                unsur_nutrisi="Nitrogen (N)",
                deskripsi="Konsentrasi nitrogen berlebih membuat jaringan daun terlalu sukulen dan rentan penyakit.",
                gejala="Daun hijau sangat gelap, rapuh, dan berisiko akumulasi nitrat tinggi.",
                penanganan_awal="Turunkan EC larutan dengan menambah air baku; bilas air biasa 1 - 2 hari sebelum panen.",
            ),
            NutritionCondition(
                nama_kondisi="Kekurangan Fosfor (P)",
                unsur_nutrisi="Fosfor (P)",
                deskripsi="Defisiensi fosfor menghambat transfer energi (ATP) dan perkembangan akar serta pembentukan daun baru.",
                gejala="Daun tua berwarna hijau gelap kusam hingga keunguan/kemerahan pada tepi atau tulang daun, pertumbuhan melambat.",
                penanganan_awal="Periksa pH larutan (jaga pada pH 5.5 - 6.5 agar fosfat terserap optimal) dan tambahkan nutrisi mengandung Fosfat (MKP / AB Mix).",
            ),
        ])
    elif not db.scalar(select(NutritionCondition).where(NutritionCondition.nama_kondisi.ilike("%Fosfor%"))):
        db.add(
            NutritionCondition(
                nama_kondisi="Kekurangan Fosfor (P)",
                unsur_nutrisi="Fosfor (P)",
                deskripsi="Defisiensi fosfor menghambat transfer energi (ATP) dan perkembangan akar serta pembentukan daun baru.",
                gejala="Daun tua berwarna hijau gelap kusam hingga keunguan/kemerahan pada tepi atau tulang daun, pertumbuhan melambat.",
                penanganan_awal="Periksa pH larutan (jaga pada pH 5.5 - 6.5 agar fosfat terserap optimal) dan tambahkan nutrisi mengandung Fosfat (MKP / AB Mix).",
            )
        )
    db.flush()


DEMO_STOCK_ITEMS: list[dict[str, object]] = [
    {
        "supply_key": "ab_mix",
        "nama_barang": "Nutrisi AB Mix Sayuran Daun",
        "jenis": InventoryType.nutrisi,
        "satuan": "pack",
        "jumlah_stok": 18,
        "stok_minimum": 5,
        "keterangan": "Pekatan nutrisi AB Mix sayuran daun hidroponik (5 liter)",
    },
    {
        "supply_key": "calcinit",
        "nama_barang": "Kalsium Nitrat (Calcinit)",
        "jenis": InventoryType.nutrisi,
        "satuan": "kg",
        "jumlah_stok": 16,
        "stok_minimum": 5,
        "keterangan": "Suplemen kalsium nitrat pencegah tip burn & sumber nitrogen nitrat",
    },
    {
        "supply_key": "mkp",
        "nama_barang": "MKP (Mono Kalium Fosfat)",
        "jenis": InventoryType.nutrisi,
        "satuan": "pack",
        "jumlah_stok": 15,
        "stok_minimum": 5,
        "keterangan": "Suplemen mono kalium fosfat cepat serap untuk defisiensi Fosfor & Kalium",
    },
    {
        "supply_key": "k2so4",
        "nama_barang": "Kalium Sulfat (K2SO4 / ZK)",
        "jenis": InventoryType.nutrisi,
        "satuan": "kg",
        "jumlah_stok": 14,
        "stok_minimum": 5,
        "keterangan": "Sumber kalium sulfat (ZK) murni untuk mengatasi defisiensi Kalium",
    },
    {
        "supply_key": "ph_buffer",
        "nama_barang": "Larutan pH Down / pH Up (Asam Fosfat / KOH)",
        "jenis": InventoryType.nutrisi,
        "satuan": "botol",
        "jumlah_stok": 16,
        "stok_minimum": 5,
        "keterangan": "Buffer pH (pH Down / pH Up, asam fosfat / KOH) penstabil pH tandon 5.5 - 6.5",
    },
    {
        "supply_key": "copper_bactericide",
        "nama_barang": "Bakterisida / Fungisida Tembaga (Copper)",
        "jenis": InventoryType.lainnya,
        "satuan": "botol",
        "jumlah_stok": 12,
        "stok_minimum": 5,
        "keterangan": "Bakterisida & fungisida berbahan tembaga (copper) / Bacillus subtilis",
    },
    {
        "supply_key": "oomycete_fungicide",
        "nama_barang": "Fungisida Oomycete (Mandipropamid / Metalaksil)",
        "jenis": InventoryType.lainnya,
        "satuan": "botol",
        "jumlah_stok": 14,
        "stok_minimum": 5,
        "keterangan": "Fungisida spesifik oomycete (mandipropamid / metalaksil / mancozeb) untuk embun bulu",
    },
    {
        "supply_key": "powdery_control",
        "nama_barang": "Kalium Bikarbonat / Neem Oil",
        "jenis": InventoryType.lainnya,
        "satuan": "botol",
        "jumlah_stok": 15,
        "stok_minimum": 5,
        "keterangan": "Fungisida kontak kalium bikarbonat, minyak nimba (neem oil) & Trichoderma",
    },
    {
        "supply_key": "sticky_trap",
        "nama_barang": "Yellow Sticky Trap (Perangkap Kutu Daun)",
        "jenis": InventoryType.lainnya,
        "satuan": "pack",
        "jumlah_stok": 18,
        "stok_minimum": 5,
        "keterangan": "Perangkap kuning (yellow sticky trap) pengendali vektor kutu daun",
    },
    {
        "supply_key": "healthy_seed",
        "nama_barang": "Bibit Selada Bebas Virus & Rockwool Bersih",
        "jenis": InventoryType.bibit,
        "satuan": "pack",
        "jumlah_stok": 16,
        "stok_minimum": 5,
        "keterangan": "Benih bibit selada sehat bersertifikat bebas virus LMV",
    },
    {
        "nama_barang": "Bibit Selada Grand Rapids",
        "jenis": InventoryType.bibit,
        "satuan": "biji",
        "jumlah_stok": 1200,
        "stok_minimum": 200,
        "keterangan": "Benih selada keriting hijau unggul untuk sistem NFT",
    },
    {
        "nama_barang": "Bibit Selada Romaine",
        "jenis": InventoryType.bibit,
        "satuan": "biji",
        "jumlah_stok": 180,
        "stok_minimum": 200,
        "keterangan": "Stok di bawah batas minimum (contoh peringatan stok menipis)",
    },
    {
        "nama_barang": "Bibit Selada Butterhead",
        "jenis": InventoryType.bibit,
        "satuan": "biji",
        "jumlah_stok": 850,
        "stok_minimum": 150,
        "keterangan": "Benih selada daun halus tipe Butterhead",
    },
    {
        "nama_barang": "Rockwool Cultilene",
        "jenis": InventoryType.lainnya,
        "satuan": "slab",
        "jumlah_stok": 25,
        "stok_minimum": 5,
        "keterangan": "Media tanam semai hidroponik",
    },
    {
        "nama_barang": "Netpot Hidroponik 5cm",
        "jenis": InventoryType.lainnya,
        "satuan": "pcs",
        "jumlah_stok": 120,
        "stok_minimum": 150,
        "keterangan": "Netpot plastik 5 cm (stok menipis, perlu restock)",
    },
]

DEMO_USAGE_MOVEMENTS: list[tuple[str, int, int, str, str]] = [
    ("Nutrisi AB Mix Sayuran Daun", 2, 12, "karyawan", "Pengisian tandon nutrisi Greenhouse A (EC 1.2 mS/cm)"),
    ("Kalsium Nitrat (Calcinit)", 2, 10, "karyawan", "Suplementasi kalsium pencegah tip burn pada SLD-DEMO-001"),
    ("Larutan pH Down / pH Up (Asam Fosfat / KOH)", 1, 8, "karyawan", "Penyesuaian pH air tandon dari 7.1 menjadi 6.0"),
    ("Bibit Selada Grand Rapids", 150, 7, "karyawan", "Penyemaian batch baru di Meja Semai Tray 1"),
    ("Rockwool Cultilene", 4, 7, "karyawan", "Pemotongan media semai untuk batch Grand Rapids & Red Oakleaf"),
    ("Yellow Sticky Trap (Perangkap Kutu Daun)", 2, 5, "karyawan", "Pemasangan perangkap kuning di Rak 1 & Rak 2"),
    ("Kalium Bikarbonat / Neem Oil", 1, 4, "karyawan", "Penyemprotan preventif embun tepung di Greenhouse A"),
    ("Nutrisi AB Mix Sayuran Daun", 1, 3, "owner", "Penambahan pekatan AB Mix untuk tandon Greenhouse B"),
    ("MKP (Mono Kalium Fosfat)", 1, 2, "karyawan", "Pemulihan nutrisi Fosfor & Kalium batch SLD-DEMO-003"),
    ("Bakterisida / Fungisida Tembaga (Copper)", 1, 1, "karyawan", "Sanitasi instalasi pipa NFT & pencegahan bercak bakteri"),
]

DEMO_PLANT_BATCHES: list[tuple[str, str, str, int, PlantStatus, str, float]] = [
    ("SLD-DEMO-001", "Selada Keriting", "Grand Rapids", 28, PlantStatus.pertumbuhan,
     "Greenhouse A - Rak 1 (120 lubang NFT)", 1.0),
    ("SLD-DEMO-002", "Selada Cos", "Romaine", 14, PlantStatus.pertumbuhan,
     "Greenhouse A - Rak 2 (80 lubang NFT)", 0.88),
    ("SLD-DEMO-003", "Selada Mentega", "Butterhead", 36, PlantStatus.siap_panen,
     "Greenhouse B - Rak 1 (100 lubang NFT)", 1.05),
    ("SLD-DEMO-004", "Selada Merah", "Red Oakleaf", 6, PlantStatus.pembibitan,
     "Meja Semai - Tray 1 (150 lubang)", 0.92),
    ("SLD-DEMO-005", "Selada Keriting Panen", "Grand Rapids", 42, PlantStatus.dipanen,
     "Greenhouse B - Rak 2 (90 lubang NFT)", 1.02),
]


def seed_demo_inventory_and_plants(
    db,
    owner: User,
    karyawan: User,
    *,
    randomize_missing_ai_qty: bool = False,
) -> dict[str, object]:
    """Seed stok gudang, riwayat pemakaian (`keluar`), dan batch tanaman + growth records secara idempoten."""
    now = utcnow()
    today = date.today()

    existing_items = {
        (it.nama_barang or "").strip().lower(): it
        for it in db.scalars(select(InventoryItem)).unique().all()
    }
    created_items: list[InventoryItem] = []
    skipped_items: list[str] = []

    for entry in DEMO_STOCK_ITEMS:
        nama = str(entry["nama_barang"]).strip()
        key = nama.lower()
        if key in existing_items:
            skipped_items.append(nama)
            continue

        base_qty = int(entry["jumlah_stok"])
        if randomize_missing_ai_qty and "supply_key" in entry:
            base_qty = random.randint(12, 35)

        qty = Decimal(base_qty)
        min_stok = Decimal(int(entry["stok_minimum"]))
        item = InventoryItem(
            nama_barang=nama,
            jenis=entry["jenis"],
            satuan=str(entry["satuan"]),
            jumlah_stok=qty,
            stok_minimum=min_stok,
            keterangan=str(entry["keterangan"]),
            created_by=owner.id,
        )
        db.add(item)
        db.flush()

        db.add(StockMovement(
            inventory_item_id=item.id,
            recorded_by=owner.id,
            petugas_nama=owner.username,
            jenis_pergerakan=StockMovementType.masuk,
            jumlah=qty,
            tanggal=now - timedelta(days=20),
            keterangan="Stok awal gudang (seeder)",
        ))
        existing_items[key] = item
        created_items.append(item)

    # Seed riwayat pemakaian (`keluar`) hanya jika belum ada mutasi keluar sama sekali
    existing_keluar_count = db.scalar(
        select(func.count(StockMovement.id)).where(StockMovement.jenis_pergerakan == StockMovementType.keluar)
    ) or 0
    created_movements = 0
    if existing_keluar_count == 0:
        for nama_barang, qty_int, days_ago, actor_role, note in DEMO_USAGE_MOVEMENTS:
            item = existing_items.get(nama_barang.strip().lower())
            if item is None:
                continue
            qty_dec = Decimal(qty_int)
            current_stok = Decimal(str(item.jumlah_stok or 0))
            if current_stok <= qty_dec:
                continue

            actor = owner if actor_role == "owner" else karyawan
            item.jumlah_stok = current_stok - qty_dec
            db.add(StockMovement(
                inventory_item_id=item.id,
                recorded_by=actor.id,
                petugas_nama=actor.username,
                jenis_pergerakan=StockMovementType.keluar,
                jumlah=qty_dec,
                tanggal=now - timedelta(days=days_ago),
                keterangan=note,
            ))
            created_movements += 1

    # Seed batch tanaman + growth records yang belum ada berdasarkan `kode_tanaman`
    existing_codes = {
        (code or "").strip().lower()
        for code in db.scalars(select(Plant.kode_tanaman)).all()
    }
    created_plants: list[Plant] = []
    created_growth_records = 0

    for kode, nama, varietas, age, st, ket, vigor in DEMO_PLANT_BATCHES:
        if kode.lower() in existing_codes:
            continue
        tanam = today - timedelta(days=age)
        plant = Plant(
            created_by=karyawan.id,
            kode_tanaman=kode,
            nama=nama,
            varietas=varietas,
            tanggal_tanam=tanam,
            tanggal_panen=tanam + timedelta(days=40),
            status=st,
            keterangan=ket,
        )
        db.add(plant)
        db.flush()
        created_plants.append(plant)
        existing_codes.add(kode.lower())

        for day in range(3, age + 1, 4):
            obs_dt = datetime.combine(tanam + timedelta(days=day), datetime.min.time()).replace(hour=8)
            ec_val = round(0.9 + day * 0.015, 3)
            db.add(GrowthRecord(
                plant_id=plant.id,
                recorded_by=karyawan.id,
                tanggal_pengamatan=obs_dt,
                umur_tanaman=day,
                tinggi_cm=Decimal(str(round(reference_height(day) * vigor, 2))),
                jumlah_daun=max(2, round(reference_leaves(day) * vigor)),
                berat_gram=Decimal(str(round(reference_weight(day) * vigor, 2))),
                ph_air=Decimal(str(round(5.8 + (day % 5) * 0.1, 2))),
                suhu_air=Decimal("22.00"),
                ec=Decimal(str(ec_val)),
                suhu_c=Decimal("25.50"),
                kelembapan_persen=Decimal("70.00"),
                intensitas_cahaya=Decimal("14500.00"),
                sumber_data="internal",
                catatan=f"Pengamatan rutin HST {day}",
            ))
            created_growth_records += 1

    return {
        "created_items": created_items,
        "skipped_items": skipped_items,
        "created_movements": created_movements,
        "created_plants": created_plants,
        "created_growth_records": created_growth_records,
    }


def _seed_sample_data(db, owner: User, karyawan: User) -> bool:
    result = seed_demo_inventory_and_plants(db, owner, karyawan)
    return bool(result["created_items"] or result["created_movements"] or result["created_plants"])


def _ensure_seed_diagnosis_image(filename: str, source_name: str, rgb_color: tuple[int, int, int]) -> str:
    rel_path = f"diagnosis/{filename}"
    dest = settings.UPLOAD_DIR / rel_path
    dest.parent.mkdir(parents=True, exist_ok=True)
    if not dest.exists():
        fe_sample = Path(__file__).resolve().parents[3] / "PPL-AGRO-KEL-5" / "public" / "images" / "beds" / source_name
        if fe_sample.is_file():
            shutil.copyfile(fe_sample, dest)
        else:
            img = Image.new("RGB", (640, 480), rgb_color)
            draw = ImageDraw.Draw(img)
            draw.ellipse((140, 80, 500, 400), fill=(52, 168, 83))
            img.save(dest, format="JPEG", quality=85)
    return rel_path


def _seed_diagnoses(db, karyawan: User) -> bool:
    changed = False
    plants = db.scalars(select(Plant).order_by(Plant.id)).all()
    if not plants:
        return False

    if not db.scalar(select(func.count(DiagnosisRecord.id))):
        now = utcnow()
        healthy_di = db.scalar(select(DiseaseInfo).where(DiseaseInfo.nama_penyakit.ilike("%Healthy%")))
        tipburn_di = db.scalar(select(DiseaseInfo).where(DiseaseInfo.nama_penyakit.ilike("%Tip Burn%")))
        normal_nc = db.scalar(select(NutritionCondition).where(NutritionCondition.nama_kondisi.ilike("%Normal%")))
        ca_nc = db.scalar(select(NutritionCondition).where(NutritionCondition.nama_kondisi.ilike("%Kalsium%")))

        img1 = _ensure_seed_diagnosis_image("seed_sld_demo_001.jpg", "bed_a01.jpg", (42, 128, 72))
        img2 = _ensure_seed_diagnosis_image("seed_sld_demo_002.jpg", "bed_a02.jpg", (54, 145, 78))

        p1 = plants[0]
        p2 = plants[1] if len(plants) > 1 else plants[0]

        db.add_all([
            DiagnosisRecord(
                plant_id=p1.id,
                diagnosed_by=karyawan.id,
                tanggal_diagnosis=now - timedelta(hours=4),
                image_path=img1,
                plant_part=PlantPart.daun,
                kelas_diagnosis="Healthy",
                confidence=Decimal("0.98400"),
                disease_info_id=healthy_di.id if healthy_di else None,
                nutrition_condition_id=normal_nc.id if normal_nc else None,
                model="SVM",
                versi_model=lettuce_detector.model_version[:50],
                sumber_data="seeder",
                keterangan="Tanaman dalam kondisi sehat, daun hijau segar merata tanpa bercak maupun nekrosis.",
                rekomendasi="1) Pertahankan pH larutan 5.5 - 6.5 dan nutrisi 560 - 840 ppm. 2) Lanjutkan monitoring rutin.",
            ),
            DiagnosisRecord(
                plant_id=p2.id,
                diagnosed_by=karyawan.id,
                tanggal_diagnosis=now - timedelta(days=1),
                image_path=img2,
                plant_part=PlantPart.daun,
                kelas_diagnosis="Tip Burn",
                confidence=Decimal("0.91200"),
                disease_info_id=tipburn_di.id if tipburn_di else None,
                nutrition_condition_id=ca_nc.id if ca_nc else None,
                model="SVM",
                versi_model=lettuce_detector.model_version[:50],
                sumber_data="seeder",
                keterangan="Terdeteksi gejala ringan ujung daun mengering akibat distribusi Kalsium (Ca) belum merata.",
                rekomendasi="1) Tambahkan Kalsium Nitrat pada larutan nutrisi A. 2) Tingkatkan sirkulasi udara (kipas) pada kanopi.",
            ),
        ])
        changed = True

    return changed


def run_seeder() -> None:
    db = SessionLocal()
    try:
        owner, owner_new = _get_or_create_user(
            db, nama=settings.SEED_OWNER_NAMA, username=settings.SEED_OWNER_USERNAME,
            password=settings.SEED_OWNER_PASSWORD, role=UserRole.owner,
        )
        karyawan, karyawan_new = _get_or_create_user(
            db, nama=settings.SEED_KARYAWAN_NAMA, username=settings.SEED_KARYAWAN_USERNAME,
            password=settings.SEED_KARYAWAN_PASSWORD, role=UserRole.karyawan,
        )
        _seed_knowledge_base(db)
        sample = _seed_sample_data(db, owner, karyawan) if settings.SEED_SAMPLE_DATA else False
        ai_sample = _seed_diagnoses(db, karyawan) if settings.SEED_SAMPLE_DATA else False
        sample = sample or ai_sample
        db.commit()
    except Exception:
        db.rollback()
        logger.exception("Seeder gagal")
        raise
    finally:
        db.close()

    line = "=" * 64
    print(f"\n{line}")
    print("  HIDROPONIK SELADA API - DEFAULT CREDENTIALS (tabel `users`)")
    print(line)
    print(f"  owner    -> username: {settings.SEED_OWNER_USERNAME:<12} | password: {settings.SEED_OWNER_PASSWORD}"
          f"   {'(baru dibuat)' if owner_new else '(sudah ada)'}")
    print(f"  karyawan -> username: {settings.SEED_KARYAWAN_USERNAME:<12} | password: {settings.SEED_KARYAWAN_PASSWORD}"
          f"   {'(baru dibuat)' if karyawan_new else '(sudah ada)'}")
    if sample:
        print("  Basis pengetahuan + contoh inventaris & tanaman telah di-seed.")
    print(f"  Swagger UI : {settings.PUBLIC_BASE_URL}/docs")
    print(f"  ReDoc      : {settings.PUBLIC_BASE_URL}/redoc")
    print(f"{line}\n", flush=True)


if __name__ == "__main__":  # python -m app.utils.seeder
    from app.core.database import init_db

    init_db()
    run_seeder()
