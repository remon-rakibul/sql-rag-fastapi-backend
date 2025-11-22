"""Memory management endpoints for deleting LangGraph checkpoints."""
from fastapi import APIRouter, Depends, HTTPException, status, Path
from sqlalchemy.orm import Session
from app.api.dependencies import get_current_user
from app.core.database import get_db
from app.core.config import settings
from app.models.database import User, ChatThread
from app.utils.db_uri import normalize_db_uri_for_asyncpg
import psycopg

router = APIRouter(prefix="/memory", tags=["memory"])


@router.delete("/{thread_id}")
def delete_thread_memory(
    thread_id: str = Path(..., description="Thread ID to delete memory for"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Delete checkpoints for a specific thread.
    
    Deletes all LangGraph checkpoint data for the given thread_id.
    Verifies the thread belongs to the current user before deletion.
    
    Returns:
        Dict with deletion counts for checkpoints, checkpoint_writes, and checkpoint_blobs
    """
    if not thread_id or not thread_id.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="thread_id cannot be empty"
        )
    
    # Verify thread belongs to user
    thread = db.query(ChatThread).filter(
        ChatThread.thread_id == thread_id,
        ChatThread.user_id == current_user.id
    ).first()
    
    if not thread:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Thread not found or doesn't belong to you"
        )
    
    try:
        # Normalize DB URI for psycopg (synchronous connection)
        normalized_db_uri = normalize_db_uri_for_asyncpg(settings.DATABASE_URL)
        # Convert to plain postgresql:// for psycopg
        db_uri = normalized_db_uri.replace("postgresql+asyncpg://", "postgresql://")
        
        # Connect to PostgreSQL and delete checkpoint data
        deletion_counts = {
            "checkpoints": 0,
            "checkpoint_writes": 0,
            "checkpoint_blobs": 0
        }
        
        with psycopg.connect(db_uri) as conn:
            with conn.cursor() as cursor:
                # Delete from LangGraph checkpoint tables and get row counts
                cursor.execute("DELETE FROM checkpoints WHERE thread_id = %s", (thread_id,))
                deletion_counts["checkpoints"] = cursor.rowcount
                
                cursor.execute("DELETE FROM checkpoint_writes WHERE thread_id = %s", (thread_id,))
                deletion_counts["checkpoint_writes"] = cursor.rowcount
                
                cursor.execute("DELETE FROM checkpoint_blobs WHERE thread_id = %s", (thread_id,))
                deletion_counts["checkpoint_blobs"] = cursor.rowcount
                
                conn.commit()
        
        # Delete thread and messages from application database (cascade will delete messages)
        db.delete(thread)
        db.commit()
        
        return {
            "message": f"Thread memory deleted successfully for thread_id: {thread_id}",
            "thread_id": thread_id,
            "deletion_counts": deletion_counts
        }
    
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error deleting thread memory: {str(e)}"
        )


@router.delete("")
def delete_all_memory(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Delete all memory (checkpoints) for the current user.
    
    Deletes all LangGraph checkpoint data for all threads belonging to the user.
    Only deletes checkpoints for threads belonging to the user.
    All thread history in the database is also deleted.
    
    WARNING: This is a destructive operation that cannot be undone.
    
    Returns:
        Dict with summary of deleted items including thread count and deletion counts
    """
    try:
        # Normalize DB URI for psycopg (synchronous connection)
        normalized_db_uri = normalize_db_uri_for_asyncpg(settings.DATABASE_URL)
        # Convert to plain postgresql:// for psycopg
        db_uri = normalized_db_uri.replace("postgresql+asyncpg://", "postgresql://")
        
        # Get all thread_ids for this user before deletion
        user_threads = db.query(ChatThread).filter(
            ChatThread.user_id == current_user.id
        ).all()
        
        thread_ids = [thread.thread_id for thread in user_threads]
        
        deletion_counts = {
            "checkpoints": 0,
            "checkpoint_writes": 0,
            "checkpoint_blobs": 0
        }
        
        # Connect to PostgreSQL and delete checkpoint data for all user's threads
        with psycopg.connect(db_uri) as conn:
            with conn.cursor() as cursor:
                if thread_ids:
                    # Delete checkpoints for all user's threads and get row counts
                    placeholders = ",".join(["%s"] * len(thread_ids))
                    
                    cursor.execute(
                        f"DELETE FROM checkpoints WHERE thread_id IN ({placeholders})",
                        thread_ids
                    )
                    deletion_counts["checkpoints"] = cursor.rowcount
                    
                    cursor.execute(
                        f"DELETE FROM checkpoint_writes WHERE thread_id IN ({placeholders})",
                        thread_ids
                    )
                    deletion_counts["checkpoint_writes"] = cursor.rowcount
                    
                    cursor.execute(
                        f"DELETE FROM checkpoint_blobs WHERE thread_id IN ({placeholders})",
                        thread_ids
                    )
                    deletion_counts["checkpoint_blobs"] = cursor.rowcount
                
                conn.commit()
        
        # Delete all threads and messages for user from application database
        deleted_thread_count = len(thread_ids)
        for thread in user_threads:
            db.delete(thread)
        db.commit()
        
        return {
            "message": "All memory deleted successfully for user",
            "threads_deleted": deleted_thread_count,
            "deletion_counts": deletion_counts
        }
    
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error deleting memory: {str(e)}"
        )

