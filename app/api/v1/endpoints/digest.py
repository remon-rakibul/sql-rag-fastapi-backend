"""Document ingestion endpoint."""
from fastapi import APIRouter, Depends, UploadFile, File, Form, HTTPException, status
from typing import List, Optional
from sqlalchemy.orm import Session
import json
from app.api.dependencies import get_current_user
from app.core.database import get_db
from app.core.config import settings
from app.models.database import User, Document
from app.models.schemas import DigestRequest, DigestResponse
from app.services.ingestion_service import get_ingestion_service

router = APIRouter(prefix="/digest", tags=["documents"])


@router.post("/urls", response_model=DigestResponse, status_code=status.HTTP_201_CREATED)
async def ingest_urls_only(
    urls: List[str],
    metadata: Optional[dict] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Ingest documents from URLs."""
    ingestion_service = get_ingestion_service()
    
    if not urls or len(urls) == 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="At least one URL must be provided"
        )
    
    MAX_URLS = 50
    if len(urls) > MAX_URLS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Too many URLs. Maximum {MAX_URLS} URLs allowed per request"
        )
    
    metadata_dict = metadata or {}
    
    try:
        doc_ids, chunk_count = await ingestion_service.ingest_urls(
            urls=urls,
            user_id=current_user.id,
            metadata=metadata_dict
        )
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to ingest URLs: {str(e)}"
        )
    
    doc = Document(
        user_id=current_user.id,
        source_type="url",
        source_path=", ".join(urls),
        chunk_count=chunk_count,
        document_ids=json.dumps(doc_ids)
    )
    db.add(doc)
    db.commit()
    
    return DigestResponse(
        document_ids=doc_ids,
        chunk_count=chunk_count,
        status="success"
    )


@router.post("", response_model=DigestResponse, status_code=status.HTTP_201_CREATED)
async def ingest_documents(
    request: Optional[DigestRequest] = None,
    files: Optional[List[UploadFile]] = File(None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Ingest documents from URLs and/or uploaded files."""
    ingestion_service = get_ingestion_service()
    
    all_doc_ids = []
    total_chunks = 0
    
    # Process URLs if provided
    if request and request.urls:
        try:
            doc_ids, chunk_count = await ingestion_service.ingest_urls(
                urls=request.urls,
                user_id=current_user.id,
                metadata=request.metadata
            )
            all_doc_ids.extend(doc_ids)
            total_chunks += chunk_count
        except Exception as e:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Failed to ingest URLs: {str(e)}"
            )
    
    # Process files if provided
    if files:
        file_data = []
        for file in files:
            content = await file.read()
            file_data.append((content, file.filename))
        
        try:
            doc_ids, chunk_count = await ingestion_service.ingest_files(
                files=file_data,
                user_id=current_user.id,
                metadata=request.metadata if request else None
            )
            all_doc_ids.extend(doc_ids)
            total_chunks += chunk_count
        except Exception as e:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Failed to ingest files: {str(e)}"
            )
    
    if not all_doc_ids:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No documents provided. Provide URLs and/or files."
        )
    
    return DigestResponse(
        document_ids=all_doc_ids,
        chunk_count=total_chunks,
        status="success"
    )

