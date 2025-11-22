"""LangGraph workflow node functions for SQL-RAG combined workflow."""
from langgraph.graph import MessagesState
from langchain.chat_models import init_chat_model
from langchain_classic.tools.retriever import create_retriever_tool
from langchain.messages import AIMessage, HumanMessage
from pydantic import BaseModel, Field
from typing import Literal
import os
import json
from app.core.config import settings

# Ensure OPENAI_API_KEY is set in environment
if not os.environ.get("OPENAI_API_KEY"):
    os.environ["OPENAI_API_KEY"] = settings.OPENAI_API_KEY

# Load prompts from JSON
PROMPTS_FILE = os.path.join(os.path.dirname(__file__), "prompts.json")
with open(PROMPTS_FILE, 'r') as f:
    PROMPTS = json.load(f)


class RouteQuery(BaseModel):
    """Route a user query to the appropriate workflow."""
    datasource: Literal["rag", "sql"] = Field(
        description="Choose 'rag' for questions about uploaded documents. Choose 'sql' for questions about databases."
    )


class GradeDocuments(BaseModel):
    """Grade documents using a binary score for relevance check."""
    binary_score: str = Field(
        description="Relevance score: 'yes' if relevant, or 'no' if not relevant"
    )


def create_workflow_nodes(retriever_tool, sql_tools, llm_model: str = "gpt-4o-mini"):
    """Create workflow node functions for SQL-RAG combined workflow.
    
    Args:
        retriever_tool: The retriever tool instance for RAG
        sql_tools: List of SQL tools (get_schema_tool, run_query_tool)
        llm_model: Model name to use
    """
    # Initialize models
    # Enable streaming for response models to support token-by-token streaming
    llm = init_chat_model(llm_model, temperature=0, streaming=True)
    response_model = init_chat_model(llm_model, temperature=0, streaming=True)
    grader_model = init_chat_model(llm_model, temperature=0)  # Grader doesn't need streaming
    
    get_schema_tool = sql_tools["get_schema_tool"]
    run_query_tool = sql_tools["run_query_tool"]
    
    def route_query(state: MessagesState) -> Literal["generate_query_or_respond", "list_tables"]:
        """Route the query to either RAG or SQL workflow."""
        messages = state["messages"]
        
        # Get the LATEST user message, not the first one
        # In multi-turn conversations, we need the current question
        question = ""
        for msg in reversed(messages):
            # Check if it's a HumanMessage (user message)
            if isinstance(msg, HumanMessage):
                question = msg.content
                break
            # Check by type attribute
            elif hasattr(msg, "type") and msg.type == "human":
                question = msg.content if hasattr(msg, "content") else str(msg)
                break
            # Check by role attribute (dict-style messages)
            elif hasattr(msg, "role") and getattr(msg, "role", None) == "user":
                question = msg.content if hasattr(msg, "content") else str(msg)
                break
            # Fallback for dict-style
            elif isinstance(msg, dict) and msg.get("role") == "user":
                question = msg.get("content", "")
                break
        
        # If no user message found, try first message as fallback
        if not question and messages:
            first_msg = messages[0]
            if isinstance(first_msg, HumanMessage):
                question = first_msg.content
            elif hasattr(first_msg, "content"):
                question = first_msg.content
            else:
                question = str(first_msg)
        
        # Enhanced router prompt with clear SQL indicators
        router_prompt = f"""You are an expert router that decides whether a user question should be answered using:
1. RAG (Retrieval-Augmented Generation): Questions about user-uploaded documents (PDFs, Word docs, web pages, personal information, documents)
2. SQL Database: Questions about structured database data (tables, records, queries, aggregations, statistics, music database, genres, albums, tracks, customers, invoices, sales data)

CRITICAL ROUTING RULES:
- Route to SQL if the question contains ANY of these indicators:
  * Words like: "database", "table", "genre", "album", "track", "customer", "invoice", "sales", "average", "longest", "most", "count", "how many", "which", "what is the", "list", "show", "query", "SQL"
  * Questions about data analysis: "which has", "what has the most", "average length", "total", "maximum", "minimum"
  * Questions about database structure: "tables", "schema", "columns"
  
- Route to RAG if the question is about:
  * Personal information from documents
  * Document content, concepts, explanations
  * Topics that require retrieving from uploaded documents
  * Questions NOT related to structured database queries

Current User Question: {question}

IMPORTANT: Only look at the CURRENT question. Ignore previous conversation context when routing.
Route based solely on what the user is asking RIGHT NOW."""

        structured_llm = llm.with_structured_output(RouteQuery)
        result = structured_llm.invoke([{"role": "user", "content": router_prompt}])
        
        if result.datasource == "rag":
            return "generate_query_or_respond"
        else:
            return "list_tables"
    
    def generate_query_or_respond(state: MessagesState):
        """Call the model to generate a response or retrieve documents."""
        response = response_model.bind_tools([retriever_tool]).invoke(state["messages"])
        return {"messages": [response]}
    
    def grade_documents(state: MessagesState) -> Literal["generate_answer", "rewrite_question"]:
        """Determine whether the retrieved documents are relevant to the question."""
        messages = state["messages"]
        question = messages[0].content if messages else ""
        context = messages[-1].content if messages else ""
        
        prompt = PROMPTS["grade"]["system"].format(question=question, context=context)
        response = grader_model.with_structured_output(GradeDocuments).invoke(
            [{"role": "user", "content": prompt}]
        )
        
        if response.binary_score == "yes":
            return "generate_answer"
        else:
            return "rewrite_question"
    
    def rewrite_question(state: MessagesState):
        """Rewrite the original user question and reset the conversation."""
        messages = state["messages"]
        question = messages[0].content if messages else ""
        
        prompt = PROMPTS["rewrite"]["system"].format(question=question)
        response = response_model.invoke([{"role": "user", "content": prompt}])
        
        # Clear message history and start fresh with rewritten question
        return {"messages": [HumanMessage(content=response.content)]}
    
    def generate_answer(state: MessagesState):
        """Generate an answer from retrieved context."""
        messages = state["messages"]
        question = messages[0].content if messages else ""
        context = messages[-1].content if messages else ""
        
        prompt = PROMPTS["generate_rag"]["system"].format(question=question, context=context)
        response = response_model.invoke([{"role": "user", "content": prompt}])
        return {"messages": [response]}
    
    # SQL workflow nodes
    def list_tables(state: MessagesState):
        """List all available tables in the database."""
        from langgraph.prebuilt import ToolNode
        
        tool_call = {
            "name": "sql_db_list_tables",
            "args": {},
            "id": "list_tables_call",
            "type": "tool_call",
        }
        tool_call_message = AIMessage(content="", tool_calls=[tool_call])
        
        list_tables_tool = next(tool for tool in sql_tools["all_tools"] if tool.name == "sql_db_list_tables")
        tool_message = list_tables_tool.invoke(tool_call)
        response = AIMessage(f"Available tables: {tool_message.content}")
        
        return {"messages": [tool_call_message, tool_message, response]}
    
    def call_get_schema(state: MessagesState):
        """Force the model to call the get_schema tool."""
        llm_with_tools = llm.bind_tools([get_schema_tool], tool_choice="any")
        response = llm_with_tools.invoke(state["messages"])
        return {"messages": [response]}
    
    def generate_query(state: MessagesState, sql_db):
        """Generate a SQL query."""
        dialect = sql_db.dialect
        system_prompt = PROMPTS["generate_sql"]["system"].format(dialect=dialect, top_k=5)
        system_message = {"role": "system", "content": system_prompt}
        
        llm_with_tools = llm.bind_tools([run_query_tool])
        response = llm_with_tools.invoke([system_message] + state["messages"])
        return {"messages": [response]}
    
    def check_query(state: MessagesState, sql_db):
        """Check the SQL query for common mistakes."""
        dialect = sql_db.dialect
        system_prompt = PROMPTS["check_sql"]["system"].format(dialect=dialect)
        system_message = {"role": "system", "content": system_prompt}
        
        tool_call = state["messages"][-1].tool_calls[0]
        user_message = {"role": "user", "content": tool_call["args"]["query"]}
        llm_with_tools = llm.bind_tools([run_query_tool], tool_choice="any")
        response = llm_with_tools.invoke([system_message, user_message])
        response.id = state["messages"][-1].id
        
        return {"messages": [response]}
    
    def should_continue(state: MessagesState) -> Literal["__end__", "check_query"]:
        """Decide whether to continue with query checking or end."""
        from langgraph.graph import END
        messages = state["messages"]
        last_message = messages[-1] if messages else None
        if not last_message or not hasattr(last_message, 'tool_calls') or not last_message.tool_calls:
            return "__end__"
        else:
            return "check_query"
    
    return {
        "route_query": route_query,
        "generate_query_or_respond": generate_query_or_respond,
        "grade_documents": grade_documents,
        "rewrite_question": rewrite_question,
        "generate_answer": generate_answer,
        "list_tables": list_tables,
        "call_get_schema": call_get_schema,
        "generate_query": generate_query,
        "check_query": check_query,
        "should_continue": should_continue,
    }

