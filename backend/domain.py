from typing import Annotated
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query

from bounce import scheduling, workshop
from bounce.forms import Handover, Landing, PlanOrder, Suggestion
from bounce.seed import seed
from bounce.storage import code_with, fetch_zone, profile_detail
from infra.auth import access
from infra.db import tx
from infra.queue import enqueue

router = APIRouter()
JOBS = {'bounce-tune': workshop.generate}
Reader = Annotated[dict, Depends(access())]
Operator = Annotated[dict, Depends(access('operator','admin'))]
Supervisor = Annotated[dict, Depends(access('admin'))]


@router.get('/zones')
def zones(_user: Reader):
    with tx() as db:
        return db.all('SELECT * FROM court_zones ORDER BY code')


@router.get('/observations')
def observation_book(_user: Reader):
    with tx() as db:
        return {
            'reference': db.one(
                '''SELECT COUNT(*) AS samples, COUNT(DISTINCT sweep_code) AS sweeps
                   FROM feed_observations WHERE profile_code IS NULL''',
            ),
            'recent': db.all(
                '''SELECT * FROM feed_observations
                   ORDER BY CASE WHEN profile_code IS NULL THEN 1 ELSE 0 END, recorded_at DESC, code
                   LIMIT 30''',
            ),
        }


@router.get('/profiles')
def profiles(_user: Reader):
    with tx() as db:
        return db.all('SELECT * FROM dial_profiles ORDER BY proposed_at DESC, code')


@router.get('/profiles/{code}')
def view_profile(code: str, _user: Reader):
    with tx() as db:
        return profile_detail(db, code)


@router.post('/zones/{code}/suggest', status_code=202)
def tune(code: str, form: Suggestion, user: Operator):
    with tx() as db:
        fetch_zone(db, code)
    key = code_with('DP')
    payload = {**form.model_dump(mode='json'), 'code': key, 'zone': code, 'actor': user['email']}
    return {'id': enqueue('bounce-tune', payload), 'code': key}


@router.post('/profiles/{code}/trials', status_code=201)
def record_ball(code: str, form: Landing, _user: Operator):
    with tx() as db:
        return workshop.add_trial(db, code, form)


@router.post('/profiles/{code}/lock')
def lock(code: str, user: Supervisor):
    with tx() as db:
        return workshop.lock_profile(db, code, user['email'])


@router.post('/profiles/{code}/handover')
def hand(code: str, form: Handover, _user: Operator):
    with tx() as db:
        return workshop.handover(db, code, form.coach)


@router.post('/profiles/{code}/retire')
def retire(code: str, _user: Supervisor):
    with tx() as db:
        return workshop.retire(db, code)


@router.get('/planner/slots')
def planner_board(_user: Reader, on: Annotated[date | None, Query(alias='date')] = None):
    with tx() as db:
        return {'slots': scheduling.slot_board(db, on)}


@router.get('/planner/orders/{code}')
def planner_order(code: str, _user: Reader):
    with tx() as db:
        order = db.one('SELECT * FROM practice_orders WHERE code=%s', (code,))
        if order is None:
            raise HTTPException(404, '练习单不存在。')
        return scheduling.order_payload(db, order)


@router.post('/planner/orders', status_code=201)
def plan_order(form: PlanOrder, user: Operator):
    with tx() as db:
        return scheduling.submit_order(db, form, user['email'])


@router.post('/planner/dispatch')
def redispatch(on: Annotated[date, Query(alias='date')],
               period: Annotated[str, Query(min_length=1, max_length=10)], _user: Operator):
    with tx() as db:
        return scheduling.dispatch_slot(db, on, period)
