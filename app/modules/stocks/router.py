"""Manajemen Stok Bibit & Nutrisi (`inventory_items` & `stock_movements`) - OWNER (+ pemakaian stok oleh KARYAWAN)."""
from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.common.enums import InventoryType
from app.common.responses import COMMON_ERROR_RESPONSES, APIResponse, pagination_meta, success_response
from app.core.database import get_db
from app.core.dependencies import require_karyawan, require_owner
from app.modules.employees.models import User
from app.modules.stocks import service
from app.modules.stocks.schemas import (
    PlantedOverviewOut,
    StockCreate,
    StockDetailOut,
    StockMovementCreate,
    StockMovementOut,
    StockOut,
    StockUpdate,
    StockUseOut,
    StockUseRequest,
)

router = APIRouter(
    prefix="/stocks",
    tags=["Stocks"],
    responses=COMMON_ERROR_RESPONSES,
)


@router.get("/planted-overview", response_model=APIResponse[PlantedOverviewOut],
            dependencies=[Depends(require_owner)],
            summary="Ringkasan tanaman ditanam")
def planted_overview(db: Session = Depends(get_db)):
    return success_response(PlantedOverviewOut(**service.planted_overview(db)), "Ringkasan tanaman yang ditanam")


@router.get("/available", response_model=APIResponse[list[StockOut]],
            dependencies=[Depends(require_karyawan)],
            summary="Daftar stok tersedia")
def list_available_stocks(
    page: int = Query(1, ge=1),
    per_page: int = Query(100, ge=1, le=100),
    jenis: InventoryType | None = Query(None, description="Filter: bibit | nutrisi | lainnya"),
    search: str | None = Query(None, description="Cari nama_barang / keterangan"),
    db: Session = Depends(get_db),
):
    items, total = service.list_stocks(
        db, page=page, per_page=per_page, jenis=jenis, search=search, available_only=True,
    )
    return success_response(
        [StockOut.model_validate(s) for s in items],
        "Daftar stok tersedia berhasil diambil",
        pagination_meta(page, per_page, total),
    )


@router.post("", response_model=APIResponse[StockOut], status_code=status.HTTP_201_CREATED,
             dependencies=[Depends(require_owner)],
             summary="Tambah stok")
def create_stock(payload: StockCreate, db: Session = Depends(get_db), user: User = Depends(require_owner)):
    item = service.create_stock(db, payload, user)
    return success_response(StockOut.model_validate(item), "Stok berhasil ditambahkan")


@router.get("", response_model=APIResponse[list[StockOut]],
            dependencies=[Depends(require_owner)],
            summary="Daftar stok")
def list_stocks(
    page: int = Query(1, ge=1),
    per_page: int = Query(20, ge=1, le=100),
    jenis: InventoryType | None = Query(None, description="Filter: bibit | nutrisi | lainnya"),
    search: str | None = Query(None, description="Cari nama_barang / keterangan"),
    low_stock_only: bool = Query(False, description="Hanya stok yang <= stok_minimum"),
    available_only: bool = Query(False, description="Hanya stok dengan jumlah_stok > 0"),
    db: Session = Depends(get_db),
):
    items, total = service.list_stocks(
        db, page=page, per_page=per_page, jenis=jenis, search=search,
        low_stock_only=low_stock_only, available_only=available_only,
    )
    return success_response(
        [StockOut.model_validate(s) for s in items],
        "Daftar stok berhasil diambil",
        pagination_meta(page, per_page, total, summary=service.stock_summary(db)),
    )


@router.get("/movements", response_model=APIResponse[list[StockMovementOut]],
            dependencies=[Depends(require_owner)],
            summary="Riwayat pergerakan stok")
def list_recent_movements(
    limit: int = Query(30, ge=1, le=200),
    db: Session = Depends(get_db),
):
    rows = service.list_movements(db, limit=limit)
    return success_response([StockMovementOut.model_validate(m) for m in rows], "Riwayat pergerakan stok")


@router.get("/{stock_id}", response_model=APIResponse[StockDetailOut],
            dependencies=[Depends(require_owner)],
            summary="Detail stok")
def get_stock(stock_id: int, db: Session = Depends(get_db)):
    return success_response(StockDetailOut.model_validate(service.get_stock(db, stock_id)), "Detail stok")


@router.put("/{stock_id}", response_model=APIResponse[StockDetailOut],
            dependencies=[Depends(require_owner)],
            summary="Update stok")
def update_stock(stock_id: int, payload: StockUpdate, db: Session = Depends(get_db),
                 user: User = Depends(require_owner)):
    item = service.update_stock(db, stock_id, payload, user)
    return success_response(StockDetailOut.model_validate(item), "Stok berhasil diperbarui")


@router.post("/{stock_id}/use", response_model=APIResponse[StockUseOut],
             status_code=status.HTTP_201_CREATED,
             dependencies=[Depends(require_karyawan)],
             summary="Catat pemakaian stok")
def use_stock(
    stock_id: int,
    payload: StockUseRequest,
    db: Session = Depends(get_db),
    user: User = Depends(require_karyawan),
):
    result = service.use_stock(db, stock_id, payload, user)
    return success_response(StockUseOut(**result), f"Pemakaian '{result['nama_barang']}' berhasil dicatat")


@router.post("/{stock_id}/movements", response_model=APIResponse[StockMovementOut],
             status_code=status.HTTP_201_CREATED,
             dependencies=[Depends(require_owner)],
             summary="Catat pergerakan stok")
def add_movement(stock_id: int, payload: StockMovementCreate, db: Session = Depends(get_db),
                 user: User = Depends(require_owner)):
    mv = service.add_movement(db, stock_id, payload, user)
    return success_response(StockMovementOut.model_validate(mv), "Pergerakan stok berhasil dicatat")


@router.delete("/{stock_id}", response_model=APIResponse[None],
               dependencies=[Depends(require_owner)],
               summary="Hapus stok")
def delete_stock(stock_id: int, db: Session = Depends(get_db)):
    service.delete_stock(db, stock_id)
    return success_response(None, "Stok berhasil dihapus")
