"""Service for managing SQL database connections and operations."""
from langchain_community.utilities import SQLDatabase
from langchain_community.agent_toolkits import SQLDatabaseToolkit
from typing import Optional
from app.core.config import settings
import pathlib
import requests


def get_chinook_database() -> SQLDatabase:
    """Get the default Chinook SQLite database."""
    # Download Chinook database if needed
    url = "https://storage.googleapis.com/benchmarks-artifacts/chinook/Chinook.db"
    local_path = pathlib.Path(settings.CHINOOK_DB_PATH)
    
    if not local_path.exists():
        response = requests.get(url)
        if response.status_code == 200:
            local_path.write_bytes(response.content)
    
    return SQLDatabase.from_uri(f"sqlite:///{local_path}")


def get_mysql_database(connection_string: str) -> SQLDatabase:
    """Get a MySQL database from connection string."""
    # Convert MySQL connection string to SQLAlchemy URI format if needed
    # Expected format: mysql+pymysql://user:password@host:port/database
    if not connection_string.startswith("mysql"):
        # Try to construct from components
        raise ValueError("MySQL connection string must start with 'mysql+pymysql://'")
    
    return SQLDatabase.from_uri(connection_string)


def get_database_from_connection_string(connection_string: str, db_type: str) -> SQLDatabase:
    """Get a database instance from connection string and type."""
    if db_type == "mysql":
        return get_mysql_database(connection_string)
    elif db_type == "sqlite":
        return SQLDatabase.from_uri(connection_string)
    else:
        raise ValueError(f"Unsupported database type: {db_type}")


def test_database_connection(connection_string: str, db_type: str) -> bool:
    """Test if a database connection is valid."""
    try:
        db = get_database_from_connection_string(connection_string, db_type)
        # Try to get table names as a test
        db.get_usable_table_names()
        return True
    except Exception as e:
        raise ValueError(f"Database connection test failed: {str(e)}")


def get_database_tables(connection_string: str, db_type: str) -> list[str]:
    """Get list of tables from a database."""
    db = get_database_from_connection_string(connection_string, db_type)
    return db.get_usable_table_names()

