import os

import uvicorn

if __name__ == "__main__":
    uvicorn.run(
        "app.main:app",
        host=os.getenv("BACKEND_HOST", "127.0.0.1"),
        port=int(os.getenv("BACKEND_PORT", "8001")),
        reload=os.getenv("BACKEND_RELOAD", "true").strip().lower() in ("1", "true", "yes", "on"),
    )
