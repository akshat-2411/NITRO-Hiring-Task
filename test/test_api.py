TESTS_HINT = r"""
import io
import json
import os
import pytest
from fastapi.testclient import TestClient
from main import app

client = TestClient(app)

CSV_DATA = "a,b\n1,2\n3,4\n"

def test_upload_and_flow(tmp_path, monkeypatch):
    # upload file
    files = {"upfile": ("small.csv", CSV_DATA, "text/csv")}
    r = client.post("/files", files=files)
    assert r.status_code == 201
    meta = r.json()
    fid = meta["id"]

    # poll progress (eventually should be ready)
    for _ in range(50):
        pr = client.get(f"/files/{fid}/progress").json()
        if pr["status"] == "ready" and pr["progress"] == 100:
            break
    res = client.get(f"/files/{fid}")
    assert res.status_code == 200
    data = res.json()
    assert isinstance(data, list) and len(data) == 2
"""
