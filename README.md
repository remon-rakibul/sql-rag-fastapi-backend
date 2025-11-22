# SQL-RAG Combined Agent FastAPI Backend

Production-ready FastAPI backend combining RAG (Retrieval-Augmented Generation) and SQL agent workflows with intelligent query routing, MySQL database management, and streaming chat.

## Features

- 🔐 JWT-based authentication with refresh tokens
- 🔄 Token refresh and logout functionality
- 🧠 Intelligent query routing (RAG vs SQL)
- 📄 Multi-format document ingestion (PDF, DOCX, URLs, TXT)
- 🗄️ MySQL database management (per-user connections)
- 💬 Streaming chat with unified SQL-RAG workflow
- 📜 Chat history with thread management
- 🗑️ Memory management (delete checkpoints by thread or all memory)
- 🐘 PostgreSQL with pgvector for vector storage
- 🔄 LangGraph checkpointing for conversation state
- 🐳 Docker containerization
- 🧪 Test streaming HTML interface

## Architecture

```
sql-rag-fastapi-backend/
├── app/
│   ├── api/              # API endpoints
│   ├── core/             # Configuration, security, database
│   ├── models/           # Pydantic schemas and SQLAlchemy models
│   ├── services/         # Business logic layer
│   ├── workflows/       # LangGraph workflow components
│   └── utils/            # Utility functions
├── alembic/              # Database migrations
└── tests/                # Test suite
```

## Setup

### 1. Install Dependencies

```bash
cd sql-rag-fastapi-backend
pip install -r requirements.txt
```

### 2. Configure Environment

```bash
cp env.example .env
# Edit .env with your settings
```

**Required environment variables:**
- `DATABASE_URL` - PostgreSQL connection string (e.g., `postgresql+asyncpg://user:pass@localhost/dbname`)
- `OPENAI_API_KEY` - Your OpenAI API key
- `SECRET_KEY` - JWT secret key (min 32 chars, used for both access and refresh tokens)

**Recommended environment variables:**
- `ENCRYPTION_KEY` - Fernet key for encrypting MySQL connection strings
  - Generate with: `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`

**Optional environment variables:**
- `ACCESS_TOKEN_EXPIRE_MINUTES` - Access token expiration time (default: 30 minutes)
- `REFRESH_TOKEN_EXPIRE_DAYS` - Refresh token expiration time (default: 7 days)
- `CHINOOK_DB_PATH` - Path to Chinook SQLite database (default: ./Chinook.db)
- `UPLOAD_DIR` - Directory for file uploads (default: /tmp/rag_uploads)

### 3. Initialize Database

```bash
alembic upgrade head
```

### 4. Run the Application

```bash
python run.py
# or
uvicorn app.main:app --reload
```

## Docker Setup

The easiest way to run the application:

```bash
# Create .env file
cat > .env << EOF
OPENAI_API_KEY=your-openai-api-key-here
SECRET_KEY=your-secret-key-for-jwt-tokens-min-32-chars
ENCRYPTION_KEY=your-fernet-encryption-key-here
EOF

# Start services
docker-compose up -d
```

Access the API:
- API: http://localhost:8000
- API Docs: http://localhost:8000/docs

## API Endpoints

### Authentication
- `POST /api/v1/auth/register` - Register new user
- `POST /api/v1/auth/login` - Login and get access token + refresh token
- `POST /api/v1/auth/refresh` - Refresh access token using refresh token
- `POST /api/v1/auth/logout` - Logout and revoke access token

### Documents (RAG)
- `POST /api/v1/digest` - Ingest documents (files and/or URLs)
- `POST /api/v1/digest/urls` - Ingest documents from URLs only
- `DELETE /api/v1/remove` - Remove documents
- `GET /api/v1/data` - List user's documents

### Databases (SQL)
- `POST /api/v1/databases/connect` - Add MySQL database connection
- `GET /api/v1/databases` - List user's databases (includes default Chinook)
- `DELETE /api/v1/databases/{db_id}` - Remove database connection
- `GET /api/v1/databases/{db_id}/tables` - List tables in database

### Chat
- `POST /api/v1/chat` - Stream chat response (SSE)
  - Automatically routes to RAG or SQL based on query
  - Optional `database_id` parameter for SQL queries
  - Supports multi-turn conversations with thread_id
- `GET /api/v1/history` - Get chat threads (paginated)
- `GET /api/v1/history/{thread_id}` - Get thread messages

### Memory Management
- `DELETE /api/v1/memory/{thread_id}` - Delete conversation memory for a specific thread
  - Deletes LangGraph checkpoints and thread history
  - Returns deletion counts
- `DELETE /api/v1/memory` - Delete all conversation memory for current user
  - WARNING: Destructive operation, deletes all user's checkpoints

## Usage Examples

### 1. Register and Login

```bash
# Register
curl -X POST http://localhost:8000/api/v1/auth/register \
  -H "Content-Type: application/json" \
  -d '{"email": "user@example.com", "password": "password123"}'

# Login (returns both access_token and refresh_token)
curl -X POST http://localhost:8000/api/v1/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email": "user@example.com", "password": "password123"}'

# Response:
# {
#   "access_token": "...",
#   "refresh_token": "...",
#   "token_type": "bearer"
# }
```

### 1b. Refresh Token

