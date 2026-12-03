from io import BytesIO
from urllib.parse import quote

from docx import Document

from app.domains.operations import router as operations_router

MATERIALS_URL = "/api/v1/operations/materials"


async def test_operations_materials_require_login(client):
    assert (await client.get(MATERIALS_URL)).status_code == 401
    response = await client.get(f"{MATERIALS_URL}/mind-map")
    assert response.status_code == 401


async def test_member_can_download_original_materials(admin_client, monkeypatch, tmp_path):
    member = {"username": "library-member", "password": "member-password-123"}
    created = await admin_client.post("/api/v1/users", json={**member, "role": "member"})
    assert created.status_code == 201
    login = await admin_client.post("/api/v1/auth/login", json=member)
    assert login.status_code == 200
    admin_client.headers["Authorization"] = f"Bearer {login.json()['access_token']}"

    monkeypatch.setattr(operations_router, "MATERIALS_DIR", tmp_path)
    materials = [(kind, file) for kind, file in operations_router.MATERIAL_FILES.items() if kind != "outline"]
    for _, filename in materials:
        (tmp_path / filename).write_text(f"Fixture for {filename}", encoding="utf-8")
    assert (await admin_client.get(MATERIALS_URL)).json() == [kind for kind, _ in materials]
    for material_id, filename in materials:
        response = await admin_client.get(f"{MATERIALS_URL}/{material_id}")
        assert response.status_code == 200
        assert response.content == (tmp_path / filename).read_bytes()
        assert response.headers["content-disposition"] == f"attachment; filename*=utf-8''{quote(filename)}"
        assert response.headers["content-type"] == "application/octet-stream"
        assert response.headers["cache-control"] == "private, no-store"

    assert (await admin_client.get(f"{MATERIALS_URL}/unknown")).status_code == 404
    assert (await admin_client.get(f"{MATERIALS_URL}/outline")).status_code == 404


async def test_uploaded_document_is_readable_to_members_and_keeps_original(admin_client):
    url = "/api/v1/operations/documents"
    html = b"<html><body><h2>Supply notes</h2><p>Keep the invoice.</p><script>example()</script></body></html>"
    created = await admin_client.post(url, files={"file": ("supply.html", html, "text/html")})
    assert created.status_code == 201, created.text
    document_id = created.json()["id"].removeprefix("upload-")
    member = {"username": "operations-reader", "password": "reader-password-123"}
    assert (await admin_client.post("/api/v1/users", json={**member, "role": "member"})).status_code == 201
    login = await admin_client.post("/api/v1/auth/login", json=member)
    admin_client.headers["Authorization"] = f"Bearer {login.json()['access_token']}"
    assert (await admin_client.post(url, files={"file": ("example.md", b"notes")})).status_code == 403
    reading = await admin_client.get(f"{url}/{document_id}")
    assert reading.status_code == 200
    assert "## Supply notes" in reading.json()["reading_text"]
    assert "example()" not in reading.json()["reading_text"]
    assert (await admin_client.get(f"{url}/{document_id}/original")).content == html
    assert (await admin_client.get(url)).json()[0]["id"] == created.json()["id"]


async def test_word_document_keeps_heading_and_table(admin_client):
    document = Document()
    document.add_heading("供应商清单", 2)
    table = document.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "商品"
    table.cell(0, 1).text = "成本"
    table.cell(1, 0).text = "收纳盒"
    table.cell(1, 1).text = "20 元"
    original = BytesIO()
    document.save(original)
    url = "/api/v1/operations/documents"
    response = await admin_client.post(url, files={"file": ("报价.docx", original.getvalue())})
    assert response.status_code == 201, response.text
    document_id = response.json()["id"].removeprefix("upload-")
    body = (await admin_client.get(f"{url}/{document_id}")).json()["reading_text"]
    assert "## 供应商清单" in body
    assert "| 收纳盒 | 20 元 |" in body
