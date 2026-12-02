# Rancangan Database & ERD — Backend Hidroponik Selada (`lettuce-backend-api`)

Dokumen ini mendeskripsikan rancangan basis data aktual yang diimplementasikan pada Backend FastAPI (`lettuce-backend-api`) menggunakan SQLAlchemy 2.0 ORM (`app/core/database.py` & `app/modules/*/models.py`).

- **Engine yang didukung**:
  - **PostgreSQL** (production, via `DATABASE_URL=postgresql+psycopg2://...`)
  - **SQLite** (lokal/development default: `hidroponik_selada.db`, dengan `PRAGMA foreign_keys=ON`)
  - **MySQL** (opsional via `DATABASE_URL=mysql+pymysql://...`)
- **Inisialisasi skema**: `init_db()` memanggil `Base.metadata.create_all(bind=engine)` dan `_sync_diagnosis_nutrition_columns()`.
- **Skema DBML (siap import ke dbdiagram.io)**: [hidroponik_selada.dbml](./hidroponik_selada.dbml)

---

## 1. Entity Relationship Diagram (ERD)

```mermaid
erDiagram
    users {
        integer id PK
        varchar_100 nama
        varchar_50 username UK
        varchar_255 password
        user_role role
        datetime created_at
        datetime updated_at
    }

    plants {
        integer id PK
        integer created_by FK
        varchar_50 kode_tanaman UK
        varchar_100 nama
        varchar_100 varietas
        date tanggal_tanam
        date tanggal_panen
        plant_status status
        text keterangan
        datetime created_at
        datetime updated_at
    }

    growth_records {
        integer id PK
        integer plant_id FK
        integer recorded_by FK
        datetime tanggal_pengamatan
        integer umur_tanaman
        numeric_8_2 tinggi_cm
        integer jumlah_daun
        numeric_8_2 berat_gram
        numeric_4_2 ph_air
        numeric_5_2 suhu_air
        numeric_8_3 ec
        numeric_5_2 suhu_c
        numeric_5_2 kelembapan_persen
        numeric_10_2 intensitas_cahaya
        varchar_150 sumber_data
        varchar_150 source_record_id
        text catatan
        datetime created_at
    }

    diagnosis_records {
        integer id PK
        integer plant_id FK
        integer diagnosed_by FK
        datetime tanggal_diagnosis
        varchar_500 image_path
        plant_part plant_part
        varchar_100 kelas_diagnosis
        numeric_6_5 confidence
        varchar_150 kelas_nutrisi
        varchar_50 status_nutrisi
        numeric_6_5 nutrition_confidence
        text nutrition_predictions_json
        integer disease_info_id FK
        integer nutrition_condition_id FK
        varchar_50 model
        varchar_50 versi_model
        varchar_50 nutrition_model
        varchar_100 nutrition_versi_model
        varchar_150 sumber_data
        text keterangan
        text rekomendasi
        datetime created_at
    }

    disease_infos {
        integer id PK
        varchar_150 nama_penyakit
        text deskripsi
        text gejala
        text penanganan_awal
        datetime created_at
        datetime updated_at
    }

    nutrition_conditions {
        integer id PK
        varchar_150 nama_kondisi
        varchar_100 unsur_nutrisi
        text deskripsi
        text gejala
        text penanganan_awal
        datetime created_at
        datetime updated_at
    }

    inventory_items {
        integer id PK
        varchar_150 nama_barang
        inventory_type jenis
        varchar_30 satuan
        numeric_12_2 jumlah_stok
        numeric_12_2 stok_minimum
        text keterangan
        integer created_by FK
        datetime created_at
        datetime updated_at
    }

    stock_movements {
        integer id PK
        integer inventory_item_id FK
        integer recorded_by FK
        varchar_100 petugas_nama
        stock_movement_type jenis_pergerakan
        numeric_12_2 jumlah
        datetime tanggal
        text keterangan
        datetime created_at
    }

    users ||--o{ plants : "membuat (created_by)"
    users |o--o{ growth_records : "mencatat (recorded_by)"
    users |o--o{ diagnosis_records : "mendiagnosis (diagnosed_by)"
    users ||--o{ inventory_items : "membuat (created_by)"
    users ||--o{ stock_movements : "mencatat (recorded_by)"

    plants ||--o{ growth_records : "memiliki (plant_id, CASCADE)"
    plants ||--o{ diagnosis_records : "memiliki (plant_id, CASCADE)"

    disease_infos |o--o{ diagnosis_records : "referensi (disease_info_id)"
    nutrition_conditions |o--o{ diagnosis_records : "referensi (nutrition_condition_id)"

    inventory_items ||--o{ stock_movements : "riwayat (inventory_item_id, CASCADE)"
```

