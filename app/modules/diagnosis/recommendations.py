"""Pemetaan rekomendasi bahan/barang penanganan penyakit & nutrisi selada terhadap stok gudang (`inventory_items`)."""
from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from app.modules.diagnosis.cv_detector import DISEASE_KB
from app.modules.diagnosis.nutrient_detector import NUTRITION_KB

if TYPE_CHECKING:
    from app.modules.diagnosis.models import DiagnosisRecord
    from app.modules.stocks.models import InventoryItem


@dataclass(frozen=True)
class SupplySpec:
    key: str
    product_name: str
    category: str
    keywords: tuple[str, ...]
    reason: str
    usage_tip: str


SUPPLY_CATALOG: dict[str, SupplySpec] = {
    "ab_mix": SupplySpec(
        key="ab_mix",
        product_name="Nutrisi AB Mix Sayuran Daun",
        category="nutrisi",
        keywords=("ab mix", "ab-mix", "nutrisi ab", "pekatan"),
        reason="Menyeimbangkan pasokan unsur hara makro (N, P, K) dan mikro hidroponik.",
        usage_tip="Larutkan pekatan A & B sesuai takaran hingga EC 0.8 - 1.4 mS/cm dan jaga pH 5.5 - 6.5.",
    ),
    "calcinit": SupplySpec(
        key="calcinit",
        product_name="Kalsium Nitrat (Calcinit)",
        category="nutrisi",
        keywords=("kalsium", "calcinit", "calcium", "nitrat"),
        reason="Mengatasi defisiensi Kalsium (pemicu Tip Burn) serta memasok Nitrogen nitrat.",
        usage_tip="Tambahkan pada stok pekatan A sesuai anjuran tanpa mencampur langsung dengan sulfat/fosfat pekat.",
    ),
    "mkp": SupplySpec(
        key="mkp",
        product_name="MKP (Mono Kalium Fosfat)",
        category="nutrisi",
        keywords=("mkp", "mono kalium fosfat", "fosfat", "phosphat"),
        reason="Suplemen cepat serap untuk mengatasi defisiensi Fosfor (P) maupun Kalium (K).",
        usage_tip="Aplikasikan dosis rendah secara terukur sambil memastikan pH air di 5.5 - 6.5 agar fosfat terserap optimal.",
    ),
    "k2so4": SupplySpec(
        key="k2so4",
        product_name="Kalium Sulfat (K2SO4 / ZK)",
        category="nutrisi",
        keywords=("k2so4", "kalium sulfat", "zk", "potassium sulfate"),
        reason="Sumber unsur Kalium (K) murni untuk memperbaiki nekrosis tepi daun dan ketahanan jaringan.",
        usage_tip="Kuras tandon dan tambahkan sumber Kalium terkontrol bila rasio ion K menurun.",
    ),
    "ph_buffer": SupplySpec(
        key="ph_buffer",
        product_name="Larutan pH Down / pH Up (Asam Fosfat / KOH)",
        category="nutrisi",
        keywords=("ph down", "ph up", "asam fosfat", "buffer ph"),
        reason="Menstabilkan pH tandon pada 5.5 - 6.5 agar unsur Nitrogen, Fosfor, dan Kalium tidak terkunci.",
        usage_tip="Teteskan bertahap ke tandon sirkulasi lalu ukur ulang dengan pH meter setelah 15 menit.",
    ),
    "copper_bactericide": SupplySpec(
        key="copper_bactericide",
        product_name="Bakterisida / Fungisida Berbahan Tembaga (Copper)",
        category="lainnya",
        keywords=("tembaga", "copper", "bakterisida", "bacillus", "fungisida"),
        reason="Mengendalikan infeksi bakteri dan jamur bercak/hawar daun agar tidak menyebar ke talang lain.",
        usage_tip="Pangkas daun terinfeksi terlebih dahulu lalu aplikasikan sesuai dosis label tanpa mencipratkan air berlebih.",
    ),
    "oomycete_fungicide": SupplySpec(
        key="oomycete_fungicide",
        product_name="Fungisida Oomycete (Mandipropamid / Metalaksil)",
        category="lainnya",
        keywords=("oomycete", "mandipropamid", "metalaksil", "mancozeb", "fungisida"),
        reason="Penanganan khusus embun bulu (Bremia lactucae) pada kelembapan tinggi.",
        usage_tip="Isolasi tanaman terdampak, turunkan kelembapan < 85%, lalu semprot sesuai petunjuk teknis.",
    ),
    "powdery_control": SupplySpec(
        key="powdery_control",
        product_name="Kalium Bikarbonat / Neem Oil",
        category="lainnya",
        keywords=("bikarbonat", "neem", "nimba", "trichoderma", "fungisida"),
        reason="Menghentikan penyebaran spora putih embun tepung (Powdery Mildew) pada helai daun.",
        usage_tip="Buang daun bertepung lalu semprot larutan kalium bikarbonat (±3 g/L) atau neem oil tipis merata.",
    ),
    "sticky_trap": SupplySpec(
        key="sticky_trap",
        product_name="Yellow Sticky Trap (Perangkap Kutu Daun)",
        category="lainnya",
        keywords=("sticky trap", "perangkap kuning", "perangkap", "insektisida"),
        reason="Mengendalikan kutu daun (aphid) yang menjadi vektor penyebar Lettuce Mosaic Virus.",
        usage_tip="Gantung di beberapa titik dekat kanopi tanaman untuk memantau & memerangkap serangga vektor.",
    ),
    "healthy_seed": SupplySpec(
        key="healthy_seed",
        product_name="Bibit Selada Bebas Virus & Rockwool Bersih",
        category="bibit",
        keywords=("bibit", "benih", "selada"),
        reason="Mengganti tanaman terinfeksi virus (tidak dapat disembuhkan) dengan bibit sehat bersertifikat.",
        usage_tip="Cabut tanaman terinfeksi virus dan lakukan penyemaian ulang dengan bibit bebas LMV.",
    ),
}


