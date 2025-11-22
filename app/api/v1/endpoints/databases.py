"""Database connection management endpoints."""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from app.api.dependencies import get_current_user
from app.core.database import get_db
from app.models.database import User
from app.models.schemas import (
    DatabaseConnectionCreate,
    DatabaseConnectionResponse,
    DatabaseConnectionsListResponse,
    DatabaseTablesResponse
)
from app.services.database_connection_service import get_database_connection_service
from app.services.sql_db_service import get_chinook_database, get_database_tables

router = APIRouter(prefix="/databases", tags=["databases"])


@router.post("/connect", response_model=DatabaseConnectionResponse, status_code=status.HTTP_201_CREATED)
def connect_database(
    db_conn_data: DatabaseConnectionCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Add a new MySQL database connection for the user."""
    db_conn_service = get_database_connection_service(db)
    
    try:
        db_conn = db_conn_service.create_connection(
            user_id=current_user.id,
            name=db_conn_data.name,
            description=db_conn_data.description,
            db_type=db_conn_data.db_type,
            connection_string=db_conn_data.connection_string
        )
        
        return DatabaseConnectionResponse(
            id=db_conn.id,
            name=db_conn.name,
            description=db_conn.description,
            db_type=db_conn.db_type,
            created_at=db_conn.created_at,
            updated_at=db_conn.updated_at
        )
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to create database connection: {str(e)}"
        )


@router.get("", response_model=DatabaseConnectionsListResponse)
def list_databases(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """List all database connections for the user (includes default Chinook)."""
    db_conn_service = get_database_connection_service(db)
    
    # Get user's custom connections
    user_connections = db_conn_service.get_user_connections(current_user.id)
    
    # Build response list
    databases = []
    
    # Add default Chinook database
    from datetime import datetime, timezone
    default_time = datetime.now(timezone.utc)
    databases.append(DatabaseConnectionResponse(
        id=0,  # Special ID for default
        name="Chinook (Default)",
        description="Default SQLite database with music store data",
        db_type="sqlite",
        created_at=default_time,
        updated_at=default_time
    ))
    
    # Add user's custom connections
    for conn in user_connections:
        databases.append(DatabaseConnectionResponse(
            id=conn.id,
            name=conn.name,
            description=conn.description,
            db_type=conn.db_type,
            created_at=conn.created_at,
            updated_at=conn.updated_at
        ))
    
    return DatabaseConnectionsListResponse(
        databases=databases,
        total=len(databases)
    )


@router.delete("/{database_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_database(
    database_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Delete a user's database connection (cannot delete default Chinook)."""
    if database_id == 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot delete default Chinook database"
        )
    
    db_conn_service = get_database_connection_service(db)
    
    success = db_conn_service.delete_connection(database_id, current_user.id)
    if not success:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Database connection not found"
        )


@router.get("/{database_id}/tables", response_model=DatabaseTablesResponse)
def get_database_tables_endpoint(
    database_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get list of tables in a specific database."""
    db_conn_service = get_database_connection_service(db)
    
    if database_id == 0:
        # Default Chinook database
        sql_db = get_chinook_database()
        tables = sql_db.get_usable_table_names()
        return DatabaseTablesResponse(
            database_id=0,
            database_name="Chinook (Default)",
            tables=tables
        )
    else:
        # User's custom database
        db_conn = db_conn_service.get_connection(database_id, current_user.id)
        if not db_conn:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Database connection not found"
            )
        
        connection_string = db_conn_service.get_connection_string(database_id, current_user.id)
        if not connection_string:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Failed to retrieve database connection"
            )
        
        try:
            tables = get_database_tables(connection_string, db_conn.db_type)
            return DatabaseTablesResponse(
                database_id=database_id,
                database_name=db_conn.name,
                tables=tables
            )
        except Exception as e:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Failed to get tables: {str(e)}"
            )