---

## 2. Daftar Enum (`app/common/enums.py`)

| Nama Enum | Nilai yang Diizinkan | Dipakai pada Kolom |
|---|---|---|
| `user_role` | `owner`, `karyawan` | `users.role` |
| `plant_status` | `pembibitan`, `pertumbuhan`, `siap_panen`, `dipanen`, `mati` | `plants.status` |
| `inventory_type` | `bibit`, `nutrisi`, `lainnya` | `inventory_items.jenis` |
| `stock_movement_type` | `masuk`, `keluar` | `stock_movements.jenis_pergerakan` |
| `plant_part` | `daun`, `akar`, `seluruh_tanaman` | `diagnosis_records.plant_part` |

> Catatan: `FinancialType` (`pemasukan`, `pengeluaran`) ada pada `app/common/enums.py`, namun saat ini belum ada tabel modul keuangan pada `Base.metadata`.

---

## 3. Kamus Data (Data Dictionary)

### 3.1 `users` — Pengguna / Akun (`app/modules/employees/models.py`)

| Kolom | Tipe | Constraint / Index | Default | Keterangan |
|---|---|---|---|---|
| `id` | `INTEGER` | PK, Auto Increment | — | ID unik pengguna |
| `nama` | `VARCHAR(100)` | NOT NULL | — | Nama lengkap pengguna |
| `username` | `VARCHAR(50)` | NOT NULL, UNIQUE, INDEX | — | Username untuk login |
| `password` | `VARCHAR(255)` | NOT NULL | — | Hash password (bcrypt) |
| `role` | `ENUM(user_role)` | NOT NULL | `'karyawan'` | Peran: `owner` atau `karyawan` |
| `created_at` | `DATETIME` | Nullable | `CURRENT_TIMESTAMP` | Waktu pembuatan baris |
| `updated_at` | `DATETIME` | Nullable | `NULL` (auto on update) | Waktu pembaruan terakhir |

---

### 3.2 `plants` — Batch / Tanaman Selada (`app/modules/plants/models.py`)

| Kolom | Tipe | Constraint / Index | Default | Keterangan |
|---|---|---|---|---|
| `id` | `INTEGER` | PK, Auto Increment | — | ID unik batch tanaman |
| `created_by` | `INTEGER` | FK → `users.id`, NOT NULL, INDEX | — | Pembuat batch tanaman |
| `kode_tanaman` | `VARCHAR(50)` | NOT NULL, UNIQUE, INDEX | — | Kode unik batch (mis. `PLT-001`) |
| `nama` | `VARCHAR(100)` | NOT NULL | `'Selada'` | Nama tanaman / label batch |
| `varietas` | `VARCHAR(100)` | Nullable | `NULL` | Varietas selada (mis. Grand Rapids, Romaine) |
| `tanggal_tanam` | `DATE` | NOT NULL | — | Tanggal mulai tanam |
| `tanggal_panen` | `DATE` | Nullable | `NULL` | Estimasi / tanggal panen |
| `status` | `ENUM(plant_status)` | NOT NULL | `'pembibitan'` | Status siklus tanam |
| `keterangan` | `TEXT` | Nullable | `NULL` | Catatan batch (termasuk info lubang tanam bila dicatat di keterangan) |
| `created_at` | `DATETIME` | Nullable | `CURRENT_TIMESTAMP` | Waktu pembuatan baris |
| `updated_at` | `DATETIME` | Nullable | `NULL` | Waktu pembaruan terakhir |

---

### 3.3 `growth_records` — Catatan Pertumbuhan Harian (`app/modules/plants/models.py`)

