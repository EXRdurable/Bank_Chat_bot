from app.services.auth_service import AuthService


class BalanceService:
    def __init__(self) -> None:
        self.auth_service = AuthService()

    def get_balance(self, user_id: int) -> float:
        user = self.auth_service.get_user_by_id(user_id)
        return float(user['balance']) if user else 0.0
