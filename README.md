# BankChatbot

BankChatbot is a simple banking assistant built with FastAPI, React, PostgreSQL, and a small intent-classification model.

## What It Can Do

- Register and log in users
- Check account balance
- Send money to another user
- Show recent transactions
- Create support tickets
- Store and answer bank policy questions

## How It Works

1. The frontend sends a message to the backend.
2. The backend classifies the message intent.
3. Based on the intent, it either:
   - runs a banking action
   - creates a support ticket
   - looks up bank policies and answers the question

## Important Note

The current policy Q&A flow is not a vector RAG pipeline.

Right now:

- policies are stored in PostgreSQL
- the backend finds matching policies using keyword and token scoring
- Ollama is only used to rewrite the retrieved policy text into a cleaner answer
- if Ollama is unavailable, the matched policy text is returned directly

## Project Structure

```text
bankchatbot/
|-- backend/
|   |-- main.py
|   |-- database.py
|   |-- models.py
|   |-- schemas.py
|   |-- auth.py
|   |-- dependencies.py
|   |-- routers/
|   |   |-- chat.py
|   |   |-- users.py
|   |   |-- transactions.py
|   |   `-- tickets.py
|   `-- services/
|       |-- banking_service.py
|       |-- chatbot_service.py
|       |-- intent_classifier.py
|       `-- rag_service.py
|-- frontend/
`-- ml/
    |-- bank_intent_dataset.csv
    |-- bank_intent_model.pkl
    `-- train_model.py
```

## Environment Variables

Store your local database password in `backend/local_secrets.py`:

```python
DATABASE_PASSWORD = "your-password"
```

That file is gitignored. A template is included at `backend/local_secrets.py.example`.

If you want to override the full backend config, create `backend/.env` and add:

```env
DATABASE_URL=postgresql+psycopg2://postgres:your-password@localhost:5432/bankchatbot
SECRET_KEY=change-me
ACCESS_TOKEN_EXPIRE_MINUTES=60
OLLAMA_MODEL=llama3
```

If you need a frontend override, create `frontend/.env` and add:

```env
REACT_APP_API_URL=http://localhost:8000
```

## Run PostgreSQL

Option 1: install PostgreSQL locally and create a database named `bankchatbot`.

Option 2: run Docker:

```powershell
docker run --name bankchatbot-postgres -e POSTGRES_PASSWORD=postgres -e POSTGRES_DB=bankchatbot -p 5432:5432 -d postgres:16
```

## Run The Backend

```powershell
cd bankchatbot\backend
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
python -c "import nltk; [nltk.download(p, quiet=True) for p in ['stopwords','wordnet','punkt','punkt_tab']]"
uvicorn main:app --reload --host 0.0.0.0 --port 8000
```

Backend docs:

- `http://localhost:8000/docs`

## Train The Intent Model

```powershell
cd bankchatbot
python ml\train_model.py
```

The backend loads `ml/bank_intent_model.pkl` on startup and retrains if needed.

## Run The Frontend

```powershell
cd bankchatbot\frontend
npm install
npm start
```

The frontend uses `http://localhost:8000` by default.

If needed, set:

- `REACT_APP_API_URL`

## Main API Endpoints

- `POST /auth/register`
- `POST /auth/login`
- `GET /users/me`
- `POST /chat`
- `GET /policies`
- `POST /policies`
- `PUT /policies/{sn}`
- `DELETE /policies/{sn}`

## Example Payloads

Register:

```json
{
  "user_name": "john_doe",
  "first_name": "John",
  "last_name": "Doe",
  "phone": "9800000000",
  "email": "john@example.com",
  "password": "secret123"
}
```

Login:

```json
{
  "user_name": "john_doe",
  "password": "secret123"
}
```

Chat:

```json
{
  "message": "Send 200 rupees to Ram"
}
```

Create policy:

```json
{
  "policy_type": "atm_policy",
  "policy_topic": "withdrawal_limit",
  "policy_description": "The daily ATM withdrawal limit is NPR 50,000 per day."
}
```

## Notes

- Database tables are created automatically on startup
- Every chat interaction is stored in `Chatbot_logs`
- No demo account is preloaded by default
- Policy Q&A only works for policies stored in the database