| Kolom | Tipe | Constraint / Index | Default | Keterangan |
|---|---|---|---|---|
| `id` | `INTEGER` | PK, Auto Increment | — | ID unik catatan pertumbuhan |
| `plant_id` | `INTEGER` | FK → `plants.id` (`ON DELETE CASCADE`), NOT NULL | — | Batch tanaman terkait |
| `recorded_by` | `INTEGER` | FK → `users.id` (`ON DELETE SET NULL`), Nullable | `NULL` | Pengguna yang mencatat |
| `tanggal_pengamatan` | `DATETIME` | NOT NULL | — | Waktu pengamatan |
| `umur_tanaman` | `INTEGER` | Nullable | `NULL` | Umur tanaman (hari setelah tanam) |
| `tinggi_cm` | `NUMERIC(8, 2)` | Nullable | `NULL` | Tinggi tanaman (cm) |
| `jumlah_daun` | `INTEGER` | Nullable | `NULL` | Jumlah helai daun |
| `berat_gram` | `NUMERIC(8, 2)` | Nullable | `NULL` | Berat tanaman (gram) |
| `ph_air` | `NUMERIC(4, 2)` | Nullable | `NULL` | Tingkat pH air nutrisi |
| `suhu_air` | `NUMERIC(5, 2)` | Nullable | `NULL` | Suhu air tandon (°C) |
| `ec` | `NUMERIC(8, 3)` | Nullable | `NULL` | Electrical Conductivity (mS/cm) |
| `suhu_c` | `NUMERIC(5, 2)` | Nullable | `NULL` | Suhu udara lingkungan (°C) |
| `kelembapan_persen` | `NUMERIC(5, 2)` | Nullable | `NULL` | Kelembapan udara (%) |
| `intensitas_cahaya` | `NUMERIC(10, 2)` | Nullable | `NULL` | Intensitas cahaya (lux) |
| `sumber_data` | `VARCHAR(150)` | Nullable | `NULL` | Asal data (manual / impor dataset) |
| `source_record_id` | `VARCHAR(150)` | Nullable | `NULL` | ID baris pada dataset eksternal |
| `catatan` | `TEXT` | Nullable | `NULL` | Catatan pengamatan |
| `created_at` | `DATETIME` | Nullable | `CURRENT_TIMESTAMP` | Waktu pembuatan baris |

Index komposit:
- `ix_growth_records_plant_tanggal (plant_id, tanggal_pengamatan)`
- `ix_growth_records_sumber_source_id (sumber_data, source_record_id)`

---

### 3.4 `diagnosis_records` — Hasil Diagnosis Penyakit & Nutrisi (`app/modules/diagnosis/models.py`)

