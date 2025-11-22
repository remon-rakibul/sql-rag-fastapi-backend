"""Document removal endpoint."""
from fastapi import APIRouter, Depends, HTTPException, status, Path
from sqlalchemy.orm import Session
import json
from app.api.dependencies import get_current_user
from app.core.database import get_db
from app.models.database import User, Document
from app.models.schemas import RemoveRequest, RemoveResponse
from app.services.vector_store_service import get_vector_store_service

router = APIRouter(prefix="/remove", tags=["documents"])


@router.delete("", response_model=RemoveResponse)
def remove_documents(
    request: RemoveRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Remove documents from vector store."""
    if not request.document_ids or len(request.document_ids) == 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="document_ids list cannot be empty"
        )
    
    vector_store_service = get_vector_store_service()
    
    user_docs = db.query(Document).filter(
        Document.user_id == current_user.id
    ).all()
    
    all_user_doc_ids = set()
    for doc in user_docs:
        if doc.document_ids:
            try:
                doc_ids = json.loads(doc.document_ids)
                all_user_doc_ids.update(doc_ids)
            except json.JSONDecodeError:
                continue
    
    valid_ids = [doc_id for doc_id in request.document_ids if doc_id in all_user_doc_ids]
    
    if not valid_ids:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No valid documents found to remove"
        )
    
    try:
        vector_store_service.delete_documents(valid_ids)
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to remove documents from vector store: {str(e)}"
        )
    
    docs_to_delete = []
    for doc in user_docs:
        if doc.document_ids:
            try:
                doc_ids = json.loads(doc.document_ids)
                remaining_ids = [doc_id for doc_id in doc_ids if doc_id not in valid_ids]
                
                if remaining_ids:
                    doc.document_ids = json.dumps(remaining_ids)
                    doc.chunk_count = len(remaining_ids)
                else:
                    docs_to_delete.append(doc)
            except json.JSONDecodeError:
                docs_to_delete.append(doc)
    
    for doc in docs_to_delete:
        db.delete(doc)
    
    try:
        db.commit()
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to remove documents: {str(e)}"
        )
    
    return RemoveResponse(
        removed_count=len(valid_ids),
        status="success"
    )


@router.delete("/by-record/{record_id}", response_model=RemoveResponse)
def remove_document_by_record_id(
    record_id: int = Path(..., description="Database record ID from /data endpoint"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Remove a document by its database record ID."""
    vector_store_service = get_vector_store_service()
    
    doc = db.query(Document).filter(
        Document.id == record_id,
        Document.user_id == current_user.id
    ).first()
    
    if not doc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Document with id {record_id} not found or doesn't belong to you"
        )
    
    doc_ids = []
    if doc.document_ids:
        try:
            doc_ids = json.loads(doc.document_ids)
        except json.JSONDecodeError:
            pass
    
    if not doc_ids:
        db.delete(doc)
        try:
            db.commit()
        except Exception as e:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Failed to remove document: {str(e)}"
            )
        
        return RemoveResponse(
            removed_count=0,
            status="success"
        )
    
    try:
        vector_store_service.delete_documents(doc_ids)
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to remove documents from vector store: {str(e)}"
        )
    
    db.delete(doc)
    
    try:
        db.commit()
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to remove document: {str(e)}"
        )
    
    return RemoveResponse(
        removed_count=len(doc_ids),
        status="success"
    )

