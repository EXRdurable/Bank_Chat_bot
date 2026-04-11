from fastapi import Depends, FastAPI, HTTPException, Query, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse

from app.core.security import decode_access_token
from app.dependencies import get_admin_user, get_current_user
from app.schemas import (
    AdminUserUpdate,
    ChangePasswordRequest,
    ChangePinRequest,
    ChatRequest,
    LoginRequest,
    PolicyCreate,
    PolicyUpdate,
    RegisterRequest,
    TicketCreate,
    TicketUpdate,
)
from app.services.admin_policy_service import AdminPolicyService
from app.services.admin_ticket_service import AdminTicketService
from app.services.admin_user_service import AdminUserService
from app.services.auth_service import AuthService
from app.services.chat_orchestrator import ChatOrchestrator
from app.services.history_service import HistoryService
from app.services.progress_service import progress_service
from app.services.presidio_service import PresidioService
from app.services.redis_service import RedisService


app = FastAPI(title='BankBot Backend', version='1.0.0')
app.add_middleware(
    CORSMiddleware,
    allow_origins=['*'],
    allow_credentials=True,
    allow_methods=['*'],
    allow_headers=['*'],
)

auth_service = AuthService()
chat_orchestrator = ChatOrchestrator()
history_service = HistoryService()
admin_user_service = AdminUserService()
admin_policy_service = AdminPolicyService()
admin_ticket_service = AdminTicketService()
presidio_service = PresidioService()
redis_service = RedisService()
PROGRESS_STREAM_HEADERS = {
    'Cache-Control': 'no-cache',
    'Connection': 'keep-alive',
    'X-Accel-Buffering': 'no',
}


def get_current_user_from_query_token(access_token: str) -> dict:
    try:
        payload = decode_access_token(access_token)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc)) from exc

    user = auth_service.get_user_by_id(int(payload['sub']))
    if not user or not user['is_active']:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail='User is inactive or missing.')
    return user


def handle_chat_request(payload: ChatRequest, current_user: dict) -> dict:
    try:
        return chat_orchestrator.handle_message(
            current_user,
            payload.message,
            payload.conversation_id,
            payload.request_id,
        )
    except HTTPException as exc:
        detail = exc.detail if isinstance(exc.detail, str) else 'Chat request failed.'
        progress_service.fail(payload.request_id, detail)
        raise
    except Exception:
        progress_service.fail(payload.request_id, 'Chat request failed.')
        raise


@app.on_event('startup')
def warm_up_models() -> None:
    chat_orchestrator.transaction_service.transfer_entity_service.warm_up()


@app.get('/health')
def health() -> dict:
    return {'status': 'ok'}


@app.get('/system/status')
def system_status() -> dict:
    return {
        'status': 'ok',
        'presidio': presidio_service.get_status(),
        'cache': redis_service.get_status(),
        'transfer_entities': chat_orchestrator.transaction_service.transfer_entity_service.get_status(),
    }


@app.post('/auth/register')
def register(payload: RegisterRequest) -> dict:
    return auth_service.register(payload.model_dump())


@app.post('/auth/login')
def login(payload: LoginRequest) -> dict:
    return auth_service.login(payload.username, payload.password)


@app.get('/users/me')
def me(current_user: dict = Depends(get_current_user)) -> dict:
    return auth_service.serialize_user(current_user)


@app.post('/users/change-password')
def change_password(payload: ChangePasswordRequest, current_user: dict = Depends(get_current_user)) -> dict:
    return auth_service.change_password(current_user, payload.current_password, payload.new_password)


@app.post('/users/change-pin')
def change_pin(payload: ChangePinRequest, current_user: dict = Depends(get_current_user)) -> dict:
    return auth_service.change_pin(current_user, payload.current_pin, payload.new_pin)


@app.post('/chat')
def chat(payload: ChatRequest, current_user: dict = Depends(get_current_user)) -> dict:
    return handle_chat_request(payload, current_user)


@app.post('/chat/message')
def chat_message(payload: ChatRequest, current_user: dict = Depends(get_current_user)) -> dict:
    return handle_chat_request(payload, current_user)


@app.get('/chat/progress/{request_id}')
async def chat_progress(request_id: str, access_token: str = Query(...)) -> StreamingResponse:
    current_user = get_current_user_from_query_token(access_token)
    return StreamingResponse(
        progress_service.stream(request_id, current_user['id']),
        media_type='text/event-stream',
        headers=PROGRESS_STREAM_HEADERS,
    )


@app.post('/chat/new')
def reset_chat(current_user: dict = Depends(get_current_user)) -> dict:
    chat_orchestrator.reset_chat_state(current_user['id'])
    return {'status': 'ok'}


@app.get('/chat/history')
def chat_history(current_user: dict = Depends(get_current_user), limit: int = 50) -> list[dict]:
    return history_service.get_chat_sessions(current_user['id'], limit)


@app.get('/admin/users')
def list_users(_: dict = Depends(get_admin_user)) -> list[dict]:
    return admin_user_service.list_users()


@app.patch('/admin/users/{user_id}/active')
def set_user_active(user_id: int, payload: AdminUserUpdate, _: dict = Depends(get_admin_user)) -> dict:
    return admin_user_service.set_active(user_id, payload.is_active)


@app.delete('/admin/users/{user_id}')
def delete_user(user_id: int, _: dict = Depends(get_admin_user)) -> dict:
    return admin_user_service.delete_user(user_id)


@app.get('/admin/policies')
def list_policies(_: dict = Depends(get_admin_user)) -> list[dict]:
    return admin_policy_service.list_policies()


@app.post('/admin/policies')
def create_policy(payload: PolicyCreate, _: dict = Depends(get_admin_user)) -> dict:
    return admin_policy_service.create_policy(payload.model_dump())


@app.put('/admin/policies/{sn}')
def update_policy(sn: int, payload: PolicyUpdate, _: dict = Depends(get_admin_user)) -> dict:
    return admin_policy_service.update_policy(sn, payload.model_dump())


@app.delete('/admin/policies/{sn}')
def delete_policy(sn: int, _: dict = Depends(get_admin_user)) -> dict:
    return admin_policy_service.delete_policy(sn)


@app.get('/admin/tickets')
def list_tickets(_: dict = Depends(get_admin_user)) -> list[dict]:
    return admin_ticket_service.list_tickets()


@app.post('/admin/tickets')
def create_ticket(payload: TicketCreate, _: dict = Depends(get_admin_user)) -> dict:
    return admin_ticket_service.create_ticket(payload.model_dump())


@app.put('/admin/tickets/{ticket_id}')
def update_ticket(ticket_id: int, payload: TicketUpdate, _: dict = Depends(get_admin_user)) -> dict:
    return admin_ticket_service.update_ticket(ticket_id, payload.model_dump())


@app.delete('/admin/tickets/{ticket_id}')
def delete_ticket(ticket_id: int, _: dict = Depends(get_admin_user)) -> dict:
    return admin_ticket_service.delete_ticket(ticket_id)
