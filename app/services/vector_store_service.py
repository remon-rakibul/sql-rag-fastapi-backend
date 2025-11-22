"""Vector store service for PGVector operations."""
from langchain_postgres import PGEngine, PGVectorStore
from langchain_openai import OpenAIEmbeddings
from langchain_core.vectorstores import VectorStoreRetriever
from langchain_core.callbacks import CallbackManagerForRetrieverRun
from langchain_core.documents import Document
from typing import List, Optional
import os
from app.core.config import settings
from app.utils.db_uri import normalize_db_uri_for_asyncpg


class UserFilteredRetriever(VectorStoreRetriever):
    """Custom retriever that post-filters results by user_id."""
    
    user_id: Optional[str] = None
    fetch_k_multiplier: int = 3
    
    def _get_relevant_documents(
        self, query: str, *, run_manager: CallbackManagerForRetrieverRun
    ) -> List[Document]:
        """Get documents relevant to a query, filtered by user_id."""
        k = self.search_kwargs.get('k', 5)
        
        if self.user_id is None:
            docs = self.vectorstore.similarity_search(query, k=k)
        else:
            fetch_k = k * self.fetch_k_multiplier
            search_kwargs_no_filter = {k_: v for k_, v in self.search_kwargs.items() if k_ != 'filter'}
            search_kwargs_no_filter['k'] = fetch_k
            
            docs = self.vectorstore.similarity_search(query, **search_kwargs_no_filter)
            filtered_docs = [
                doc for doc in docs
                if doc.metadata.get('user_id') == self.user_id
            ]
            docs = filtered_docs[:k]
        
        return docs


class VectorStoreService:
    """Service for managing PGVector operations."""
    
    def __init__(self):
        self._engine: Optional[PGEngine] = None
        self._vector_store: Optional[PGVectorStore] = None
        self._initialized = False
    
    def _ensure_initialized(self):
        """Ensure vector store is initialized."""
        if not self._initialized:
            normalized_db_uri = normalize_db_uri_for_asyncpg(settings.DATABASE_URL)
            self._engine = PGEngine.from_connection_string(url=normalized_db_uri)
            
            try:
                self._engine.init_vectorstore_table(
                    table_name=settings.VECTOR_STORE_TABLE_NAME,
                    vector_size=settings.VECTOR_SIZE
                )
            except Exception:
                pass  # Table already exists
            
            if not os.environ.get("OPENAI_API_KEY"):
                os.environ["OPENAI_API_KEY"] = settings.OPENAI_API_KEY
            
            self._vector_store = PGVectorStore.create_sync(
                engine=self._engine,
                table_name=settings.VECTOR_STORE_TABLE_NAME,
                embedding_service=OpenAIEmbeddings()
            )
            self._initialized = True
    
    def get_vector_store(self) -> PGVectorStore:
        """Get vector store instance."""
        self._ensure_initialized()
        return self._vector_store
    
    def get_retriever(
        self,
        user_id: Optional[int] = None,
        search_type: str = "similarity",
        search_kwargs: Optional[dict] = None
    ) -> VectorStoreRetriever:
        """Get retriever with optional user filtering."""
        self._ensure_initialized()
        
        if search_kwargs is None:
            search_kwargs = {"k": 5}
        
        if user_id is not None:
            retriever = UserFilteredRetriever(
                vectorstore=self._vector_store,
                search_type=search_type,
                search_kwargs=search_kwargs
            )
            retriever.user_id = str(user_id)
        else:
            retriever = self._vector_store.as_retriever(
                search_type=search_type,
                search_kwargs=search_kwargs
            )
        
        return retriever
    
    def add_documents(
        self,
        documents: List[Document],
        user_id: Optional[int] = None
    ) -> List[str]:
        """Add documents to vector store with user_id metadata."""
        self._ensure_initialized()
        
        # Add user_id to metadata if provided
        if user_id is not None:
            for doc in documents:
                if doc.metadata is None:
                    doc.metadata = {}
                doc.metadata['user_id'] = str(user_id)
        
        document_ids = self._vector_store.add_documents(documents=documents)
        return document_ids
    
    def delete_documents(self, document_ids: List[str]):
        """Delete documents from vector store."""
        self._ensure_initialized()
        self._vector_store.delete(ids=document_ids)


# Singleton instance
_vector_store_service: Optional[VectorStoreService] = None


def get_vector_store_service() -> VectorStoreService:
    """Get vector store service singleton."""
    global _vector_store_service
    if _vector_store_service is None:
        _vector_store_service = VectorStoreService()
    return _vector_store_service

