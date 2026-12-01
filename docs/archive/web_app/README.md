# Web API for Multi-Agent RAG Customer Support

This directory contains the FastAPI API service for the customer support system.

## Running the Application

1. From the repository root, ensure the existing virtual environment is available.
2. Make sure the Qdrant service is running and the core vector collections are initialized:
   `.\.venv\Scripts\python.exe -m backend.app.scripts.build_vector_index`
3. Start the API service from the repository root:
   `.\.venv\Scripts\uvicorn.exe backend.app.main:app --host 0.0.0.0 --port 8001`
4. Start the Next frontend separately from `frontend/`.

This directory now keeps API, auth, session, and approval-related logic only. The old server-rendered chat page has been removed.
