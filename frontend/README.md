# Frontend Handoff

This frontend is configured to call the backend API.

## Run Frontend

1. In `frontend`, install packages with `npm install`.
2. Copy `.env.example` to `.env`.
3. Keep `REACT_APP_API_MODE=remote`.
4. Keep `REACT_APP_API_URL=http://localhost:8000` unless your backend runs elsewhere.
5. Run `npm start`.

## Backend Connection

The UI expects these client methods:

- `authAPI.login(username, password)`
- `authAPI.register(formData)`
- `authAPI.me()`
- `chatAPI.getUser()`
- `chatAPI.sendMessage(message)`
- `settingsAPI.changePassword({ current_password, new_password })`
- `settingsAPI.changePin({ current_pin, new_pin })`

For chat replies, the page currently expects:

```json
{
  "response": "Text shown in chat",
  "intent": "check_balance",
  "data": {}
}
```