def _normalize_key(label: str | None) -> str:
    return (label or "").strip().lower().replace("-", "_").replace(" ", "_")


def _specs_for_disease(label: str | None) -> list[tuple[str, str]]:
    """Return list of (condition_display, supply_key)."""
    norm = _normalize_key(label)
    if norm in ("bacterial", "leaf_blight", "septoria_blight", "lettuce___anthracnose", "anthracnose"):
        display = DISEASE_KB.get(label or "", {}).get("display", label or "Penyakit Daun")
        return [(display, "copper_bactericide")]
    if norm in ("downy_mildew",):
        return [("Downy Mildew (Embun Bulu)", "oomycete_fungicide")]
    if norm in ("powdery_mildew",):
        return [("Powdery Mildew (Embun Tepung)", "powdery_control")]
    if norm in ("lettuce_mosaic_virus",):
        return [
            ("Lettuce Mosaic Virus", "sticky_trap"),
            ("Lettuce Mosaic Virus", "healthy_seed"),
        ]
    if norm in ("tip_burn",):
        return [("Tip Burn (Ujung Daun Terbakar)", "calcinit")]
    if norm == "healthy":
        return [("Tanaman Sehat", "ab_mix")]
    return []


def _specs_for_nutrition_label(label: str) -> list[tuple[str, str]]:
    low = label.lower()
    if "fosfor" in low:
        return [("Defisiensi Fosfor (P)", "mkp"), ("Defisiensi Fosfor (P)", "ab_mix"), ("Defisiensi Fosfor (P)", "ph_buffer")]
    if "kalium" in low:
        return [("Defisiensi Kalium (K)", "ab_mix"), ("Defisiensi Kalium (K)", "k2so4")]
    if "kelebihan nitrogen" in low:
        return [("Kelebihan Nitrogen (N)", "ph_buffer")]
    if "nitrogen" in low:
        return [("Defisiensi Nitrogen (N)", "ab_mix"), ("Defisiensi Nitrogen (N)", "calcinit")]
    if "kalsium" in low:
        return [("Kekurangan Kalsium (Ca)", "calcinit")]
    if "healthy" in low or "normal" in low:
        return [("Nutrisi Optimal", "ab_mix")]
    return []


def _match_inventory(spec: SupplySpec, items: list[InventoryItem]) -> InventoryItem | None:
    scored: list[tuple[int, float, InventoryItem]] = []
    for it in items:
        hay = f"{it.nama_barang or ''} {it.keterangan or ''}".lower()
        hits = sum(1 for kw in spec.keywords if kw in hay)
        if hits == 0:
            continue
        qty = float(it.jumlah_stok or 0)
        cat_bonus = 2 if (it.jenis and it.jenis.value == spec.category) else 0
        avail_bonus = 100 if qty > 0 else 0
        scored.append((avail_bonus + hits * 10 + cat_bonus, qty, it))
    if not scored:
        return None
    scored.sort(key=lambda row: (row[0], row[1]), reverse=True)
    return scored[0][2]


