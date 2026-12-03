from pathlib import PurePath
from urllib.parse import quote

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import undefer
from starlette.responses import Response

from app.core.deps import AdminUser, CurrentUser, SessionDep
from app.core.uploads import TooLarge, read_limited
from app.domains.account.access import staff_route
from app.domains.message.knowledge import UnsupportedFile
from app.domains.operations.documents import MATERIAL_FILES, MATERIALS_DIR, MAX_UPLOAD_BYTES, uploaded_reading_text
from app.domains.operations.knowledge import index_document
from app.domains.operations.knowledge import router as knowledge_router
from app.domains.operations.models import OperationsDocument
from app.domains.operations.workbench import router as workbench_router

router = APIRouter(prefix="/operations", tags=["operations"])
router.include_router(workbench_router)
router.include_router(knowledge_router)
PRIVATE_HEADERS = {"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"}


class LibraryDocument(BaseModel):
    id: str
    title: str
    filename: str
    source: str = "管理员上传"


class LibraryDocumentRead(LibraryDocument):
    reading_text: str


def _document_info(document_id: int, title: str, filename: str) -> LibraryDocument:
    return LibraryDocument(id=f"upload-{document_id}", title=title, filename=filename)


@router.get("/documents", response_model=list[LibraryDocument])
@staff_route("operations")
async def list_documents(_: CurrentUser, session: SessionDep) -> list[LibraryDocument]:
    rows = await session.execute(
        select(OperationsDocument.id, OperationsDocument.title, OperationsDocument.filename).order_by(
            OperationsDocument.id.desc()
        )
    )
    return [_document_info(row.id, row.title, row.filename) for row in rows]


@router.post("/documents", response_model=LibraryDocument, status_code=201)
async def upload_document(
    admin: AdminUser, session: SessionDep, file: UploadFile = File(...), title: str = Form(default="")
) -> LibraryDocument:
    filename = PurePath((file.filename or "").replace("\\", "/")).name
    title = title.strip() or PurePath(filename).stem
    if not filename or not title or len(title) > 200 or len(filename) > 200:
        raise HTTPException(400, "文件名和资料标题必须为 1–200 个字符")
    try:
        data = await read_limited(file, MAX_UPLOAD_BYTES, "原件不能超过 10MB")
        reading_text = await uploaded_reading_text(filename, data, title)
    except (TooLarge, UnsupportedFile) as exc:
        raise HTTPException(400, str(exc)) from exc
    document = OperationsDocument(
        uploaded_by=admin.id, title=title, filename=filename, original=data, reading_text=reading_text
    )
    session.add(document)
    await session.flush()
    index_document(session, document)
    await session.commit()
    return _document_info(document.id, document.title, document.filename)


@router.get("/documents/{document_id}", response_model=LibraryDocumentRead)
@staff_route("operations")
async def read_document(
    document_id: int, _: CurrentUser, session: SessionDep, response: Response
) -> LibraryDocumentRead:
    document = await session.get(OperationsDocument, document_id)
    if document is None:
        raise HTTPException(404, "资料不存在")
    response.headers.update(PRIVATE_HEADERS)
    return LibraryDocumentRead(
        **_document_info(document.id, document.title, document.filename).model_dump(),
        reading_text=document.reading_text,
    )


@router.get("/documents/{document_id}/original")
@staff_route("operations")
async def download_uploaded(document_id: int, _: CurrentUser, session: SessionDep) -> Response:
    document = await session.get(OperationsDocument, document_id, options=(undefer(OperationsDocument.original),))
    if document is None:
        raise HTTPException(404, "资料不存在")
    return Response(
        document.original,
        media_type="application/octet-stream",
        headers={
            **PRIVATE_HEADERS,
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(document.filename, safe='')}",
        },
    )


@router.get("/materials")
@staff_route("operations")
def list_bundled_materials(_: CurrentUser) -> list[str]:
    return [kind for kind, name in MATERIAL_FILES.items() if (MATERIALS_DIR / name).is_file()]


@router.get("/materials/{material_id}", response_class=FileResponse)
@staff_route("operations")
def download_material(material_id: str, _: CurrentUser) -> FileResponse:
    filename = MATERIAL_FILES.get(material_id)
    if filename is None:
        raise HTTPException(status_code=404, detail="资料不存在")
    path = MATERIALS_DIR / filename
    if not path.is_file():
        raise HTTPException(status_code=404, detail="资料文件未找到")
    return FileResponse(
        path,
        filename=filename,
        media_type="application/octet-stream",
        headers=PRIVATE_HEADERS,
    )
