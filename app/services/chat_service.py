"""Chat service for unified SQL-RAG workflow orchestration."""
from typing import AsyncGenerator, Optional
import uuid
from langchain_core.messages import convert_to_messages
from app.services.vector_store_service import get_vector_store_service
from app.services.sql_db_service import get_chinook_database, get_database_from_connection_string
from app.services.database_connection_service import get_database_connection_service
from app.workflows.sql_rag_graph import build_sql_rag_graph, get_checkpointer
from app.core.config import settings
from sqlalchemy.orm import Session


class ChatService:
    """Service for managing chat interactions with combined SQL-RAG workflow."""
    
    def __init__(self):
        self.vector_store_service = get_vector_store_service()
    
    def get_graph_for_user(
        self,
        user_id: Optional[int] = None,
        database_id: Optional[int] = None,
        db_session: Optional[Session] = None,
        checkpointer=None
    ):
        """Get a SQL-RAG graph configured for a specific user.
        
        Args:
            user_id: User ID for scoping retriever (filters documents by user)
            database_id: Database connection ID (None = use default Chinook)
            db_session: Database session for fetching connection details
            checkpointer: PostgresSaver checkpointer instance (required)
        
        Returns:
            Compiled LangGraph workflow with user-isolated retrieval and selected database
        """
        # Get user-scoped retriever for RAG
        retriever = self.vector_store_service.get_retriever(
            user_id=user_id,
            search_type="similarity",
            search_kwargs={"k": 5}
        )
        
        # Get SQL database
        if database_id is None:
            # Use default Chinook database
            sql_db = get_chinook_database()
        else:
            # Get user's custom database connection
            if db_session is None:
                raise ValueError("db_session required when using custom database")
            
            db_conn_service = get_database_connection_service(db_session)
            connection_string = db_conn_service.get_connection_string(database_id, user_id)
            
            if not connection_string:
                raise ValueError(f"Database connection {database_id} not found or access denied")
            
            db_conn = db_conn_service.get_connection(database_id, user_id)
            sql_db = get_database_from_connection_string(connection_string, db_conn.db_type)
        
        # Build graph with user's retriever, selected database, and checkpointer
        graph = build_sql_rag_graph(
            retriever=retriever,
            checkpointer=checkpointer,
            sql_db=sql_db,
            retriever_tool_name="retrieve_documents",
            retriever_tool_description="Search and return information from your ingested documents."
        )
        
        return graph
    
    async def stream_chat(
        self,
        message: str,
        user_id: Optional[int] = None,
        thread_id: Optional[str] = None,
        database_id: Optional[int] = None,
        db_session: Optional[Session] = None
    ) -> AsyncGenerator[dict, None]:
        """Stream chat response from combined SQL-RAG workflow.
        
        Yields:
            Dict with keys: type ('token', 'done', 'error', 'metadata'), content, thread_id, workflow, database
        """
        try:
            if thread_id is None:
                thread_id = str(uuid.uuid4())
            
            # Get AsyncPostgresSaver for true async streaming support with astream_events
            from app.workflows.sql_rag_graph import get_checkpointer
            
            # Prepare input
            input_messages = convert_to_messages([{"role": "user", "content": message}])
            
            config = {
                "configurable": {"thread_id": thread_id},
                "recursion_limit": 50
            }
            
            # Determine which workflow was used and database name
            workflow_type = None
            database_name = None
            
            if database_id is None:
                database_name = "Chinook (default)"
            else:
                if db_session:
                    db_conn_service = get_database_connection_service(db_session)
                    db_conn = db_conn_service.get_connection(database_id, user_id)
                    if db_conn:
                        database_name = db_conn.name
            
            full_content = ""
            
            # Get AsyncPostgresSaver checkpointer
            checkpointer = await get_checkpointer()
            
            try:
                # Build graph with user's settings
                graph = self.get_graph_for_user(
                    user_id=user_id,
                    database_id=database_id,
                    db_session=db_session,
                    checkpointer=checkpointer
                )
                
                # Use astream_events for TRUE token-by-token streaming
                # This works with AsyncPostgresSaver and provides better access to LLM responses
                full_content = ""
                
                # Buffer for direct responses from generate_query_or_respond (RAG path)
                direct_response_buffer = []
                will_retrieve = False
                
                async for event in graph.astream_events(
                    {"messages": input_messages},
                    config=config,
                    version="v1"  # Use v1 for compatibility with AsyncPostgresSaver
                ):
                    metadata = event.get("metadata", {})
                    node_name = metadata.get("langgraph_node", "")
                    
                    # Detect workflow from node name
                    if node_name in ["generate_query_or_respond", "retrieve", "grade_documents", "rewrite_question", "generate_answer"]:
                        workflow_type = "rag"
                    elif node_name in ["list_tables", "call_get_schema", "get_schema", "generate_query", "check_query", "run_query"]:
                        workflow_type = "sql"
                    
                    # Detect if retrieval will happen (before tokens are streamed)
                    if event["event"] == "on_chain_start" and node_name == "retrieve":
                        will_retrieve = True
                        # Clear buffer since we're going retrieval path
                        direct_response_buffer = []
                    
                    # Listen for LLM token streaming events
                    if event["event"] == "on_chat_model_stream":
                        chunk = event["data"].get("chunk")
                        if chunk and hasattr(chunk, "content") and chunk.content:
                            content = chunk.content
                            
                            # Stream from generate_answer (RAG path after retrieval)
                            if node_name == "generate_answer":
                                full_content += content
                                yield {
                                    "type": "token",
                                    "content": content,
                                    "thread_id": thread_id,
                                    "workflow": workflow_type,
                                    "database": database_name
                                }
                            
                            # Stream from generate_query (SQL path)
                            elif node_name == "generate_query":
                                full_content += content
                                yield {
                                    "type": "token",
                                    "content": content,
                                    "thread_id": thread_id,
                                    "workflow": workflow_type,
                                    "database": database_name
                                }
                            
                            # Buffer tokens from generate_query_or_respond (RAG direct response)
                            # We'll stream them only if retrieval doesn't happen
                            elif node_name == "generate_query_or_respond":
                                direct_response_buffer.append(content)
                    
                    # When generate_query_or_respond ends, check if we should stream buffered content
                    if event["event"] == "on_chain_end" and node_name == "generate_query_or_respond":
                        # If we didn't go to retrieve and have buffered content, stream it
                        if not will_retrieve and direct_response_buffer:
                            buffered_content = "".join(direct_response_buffer)
                            full_content += buffered_content
                            yield {
                                "type": "token",
                                "content": buffered_content,
                                "thread_id": thread_id,
                                "workflow": workflow_type,
                                "database": database_name
                            }
                            direct_response_buffer = []
                        
                        # Reset flag for next iteration (if generate_query_or_respond is called again)
                        will_retrieve = False
                
                # Final check: Stream any remaining buffered direct response
                # (in case workflow ended without going through generate_answer)
                if direct_response_buffer and not will_retrieve:
                    buffered_content = "".join(direct_response_buffer)
                    full_content += buffered_content
                    yield {
                        "type": "token",
                        "content": buffered_content,
                        "thread_id": thread_id,
                        "workflow": workflow_type,
                        "database": database_name
                    }
                
                # Yield completion
                yield {
                    "type": "done",
                    "content": full_content,
                    "thread_id": thread_id,
                    "workflow": workflow_type or "unknown",
                    "database": database_name
                }
            finally:
                # AsyncPostgresSaver doesn't need explicit cleanup
                pass
            
        except Exception as e:
            yield {
                "type": "error",
                "content": f"Error: {str(e)}",
                "thread_id": thread_id,
                "workflow": None,
                "database": None
            }


# Singleton instance
_chat_service: Optional[ChatService] = None


def get_chat_service() -> ChatService:
    """Get chat service singleton."""
    global _chat_service
    if _chat_service is None:
        _chat_service = ChatService()
    return _chat_service

