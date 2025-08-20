# 📂 FastAPI File Upload & Progress Tracker

A FastAPI-based service that allows users to **upload CSV files**, **track processing progress**, and **retrieve parsed data**.

---

## 🚀 Setup Instructions

### 1. Clone Repository
```bash
git clone https://github.com/akshat-2411/NITRO-Hiring-Task.git
cd NITRO
```

### 2. Create Virtual Environment
```bash
python -m venv .venv
```

Activate it:

- **Windows (PowerShell):**
  ```powershell
  .venv\Scripts\Activate
  ```

- **Linux/Mac:**
  ```bash
  source .venv/bin/activate
  ```

### 3. Install Dependencies
```bash
pip install fastapi uvicorn[standard] sqlalchemy pydantic
```

### 4. Run Server
```bash
python -m uvicorn main:app --reload
```

Server will start at:  
👉 http://127.0.0.1:8000

---

## 📖 API Documentation

FastAPI automatically provides Swagger UI docs:  
👉 http://127.0.0.1:8000/docs

### Endpoints

#### 1. **Health Check**
- **GET /**  
- **GET /health**  
Returns a simple status message.

✅ **Response:**
```json
{
  "message": "File Upload API is running 🚀"
}
```

---

#### 2. **Upload File**
- **POST /files**  
Upload a CSV file.

📌 **Request (multipart/form-data):**
```bash
curl -X POST "http://127.0.0.1:8000/files" \
  -F "upfile=@sample.csv"
```

✅ **Response:**
```json
{
  "id": "8f0d57e5-d6c4-4a90-8d07-3e3b93e64891",
  "filename": "sample.csv",
  "status": "processing"
}
```

---

#### 3. **Check File Progress**
- **GET /files/{file_id}/progress**

📌 **Request:**
```bash
curl http://127.0.0.1:8000/files/8f0d57e5-d6c4-4a90-8d07-3e3b93e64891/progress
```

✅ **Response (while processing):**
```json
{
  "id": "8f0d57e5-d6c4-4a90-8d07-3e3b93e64891",
  "status": "processing",
  "progress": 40
}
```

✅ **Response (when ready):**
```json
{
  "id": "8f0d57e5-d6c4-4a90-8d07-3e3b93e64891",
  "status": "ready",
  "progress": 100
}
```

---

#### 4. **Get Processed Data**
- **GET /files/{file_id}**

📌 **Request:**
```bash
curl http://127.0.0.1:8000/files/8f0d57e5-d6c4-4a90-8d07-3e3b93e64891
```

✅ **Response:**
```json
[
  {"a": "1", "b": "2"},
  {"a": "3", "b": "4"}
]
```

---

## 🧪 Running Tests

If you have `pytest` installed:
```bash
pytest
```

---

## 📌 Notes
- Uploaded files are processed **asynchronously in background tasks**.
- Current version supports **CSV**; can be extended to other file types.
- Database is managed with **SQLAlchemy + SQLite**.

---

## ✨ Example Flow
1. Upload `small.csv`
2. Poll `/files/{id}/progress` until status = `ready`
3. Retrieve parsed CSV rows from `/files/{id}`

---

👨‍💻 Built with **FastAPI + Uvicorn + SQLAlchemy**
