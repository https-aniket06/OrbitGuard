"""Production ASGI entrypoint (no development reload)."""

import os
import uvicorn

if __name__ == "__main__":
    host = os.environ.get("ORBITGUARD_HOST", "0.0.0.0")
    port = int(os.environ.get("ORBITGUARD_PORT", "8000"))
    uvicorn.run("app.main:app", host=host, port=port, reload=False)