```bash
# Refresh access token using refresh token
curl -X POST http://localhost:8000/api/v1/auth/refresh \
  -H "Content-Type: application/json" \
  -d '{"refresh_token": "YOUR_REFRESH_TOKEN"}'

# Returns new access_token and refresh_token
```

### 1c. Logout

```bash
# Logout and revoke access token
curl -X POST http://localhost:8000/api/v1/auth/logout \
  -H "Authorization: Bearer YOUR_ACCESS_TOKEN"

### 2. Add MySQL Database

```bash
curl -X POST http://localhost:8000/api/v1/databases/connect \
  -H "Authorization: Bearer YOUR_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "name": "My Production DB",
    "description": "Production MySQL database",
    "db_type": "mysql",
    "connection_string": "mysql+pymysql://user:password@host:3306/database"
  }'
```

### 3. Chat with RAG

```bash
curl -X POST http://localhost:8000/api/v1/chat \
  -H "Authorization: Bearer YOUR_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "message": "What is reward hacking?",
    "thread_id": null
  }'
```

### 4. Chat with SQL (Default Chinook)

```bash
curl -X POST http://localhost:8000/api/v1/chat \
  -H "Authorization: Bearer YOUR_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "message": "Which genre has the longest tracks?",
    "thread_id": null
  }'
```

### 5. Chat with Custom MySQL Database

```bash
curl -X POST http://localhost:8000/api/v1/chat \
  -H "Authorization: Bearer YOUR_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "message": "How many users do we have?",
    "thread_id": null,
    "database_id": 1
  }'
```

### 6. Delete Thread Memory

```bash
# Delete memory for a specific thread
curl -X DELETE http://localhost:8000/api/v1/memory/{thread_id} \
  -H "Authorization: Bearer YOUR_TOKEN"
```

### 7. Delete All Memory

```bash
# Delete all memory for current user (WARNING: Destructive)
curl -X DELETE http://localhost:8000/api/v1/memory \
  -H "Authorization: Bearer YOUR_TOKEN"
```

## How It Works

1. **Query Routing**: The system automatically determines if a query is about:
   - **RAG**: User-uploaded documents (PDFs, URLs, etc.)
   - **SQL**: Database queries (default Chinook or user's MySQL databases)

2. **RAG Workflow**: 
   - Retrieves relevant documents from vector store
   - Grades document relevance
   - Generates answer from context

3. **SQL Workflow**:
   - Lists available tables
   - Gets schema information
   - Generates and validates SQL query
   - Executes query and returns results

4. **Database Management**:
   - Default Chinook SQLite database for demo/testing
   - Users can add their own MySQL databases
   - Connection strings are encrypted at rest
   - Per-user isolation

5. **Authentication & Security**:
   - JWT access tokens (30 min expiry) and refresh tokens (7 days expiry)
   - Token blacklisting on logout
   - Refresh token rotation for enhanced security
   - Automatic cleanup of expired blacklisted tokens

6. **Memory Management**:
   - Delete conversation checkpoints by thread_id
   - Delete all memory for a user
   - Prevents stale conversation state

## CI/CD

This project includes GitHub Actions workflows for continuous integration and deployment:

- **Lint and Format Check**: Runs Ruff, Black, and isort on every push/PR
- **Tests**: Runs test suite with PostgreSQL service
- **Security Scan**: Runs Safety and Bandit security checks
- **Docker Build**: Builds and pushes Docker image on main branch
- **Deploy**: Deploys to production (configure secrets in GitHub)

Workflows are located in `.github/workflows/ci.yml`.

### Setting up CI/CD Secrets

In GitHub repository settings, add these secrets:

- `OPENAI_API_KEY`: OpenAI API key for tests
- `DOCKERHUB_USERNAME`: Docker Hub username
- `DOCKERHUB_TOKEN`: Docker Hub access token
- `PRODUCTION_URL`: Production deployment URL (optional)
- `DEPLOY_HOST`: SSH host for deployment (optional)

## Development

```bash
# Run with auto-reload
uvicorn app.main:app --reload

# Run migrations
alembic revision --autogenerate -m "Description"
alembic upgrade head

# Run tests
pytest tests/ -v

# Run linters
ruff check app/
black --check app/
isort --check-only app/
```

## Testing

### Test Streaming Interface

A web-based test interface is available at `test_streaming.html`:

1. Open `test_streaming.html` in your browser
2. Configure API URL (default: http://localhost:8000/api/v1)
3. Register/Login with your credentials
4. Test both RAG and SQL workflows with streaming responses
5. View workflow type (RAG/SQL) and database used
6. Monitor debug console for detailed request/response logs

### Using curl

See the API endpoint examples above for curl usage. The chat endpoint uses Server-Sent Events (SSE) for streaming.

## Token Management

### Access Tokens
- Short-lived (30 minutes by default)
- Used for API authentication
- Included in `Authorization: Bearer <token>` header
- Revoked on logout

### Refresh Tokens
- Long-lived (7 days by default)
- Used to get new access tokens
- Rotated on each refresh for security
- Stored securely by client application

### Best Practices
1. Store refresh tokens securely (e.g., httpOnly cookies in production)
2. Refresh access token before it expires
3. Use logout endpoint to revoke tokens when user logs out
4. Handle token expiration gracefully in your client

## License

MIT

