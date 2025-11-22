"""Service for managing user's database connections."""
from sqlalchemy.orm import Session
from sqlalchemy import and_
from typing import List, Optional
from app.models.database import DatabaseConnection, User
from app.models.schemas import DatabaseConnectionResponse
from app.utils.encryption import encrypt_string, decrypt_string
from app.services.sql_db_service import test_database_connection
from fastapi import HTTPException, status


class DatabaseConnectionService:
    """Service for managing user's MySQL database connections."""
    
    def __init__(self, db: Session):
        self.db = db
    
    def create_connection(
        self,
        user_id: int,
        name: str,
        description: Optional[str],
        db_type: str,
        connection_string: str
    ) -> DatabaseConnection:
        """Create a new database connection for a user."""
        # Test the connection before saving
        try:
            test_database_connection(connection_string, db_type)
        except Exception as e:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Failed to connect to database: {str(e)}"
            )
        
        # Encrypt connection string
        encrypted = encrypt_string(connection_string)
        
        try:
            db_conn = DatabaseConnection(
                user_id=user_id,
                name=name,
                description=description,
                db_type=db_type,
                connection_string_encrypted=encrypted
            )
            self.db.add(db_conn)
            self.db.commit()
            self.db.refresh(db_conn)
            return db_conn
        except Exception:
            self.db.rollback()
            raise
    
    def get_user_connections(
        self,
        user_id: int
    ) -> List[DatabaseConnection]:
        """Get all database connections for a user."""
        return self.db.query(DatabaseConnection).filter(
            DatabaseConnection.user_id == user_id
        ).all()
    
    def get_connection(
        self,
        connection_id: int,
        user_id: int
    ) -> Optional[DatabaseConnection]:
        """Get a specific database connection (user-scoped)."""
        return self.db.query(DatabaseConnection).filter(
            and_(
                DatabaseConnection.id == connection_id,
                DatabaseConnection.user_id == user_id
            )
        ).first()
    
    def get_connection_string(
        self,
        connection_id: int,
        user_id: int
    ) -> Optional[str]:
        """Get decrypted connection string for a database connection."""
        db_conn = self.get_connection(connection_id, user_id)
        if not db_conn:
            return None
        
        try:
            return decrypt_string(db_conn.connection_string_encrypted)
        except Exception:
            return None
    
    def delete_connection(
        self,
        connection_id: int,
        user_id: int
    ) -> bool:
        """Delete a database connection."""
        db_conn = self.get_connection(connection_id, user_id)
        if not db_conn:
            return False
        
        try:
            self.db.delete(db_conn)
            self.db.commit()
            return True
        except Exception:
            self.db.rollback()
            return False


def get_database_connection_service(db: Session) -> DatabaseConnectionService:
    """Get database connection service instance."""
    return DatabaseConnectionService(db)

