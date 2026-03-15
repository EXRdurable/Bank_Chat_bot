# BankChatbot

## System Information

BankChatbot is a banking assistant built with:

- FastAPI for the backend API
- React for the frontend client
- PostgreSQL for user, transaction, ticket, policy, and chat log storage
- A local intent-classification service for routing banking requests
- Ollama as an optional response rewriter for policy answers

The system supports user authentication, balance checks, money transfers, transaction history, support ticket creation, and bank policy question answering.

## How It Works

1. A user signs in and sends a message from the frontend.
2. The backend authenticates the request and passes the message to the chat service.
3. The intent classifier identifies the banking intent from the message.
4. Based on the detected intent, the backend:
   - returns account information
   - prepares and confirms money transfers
   - shows recent transaction history
   - creates support tickets
   - retrieves matching bank policies from the database
5. For policy questions, the system searches stored policies and can optionally use Ollama to rewrite the result into a cleaner answer.
6. Chat interactions and related banking actions are stored in the database.

## API Endpoints

### System

- `GET /health` - health check endpoint

### Authentication

- `POST /auth/register` - create a new user account
- `POST /auth/login` - authenticate a user and return a bearer token

### Users

- `GET /users/me` - return the currently signed-in user's profile
- `GET /users/{user_id}` - return a specific user profile for the authenticated user

### Chat

- `POST /chat` - send a banking message and receive the chatbot response

### Policies

- `POST /policies` - create a new bank policy
- `GET /policies` - list stored bank policies
- `GET /policies/{sn}` - get one policy by ID
- `PUT /policies/{sn}` - update a policy
- `DELETE /policies/{sn}` - delete a policy

## Notes

- `POST /auth/register`, `POST /auth/login`, and `GET /health` are public endpoints.
- The remaining endpoints require authentication with a bearer token.
- The chat flow includes confirmation before sending money or creating some support tickets.