| Kolom | Tipe | Constraint / Index | Default | Keterangan |
|---|---|---|---|---|
| `id` | `INTEGER` | PK, Auto Increment | — | ID unik hasil diagnosis |
| `plant_id` | `INTEGER` | FK → `plants.id` (`ON DELETE CASCADE`), NOT NULL | — | Batch tanaman yang didiagnosis |
| `diagnosed_by` | `INTEGER` | FK → `users.id` (`ON DELETE SET NULL`), Nullable | `NULL` | Pengguna yang melakukan diagnosis |
| `tanggal_diagnosis` | `DATETIME` | NOT NULL | — | Waktu diagnosis |
| `image_path` | `VARCHAR(500)` | NOT NULL | — | Path file foto daun tersimpan |
| `plant_part` | `ENUM(plant_part)` | Nullable | `'daun'` | Bagian tanaman pada foto |
| `kelas_diagnosis` | `VARCHAR(100)` | NOT NULL | — | Label penyakit terprediksi model AI |
| `confidence` | `NUMERIC(6, 5)` | Nullable | `NULL` | Skor keyakinan model penyakit (`0.00000`–`1.00000`) |
| `kelas_nutrisi` | `VARCHAR(150)` | Nullable | `NULL` | Label kondisi nutrisi terdeteksi (EfficientNet-B0) |
| `status_nutrisi` | `VARCHAR(50)` | Nullable | `NULL` | Ringkasan status nutrisi |
| `nutrition_confidence` | `NUMERIC(6, 5)` | Nullable | `NULL` | Skor keyakinan deteksi nutrisi |
| `nutrition_predictions_json` | `TEXT` | Nullable | `NULL` | Detail skor multi-label nutrisi dalam JSON |
| `disease_info_id` | `INTEGER` | FK → `disease_infos.id` (`ON DELETE SET NULL`), Nullable | `NULL` | Referensi basis pengetahuan penyakit |
| `nutrition_condition_id` | `INTEGER` | FK → `nutrition_conditions.id` (`ON DELETE SET NULL`), Nullable | `NULL` | Referensi basis pengetahuan nutrisi |
| `model` | `VARCHAR(50)` | NOT NULL | `'SVM'` | Nama model deteksi penyakit (runtime diisi model aktif, mis. `efficientnet_v2_s`) |
| `versi_model` | `VARCHAR(50)` | Nullable | `NULL` | Versi/artefak model penyakit |
| `nutrition_model` | `VARCHAR(50)` | Nullable | `NULL` | Nama model nutrisi (mis. `efficientnet_b0`) |
| `nutrition_versi_model` | `VARCHAR(100)` | Nullable | `NULL` | Versi/artefak model nutrisi |
| `sumber_data` | `VARCHAR(150)` | Nullable, INDEX | `NULL` | Asal gambar / dataset |
| `keterangan` | `TEXT` | Nullable | `NULL` | Catatan diagnosis |
| `rekomendasi` | `TEXT` | Nullable | `NULL` | Saran penanganan hasil diagnosis |
| `created_at` | `DATETIME` | Nullable | `CURRENT_TIMESTAMP` | Waktu pembuatan baris |

Index:
- `ix_diagnosis_records_plant_tanggal (plant_id, tanggal_diagnosis)`
- `ix_diagnosis_records_sumber_data (sumber_data)`

---

### 3.5 `disease_infos` — Basis Pengetahuan Penyakit (`app/modules/knowledge_base/models.py`)

| Kolom | Tipe | Constraint / Index | Default | Keterangan |
|---|---|---|---|---|
| `id` | `INTEGER` | PK, Auto Increment | — | ID unik penyakit |
| `nama_penyakit` | `VARCHAR(150)` | NOT NULL, INDEX | — | Nama kelas penyakit (mis. `Downy_mildew`, `Healthy`) |
| `deskripsi` | `TEXT` | Nullable | `NULL` | Penjelasan penyakit |
| `gejala` | `TEXT` | Nullable | `NULL` | Gejala visual |
| `penanganan_awal` | `TEXT` | Nullable | `NULL` | Langkah penanganan awal |
| `created_at` | `DATETIME` | Nullable | `CURRENT_TIMESTAMP` | Waktu pembuatan baris |
| `updated_at` | `DATETIME` | Nullable | `NULL` | Waktu pembaruan terakhir |

---

### 3.6 `nutrition_conditions` — Basis Pengetahuan Kondisi Nutrisi (`app/modules/knowledge_base/models.py`)

| Kolom | Tipe | Constraint / Index | Default | Keterangan |
|---|---|---|---|---|
| `id` | `INTEGER` | PK, Auto Increment | — | ID unik kondisi nutrisi |
| `nama_kondisi` | `VARCHAR(150)` | NOT NULL, INDEX | — | Nama kondisi (mis. `Defisiensi Nitrogen`) |
| `unsur_nutrisi` | `VARCHAR(100)` | Nullable | `NULL` | Unsur hara terkait (N, P, K, dll.) |
| `deskripsi` | `TEXT` | Nullable | `NULL` | Penjelasan kondisi |
| `gejala` | `TEXT` | Nullable | `NULL` | Gejala pada daun |
| `penanganan_awal` | `TEXT` | Nullable | `NULL` | Langkah perbaikan nutrisi |
| `created_at` | `DATETIME` | Nullable | `CURRENT_TIMESTAMP` | Waktu pembuatan baris |
| `updated_at` | `DATETIME` | Nullable | `NULL` | Waktu pembaruan terakhir |

---

### 3.7 `inventory_items` — Master Stok Barang Gudang (`app/modules/stocks/models.py`)

