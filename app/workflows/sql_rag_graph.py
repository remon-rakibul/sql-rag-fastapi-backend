"""LangGraph workflow builder for combined SQL-RAG agent."""
from langgraph.graph import StateGraph, START, END, MessagesState
from langgraph.prebuilt import ToolNode, tools_condition
from langchain_classic.tools.retriever import create_retriever_tool
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from app.workflows.nodes import create_workflow_nodes
from app.core.config import settings
from app.utils.db_uri import normalize_db_uri_for_asyncpg
from langchain_community.agent_toolkits import SQLDatabaseToolkit
from langchain_community.utilities import SQLDatabase
from typing import Optional


def build_sql_rag_graph(
    retriever,
    checkpointer: PostgresSaver,
    sql_db: Optional[SQLDatabase] = None,
    retriever_tool_name: str = "retrieve_documents",
    retriever_tool_description: str = "Search and return information from ingested documents."
):
    """Build a combined SQL-RAG LangGraph workflow.
    
    Args:
        retriever: LangChain retriever instance for RAG
        checkpointer: PostgresSaver checkpointer instance
        sql_db: SQLDatabase instance (defaults to Chinook SQLite)
        retriever_tool_name: Name for the retriever tool
        retriever_tool_description: Description for the retriever tool
    
    Returns:
        Compiled LangGraph workflow with checkpointer
    """
    # Create retriever tool
    retriever_tool = create_retriever_tool(
        retriever,
        retriever_tool_name,
        retriever_tool_description,
    )
    
    # Initialize SQL database if not provided
    if sql_db is None:
        import pathlib
        import requests
        
        # Download Chinook database if needed
        url = "https://storage.googleapis.com/benchmarks-artifacts/chinook/Chinook.db"
        local_path = pathlib.Path(settings.CHINOOK_DB_PATH)
        if not local_path.exists():
            response = requests.get(url)
            if response.status_code == 200:
                local_path.write_bytes(response.content)
        
        sql_db = SQLDatabase.from_uri(f"sqlite:///{local_path}")
    
    # Initialize SQL toolkit
    from langchain.chat_models import init_chat_model
    llm = init_chat_model("gpt-4o-mini", temperature=0)
    toolkit = SQLDatabaseToolkit(db=sql_db, llm=llm)
    sql_tools_list = toolkit.get_tools()
    
    # Get specific SQL tools
    get_schema_tool = next(tool for tool in sql_tools_list if tool.name == "sql_db_schema")
    run_query_tool = next(tool for tool in sql_tools_list if tool.name == "sql_db_query")
    
    sql_tools = {
        "get_schema_tool": get_schema_tool,
        "run_query_tool": run_query_tool,
        "all_tools": sql_tools_list,
    }
    
    # Create workflow nodes
    nodes = create_workflow_nodes(retriever_tool, sql_tools)
    
    # Build workflow graph
    workflow = StateGraph(MessagesState)
    
    # Add RAG nodes
    workflow.add_node("generate_query_or_respond", nodes["generate_query_or_respond"])
    workflow.add_node("retrieve", ToolNode([retriever_tool]))
    workflow.add_node("rewrite_question", nodes["rewrite_question"])
    workflow.add_node("generate_answer", nodes["generate_answer"])
    
    # Add SQL nodes
    workflow.add_node("list_tables", nodes["list_tables"])
    workflow.add_node("call_get_schema", nodes["call_get_schema"])
    workflow.add_node("get_schema", ToolNode([get_schema_tool], name="get_schema"))
    workflow.add_node("generate_query", lambda state: nodes["generate_query"](state, sql_db))
    workflow.add_node("check_query", lambda state: nodes["check_query"](state, sql_db))
    workflow.add_node("run_query", ToolNode([run_query_tool], name="run_query"))
    
    # Start with router - route directly from START using conditional edge
    workflow.add_conditional_edges(
        START,
        nodes["route_query"],
    )
    
    # RAG workflow edges
    workflow.add_conditional_edges(
        "generate_query_or_respond",
        tools_condition,
        {
            "tools": "retrieve",
            END: END,
        },
    )
    workflow.add_conditional_edges(
        "retrieve",
        nodes["grade_documents"],
    )
    workflow.add_edge("generate_answer", END)
    workflow.add_edge("rewrite_question", "generate_query_or_respond")
    
    # SQL workflow edges
    workflow.add_edge("list_tables", "call_get_schema")
    workflow.add_edge("call_get_schema", "get_schema")
    workflow.add_edge("get_schema", "generate_query")
    workflow.add_conditional_edges(
        "generate_query",
        nodes["should_continue"],
        {
            "__end__": END,
            "check_query": "check_query"
        }
    )
    workflow.add_edge("check_query", "run_query")
    workflow.add_edge("run_query", "generate_query")
    
    # Compile workflow WITH checkpointer
    graph = workflow.compile(checkpointer=checkpointer)
    
    return graph


async def get_checkpointer():
    """Get AsyncPostgresSaver checkpointer instance for true async support.
    
    Returns an AsyncPostgresSaver that works with astream_events for token-level streaming.
    
    Returns:
        AsyncPostgresSaver checkpointer instance
    """
    from psycopg_pool import AsyncConnectionPool
    
    # Normalize DB URI for AsyncPostgresSaver
    normalized_db_uri = normalize_db_uri_for_asyncpg(settings.DATABASE_URL)
    
    # Convert to plain postgresql:// for psycopg (AsyncPostgresSaver uses psycopg3)
    # Remove asyncpg-specific prefix if present
    db_uri = normalized_db_uri.replace("postgresql+asyncpg://", "postgresql://")
    
    # Create async connection pool
    pool = AsyncConnectionPool(db_uri, max_size=10, min_size=1)
    
    # Create AsyncPostgresSaver with the pool
    checkpointer = AsyncPostgresSaver(pool)
    
    return checkpointer

