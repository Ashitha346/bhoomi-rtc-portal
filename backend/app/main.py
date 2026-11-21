from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from backend.app.routers import auth, protected_test, documents, analytics, verification

app = FastAPI(
    title="Bhoomi RTC Land Record Digitization Portal",
    version="1.0.0",
    description="Government Administration Portal - RTC Digitization Module",
)

# Allow CORS for frontend dev server
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include routers
app.include_router(auth.router)
app.include_router(protected_test.router)
app.include_router(documents.router)
app.include_router(analytics.router)
app.include_router(verification.router)

@app.get("/api/health")
def health_check():
    return {
        "status": "healthy",
        "module": "RTC Digitization Portal",
    }