def build_stock_recommendations(record: DiagnosisRecord, inventory_items: list[InventoryItem]) -> list[dict[str, Any]]:
    """Cocokkan kondisi penyakit & nutrisi hasil diagnosis terhadap stok gudang saat ini."""
    pairs: list[tuple[str, str]] = []
    pairs.extend(_specs_for_disease(record.kelas_diagnosis))

    nut_labels = [s.strip() for s in (record.kelas_nutrisi or "").split(",") if s.strip()]
    if nut_labels:
        for lbl in nut_labels:
            pairs.extend(_specs_for_nutrition_label(lbl))
    elif record.nutrition_condition_rel and record.nutrition_condition_rel.nama_kondisi:
        pairs.extend(_specs_for_nutrition_label(record.nutrition_condition_rel.nama_kondisi))

    grouped_conditions: dict[str, list[str]] = {}
    ordered_keys: list[str] = []
    has_issue = any(key != "ab_mix" for _, key in pairs)

    for cond_name, supply_key in pairs:
        if supply_key not in SUPPLY_CATALOG:
            continue
        # Jika sudah ada kondisi bermasalah, jangan campur label rutin "Tanaman Sehat / Nutrisi Optimal" ke alasan AB Mix
        if has_issue and supply_key == "ab_mix" and cond_name in ("Tanaman Sehat", "Nutrisi Optimal"):
            continue
        if supply_key not in grouped_conditions:
            grouped_conditions[supply_key] = []
            ordered_keys.append(supply_key)
        if cond_name not in grouped_conditions[supply_key]:
            grouped_conditions[supply_key].append(cond_name)

    results: list[dict[str, Any]] = []
    for supply_key in ordered_keys:
        spec = SUPPLY_CATALOG[supply_key]
        conds = grouped_conditions[supply_key]
        matched = _match_inventory(spec, inventory_items)

        if matched is not None:
            qty = float(matched.jumlah_stok or 0)
            min_qty = float(matched.stok_minimum or 0)
            is_low = qty <= min_qty
            if qty > 0:
                results.append({
                    "inventory_item_id": matched.id,
                    "product_name": spec.product_name,
                    "inventory_name": matched.nama_barang,
                    "available": True,
                    "action_label": "Stok Menipis — Gunakan & Restock" if is_low else "Gunakan dari Stok Gudang",
                    "jumlah_stok": qty,
                    "satuan": matched.satuan,
                    "is_low_stock": is_low,
                    "for_conditions": conds,
                    "reason": spec.reason,
                    "usage_tip": spec.usage_tip,
                })
            else:
                results.append({
                    "inventory_item_id": matched.id,
                    "product_name": spec.product_name,
                    "inventory_name": matched.nama_barang,
                    "available": False,
                    "action_label": "Stok Habis — Perlu Membeli",
                    "jumlah_stok": 0.0,
                    "satuan": matched.satuan,
                    "is_low_stock": True,
                    "for_conditions": conds,
                    "reason": spec.reason,
                    "usage_tip": spec.usage_tip,
                })
        else:
            results.append({
                "inventory_item_id": None,
                "product_name": spec.product_name,
                "inventory_name": None,
                "available": False,
                "action_label": "Belum Ada di Gudang — Perlu Membeli",
                "jumlah_stok": None,
                "satuan": None,
                "is_low_stock": False,
                "for_conditions": conds,
                "reason": spec.reason,
                "usage_tip": spec.usage_tip,
            })

    # Urutkan barang yang tersedia di gudang lebih dulu, lalu barang yang perlu dibeli
    results.sort(key=lambda r: (0 if r["available"] else 1, r["product_name"]))
    return results


def extract_disease_symptoms(record: DiagnosisRecord) -> str | None:
    if record.disease_info_rel and record.disease_info_rel.gejala:
        return record.disease_info_rel.gejala
    kb = DISEASE_KB.get(record.kelas_diagnosis or "")
    if kb and kb.get("disease_info"):
        return str(kb["disease_info"])
    return None


def extract_nutrition_symptoms(record: DiagnosisRecord) -> str | None:
    labels = [s.strip() for s in (record.kelas_nutrisi or "").split(",") if s.strip()]
    parts: list[str] = []
    for lbl in labels:
        kb = NUTRITION_KB.get(lbl)
        if kb and kb.get("symptoms"):
            disp = kb.get("display", lbl)
            sym = str(kb["symptoms"])
            parts.append(f"{disp}: {sym}" if len(labels) > 1 else sym)
    if parts:
        return " ".join(parts)
    if record.nutrition_condition_rel and record.nutrition_condition_rel.gejala:
        return record.nutrition_condition_rel.gejala
    return None
