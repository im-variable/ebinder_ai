"""Entry point for eBinder AI API."""

import uvicorn

if __name__ == "__main__":
    uvicorn.run(
        "ebinder.api:app",
        host="0.0.0.0",
        port=8000,
        reload=True,
    )