| Kolom | Tipe | Constraint / Index | Default | Keterangan |
|---|---|---|---|---|
| `id` | `INTEGER` | PK, Auto Increment | — | ID unik barang inventaris |
| `nama_barang` | `VARCHAR(150)` | NOT NULL, INDEX | — | Nama barang (bibit, nutrisi, media, dll.) |
| `jenis` | `ENUM(inventory_type)` | NOT NULL, INDEX | — | Kategori: `bibit`, `nutrisi`, `lainnya` |
| `satuan` | `VARCHAR(30)` | NOT NULL | — | Satuan stok (mis. `biji`, `kg`, `pack`, `slab`) |
| `jumlah_stok` | `NUMERIC(12, 2)` | NOT NULL | `0` | Saldo stok tersedia saat ini |
| `stok_minimum` | `NUMERIC(12, 2)` | Nullable | `0` | Ambang batas peringatan stok menipis |
| `keterangan` | `TEXT` | Nullable | `NULL` | Catatan deskripsi barang |
| `created_by` | `INTEGER` | FK → `users.id`, NOT NULL | — | Pemilik/pembuat item stok |
| `created_at` | `DATETIME` | Nullable | `CURRENT_TIMESTAMP` | Waktu pembuatan baris |
| `updated_at` | `DATETIME` | Nullable | `NULL` | Waktu pembaruan terakhir |

---

### 3.8 `stock_movements` — Riwayat Pergerakan Stok (`app/modules/stocks/models.py`)

| Kolom | Tipe | Constraint / Index | Default | Keterangan |
|---|---|---|---|---|
| `id` | `INTEGER` | PK, Auto Increment | — | ID unik mutasi stok |
| `inventory_item_id` | `INTEGER` | FK → `inventory_items.id` (`ON DELETE CASCADE`), NOT NULL, INDEX | — | Barang gudang terkait |
| `recorded_by` | `INTEGER` | FK → `users.id`, NOT NULL | — | User yang mencatat transaksi stok |
| `petugas_nama` | `VARCHAR(100)` | Nullable | `NULL` | Nama/username petugas pelaku pemakaian |
| `jenis_pergerakan` | `ENUM(stock_movement_type)` | NOT NULL | — | Arah transaksi: `masuk` atau `keluar` |
| `jumlah` | `NUMERIC(12, 2)` | NOT NULL | — | Kuantitas masuk/keluar |
| `tanggal` | `DATETIME` | NOT NULL | — | Waktu transaksi stok |
| `keterangan` | `TEXT` | Nullable | `NULL` | Alasan/catatan pemakaian atau restock |
| `created_at` | `DATETIME` | Nullable | `CURRENT_TIMESTAMP` | Waktu pembuatan baris |

---

## 4. Ringkasan Relasi & Integritas Referensial

| Tabel Anak (FK) | Kolom FK | Tabel Induk (PK) | Kardinalitas | Perilaku `ON DELETE` |
|---|---|---|---|---|
| `plants` | `created_by` | `users.id` | N : 1 | Default DB (`RESTRICT` / no cascade) |
| `growth_records` | `plant_id` | `plants.id` | N : 1 | `CASCADE` (dan ORM `delete-orphan`) |
| `growth_records` | `recorded_by` | `users.id` | N : 1 (opsional) | `SET NULL` |
| `diagnosis_records` | `plant_id` | `plants.id` | N : 1 | `CASCADE` (dan ORM `delete-orphan`) |
| `diagnosis_records` | `diagnosed_by` | `users.id` | N : 1 (opsional) | `SET NULL` |
| `diagnosis_records` | `disease_info_id` | `disease_infos.id` | N : 1 (opsional) | `SET NULL` |
| `diagnosis_records` | `nutrition_condition_id` | `nutrition_conditions.id` | N : 1 (opsional) | `SET NULL` |
| `inventory_items` | `created_by` | `users.id` | N : 1 | Default DB (`RESTRICT` / no cascade) |
| `stock_movements` | `inventory_item_id` | `inventory_items.id` | N : 1 | `CASCADE` (dan ORM `delete-orphan`) |
| `stock_movements` | `recorded_by` | `users.id` | N : 1 | Default DB (`RESTRICT` / no cascade) |
