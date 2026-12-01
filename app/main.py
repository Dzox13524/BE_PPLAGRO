"""FastAPI entrypoint:
- `/`       : Redirect browser ke `/docs`, atau JSON info untuk API client
- `/docs`   : Standard FastAPI Swagger UI
- `/redoc`  : Built-in ReDoc
- `/health` : Health check server
"""
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from app.common.exceptions import register_exception_handlers
from app.common.responses import success_response
from app.core.config import settings
from app.core.database import init_db
from app.modules.auth.router import router as auth_router
from app.modules.diagnosis.cv_detector import lettuce_detector
from app.modules.diagnosis.leaf_validator import leaf_validator
from app.modules.diagnosis.nutrient_detector import nutrition_detector
from app.modules.diagnosis.router import router as diagnosis_router
from app.modules.employees.router import router as employees_router
from app.modules.plants.router import router as plants_router
from app.modules.stocks.router import router as stocks_router
from app.utils.seeder import run_seeder

logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s")
logger = logging.getLogger("lettuce-api")

# Folder harus ada sebelum StaticFiles di-mount
settings.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
settings.ML_MODELS_DIR.mkdir(parents=True, exist_ok=True)


@asynccontextmanager
async def lifespan(_: FastAPI):
    logger.info("Starting %s v%s (%s)", settings.APP_NAME, settings.APP_VERSION, settings.APP_ENV)
    init_db()
    run_seeder()
    lettuce_detector.load(settings.ML_MODELS_DIR)
    logger.info("AI Diagnosis mode: %s", lettuce_detector.mode)
    nutrition_detector.load(settings.ML_MODELS_DIR)
    logger.info("AI Nutrition mode: %s", nutrition_detector.mode)
    leaf_validator.load()
    logger.info("Leaf gate mode: %s", leaf_validator.mode)
    yield
    logger.info("Shutting down %s", settings.APP_NAME)


DESCRIPTION = (
    "REST API Manajemen & Diagnosis Kesehatan Selada Hidroponik.\n\n"
    f"Akun demo: `{settings.SEED_OWNER_USERNAME}` / `{settings.SEED_OWNER_PASSWORD}` (owner) "
    f"| `{settings.SEED_KARYAWAN_USERNAME}` / `{settings.SEED_KARYAWAN_PASSWORD}` (karyawan)"
)

TAGS_METADATA = [
    {"name": "Auth", "description": "Autentikasi & profil pengguna"},
    {"name": "Employees", "description": "Manajemen akun karyawan (Owner)"},
    {"name": "Stocks", "description": "Manajemen stok bibit & nutrisi"},
    {"name": "Plants", "description": "Data tanaman & catatan pertumbuhan"},
    {"name": "Diagnosis", "description": "Diagnosis penyakit & nutrisi tanaman (AI)"},
    {"name": "System", "description": "Health check server"},
]

app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    description=DESCRIPTION,
    openapi_tags=TAGS_METADATA,
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc",
    swagger_ui_parameters={
        "docExpansion": "list",
        "filter": True,
        "persistAuthorization": True,
        "displayRequestDuration": True,
        "defaultModelsExpandDepth": 0,
    },
)

_origins = settings.cors_origins_list
app.add_middleware(
    CORSMiddleware,
    allow_origins=_origins,
    allow_credentials=_origins != ["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

register_exception_handlers(app)

app.mount("/uploads", StaticFiles(directory=str(settings.UPLOAD_DIR)), name="uploads")

for r in (auth_router, employees_router, stocks_router, plants_router, diagnosis_router):
    app.include_router(r, prefix=settings.API_V1_PREFIX)


@app.get("/", include_in_schema=False)
def root(request: Request):
    """Redirect browser ke Swagger UI `/docs`, atau kembalikan JSON info untuk API client."""
    accept = (request.headers.get("accept") or "").lower()
    if "text/html" in accept:
        return RedirectResponse(url="/docs")
    return JSONResponse(
        success_response(
            {
                "name": settings.APP_NAME,
                "version": settings.APP_VERSION,
                "docs": "/docs",
                "redoc": "/redoc",
                "openapi": app.openapi_url or "/openapi.json",
                "health": "/health",
            },
            "Lettuce Management API berjalan",
        )
    )


@app.get("/health", tags=["System"], summary="Health check")
def health():
    return success_response(
        {
            "database": "ok",
            "ai_diagnosis": lettuce_detector.mode,
            "ai_nutrition": nutrition_detector.mode,
        },
        "Healthy",
    )
