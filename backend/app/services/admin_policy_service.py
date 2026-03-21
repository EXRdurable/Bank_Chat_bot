from fastapi import HTTPException, status

from app.db import execute, fetch_all, fetch_one


class AdminPolicyService:
    def list_policies(self) -> list[dict]:
        return fetch_all('SELECT * FROM bank_policies ORDER BY sn ASC')

    def create_policy(self, payload: dict) -> dict:
        sn = execute(
            '''
            INSERT INTO bank_policies (policy_type, policy_topic, policy_description)
            VALUES (?, ?, ?)
            RETURNING sn
            ''',
            (payload['policy_type'], payload['policy_topic'], payload['policy_description']),
        )
        return fetch_one('SELECT * FROM bank_policies WHERE sn = ?', (sn,))

    def update_policy(self, sn: int, payload: dict) -> dict:
        if not fetch_one('SELECT sn FROM bank_policies WHERE sn = ?', (sn,)):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='Policy not found.')
        execute(
            '''
            UPDATE bank_policies
            SET policy_type = ?, policy_topic = ?, policy_description = ?
            WHERE sn = ?
            ''',
            (payload['policy_type'], payload['policy_topic'], payload['policy_description'], sn),
        )
        return fetch_one('SELECT * FROM bank_policies WHERE sn = ?', (sn,))

    def delete_policy(self, sn: int) -> dict:
        if not fetch_one('SELECT sn FROM bank_policies WHERE sn = ?', (sn,)):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='Policy not found.')
        execute('DELETE FROM bank_policies WHERE sn = ?', (sn,))
        return {'message': 'Policy deleted successfully.'}
