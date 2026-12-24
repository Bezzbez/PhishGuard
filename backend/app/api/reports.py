"""The report of a case, as a download."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Query, Response

from app.api.analyses import Reader
from app.api.deps import Db
from app.services import reports
from app.services.reports import ReportFormat

router = APIRouter(prefix="/api/v1")


@router.get(
    "/cases/{case_id}/report",
    summary="The report of a case as HTML, PDF or JSON",
    response_class=Response,
    responses={
        200: {
            "description": "The report, always as a download",
            "content": {
                kind.partition(";")[0]: {"schema": {"type": "string", "format": "binary"}}
                for kind in reports.MEDIA_TYPES.values()
            },
        }
    },
)
def get_report(
    case_id: uuid.UUID,
    user: Reader,
    db: Db,
    kind: Annotated[ReportFormat, Query(alias="format")],
) -> Response:
    file = reports.create(db, user, case_id, kind)
    return Response(
        file.data,
        media_type=file.media_type,
        headers={"Content-Disposition": f'attachment; filename="{file.name}"'},
    )
