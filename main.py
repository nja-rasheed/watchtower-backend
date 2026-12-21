from fastapi import FastAPI, HTTPException, status, Depends
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, HttpUrl, Field
from sqlalchemy.orm import Session
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy import desc, func, case, and_
from contextlib import asynccontextmanager

from probe import check_website, CheckResult
from database import engine, Base, get_db, sessionLocal
from models import Monitor, CheckLog, Incident


from auth import get_current_user_id
from redis_client import redis_client

import os
import time
import uuid
import json

Base.metadata.create_all(bind=engine)
class Url(BaseModel):
    name: str
    url:HttpUrl
    interval_check_time: float = Field(default=60.0, ge=10.0)

@asynccontextmanager
async def lifespan(app: FastAPI):
  # redis_client is already ready when imported
  yield
  # Cleanly close the connection when FastAPI stops
  redis_client.close()

app = FastAPI(title="WatchTower", version="1.0.0", lifespan=lifespan)

frontend_url = os.getenv("FRONTEND_URL", "http://localhost:3000")
origins = [
    "http://localhost:3000",
    frontend_url,
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

def check_monitor_exist(db, url_id, user_id) -> Monitor:
    monitor = (
        db.query(Monitor)
        .filter(Monitor.id == url_id, Monitor.user_id == user_id)
        .first()
    )
    if not monitor:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Monitor with id {url_id} not found",
        )
    return monitor

def check_monitor_id_exist(db, url_id, user_id) -> bool:
    monitor_id = db.query(Monitor.id, Monitor.user_id).filter(Monitor.id == url_id, Monitor.user_id == user_id).first()
    if not monitor_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Monitor with id {url_id} not found",
        )

def get_stats(db: Session, monitor_id: int):
    try:
        latest_is_up_subq = (
            db.query(CheckLog.is_up)
            .filter(CheckLog.monitor_id == monitor_id)
            .order_by(CheckLog.checked_at.desc())
            .limit(1)
            .scalar_subquery()
        )

        total_checks, uptime_percentage, avg_response_time_ms, is_up = (
            db.query(
                func.count(CheckLog.id),
                func.avg(case((CheckLog.is_up == True, 100.0), else_=0.0)),
                func.avg(CheckLog.response_time_ms),
                latest_is_up_subq,
            )
            .filter(CheckLog.monitor_id == monitor_id)
            .one()
        )

        current_status = "UNKNOWN" if is_up is None else ("UP" if is_up else "DOWN")

        return {
            "monitor_id": monitor_id,
            "stats": {
                "total_checks": total_checks or 0,
                "uptime_percentage": round(uptime_percentage, 2) if uptime_percentage is not None else 0.0,
                "avg_response_time_ms": round(avg_response_time_ms, 2) if avg_response_time_ms is not None else 0.0,
                "current_status": current_status,
            },
        }
    except Exception as e:
        print(f"Error occurred while getting stats for monitor {monitor_id}: {e}")
        return None

def get_all_monitor_stats(db: Session, user_id: uuid.UUID):
    try:
        start_redis_time = time.perf_counter()
        key = f"monitor_stats:{user_id}"
        saved_value = None
        try:
            saved_value = redis_client.get(key)
        except Exception as e:
            print(f"Redis GET failed: {e}")
        if(saved_value):
            return {
                "message": "From Redis",
                "data": json.loads(saved_value)
            }
        print(f"Time took to get redis value: {time.perf_counter() - start_redis_time}")
        #change the stats getting from getting stats of monitors of all users to getting for that particular user's monitor
        stats_subq = (
            db.query(
                CheckLog.monitor_id,
                func.count(CheckLog.id).label("total_checks"),
                func.avg(case((CheckLog.is_up == True, 100.0), else_=0.0)).label("uptime_percentage"),
                func.avg(CheckLog.response_time_ms).label("avg_response_time_ms"),
                func.max(CheckLog.checked_at).label("last_checked_at"),
            )
            .group_by(CheckLog.monitor_id)
            .subquery()
        )

        latest_log_subq = (
            db.query(
                CheckLog.monitor_id,
                CheckLog.checked_at,
                CheckLog.is_up,
            )
            .subquery()
        )
        query = (
            db.query(
                Monitor,
                stats_subq.c.total_checks,
                stats_subq.c.uptime_percentage,
                stats_subq.c.avg_response_time_ms,
                latest_log_subq.c.is_up,
            )
            .outerjoin(stats_subq, Monitor.id == stats_subq.c.monitor_id)
            .outerjoin(
                latest_log_subq,
                and_(
                    latest_log_subq.c.monitor_id == stats_subq.c.monitor_id,
                    latest_log_subq.c.checked_at == stats_subq.c.last_checked_at,
                ),
            )
            .filter(Monitor.user_id == user_id)
        )


        start = time.perf_counter()
        rows = query.all()
        print(f"DB query took for query.all(): {time.perf_counter() - start:.3f}s")
        result = []
        for monitor, total_checks, uptime_pct, avg_ms, is_up in rows:
            if is_up is None:
                current_status = "UNKNOWN"
            else:
                current_status = "UP" if is_up else "DOWN"

            result.append({
                "id": monitor.id,
                "name": monitor.name,
                "url": monitor.url,
                "interval_check_time": monitor.interval_check_time,
                "stats": {"total_checks": total_checks or 0,
                "uptime_percentage": round(float(uptime_pct), 2) if uptime_pct is not None else 0.0,
                "avg_response_time_ms": round(float(avg_ms), 2) if avg_ms is not None else 0.0,
                "current_status": current_status,}
            })
        set_redis_time = time.perf_counter()
        try:
            redis_client.set(key, json.dumps(result), ex=30)
        except Exception as e:
             print(f"Redis set failed: {e}")
        print(f"Time took to set redis value: {time.perf_counter() - set_redis_time}")
        return {
            "message": "From DB",
            "data": result
            }
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error finding monitors: {e}",
        )


@app.get("/")
def health_check():
    return {"status": "online"}

@app.post("/addurl", status_code=status.HTTP_201_CREATED)
def add_url(payload: Url, db: Session = Depends(get_db), user_id: uuid.UUID = Depends(get_current_user_id)):
    new_monitor = Monitor(user_id=user_id, name=payload.name, url=str(payload.url), interval_check_time=payload.interval_check_time)
    db.add(new_monitor)
    db.commit()
    db.refresh(new_monitor)
    try:
        redis_client.delete(f"monitor_stats:{user_id}")
    except Exception as redis_err:
        print(f"Redis DELETE failed: {redis_err}")
    return {"id": new_monitor.id, "name": new_monitor.name, "url": new_monitor.url, "interval_check_time": new_monitor.interval_check_time}


@app.get("/urls")
def get_urls(db:Session = Depends(get_db), user_id: uuid.UUID = Depends(get_current_user_id)):
    start = time.perf_counter()
    results = get_all_monitor_stats(db, user_id)
    print(f"DB query took for overall get urls: {time.perf_counter() - start:.3f}s")
    return results["data"]

@app.post("/checkurl/{url_id}")
def check_url(url_id: int, db:Session = Depends(get_db), user_id: uuid.UUID = Depends(get_current_user_id)):
    start = time.perf_counter()
    monitor = check_monitor_exist(db, url_id, user_id)
    result: CheckResult = check_website(monitor.url)
    new_checklog = CheckLog(monitor_id=monitor.id, is_up=result.is_up, status_code=result.status_code, response_time_ms=result.response_time_ms, error_type=result.error_type, checked_at=result.checked_at)
    db.add(new_checklog)
    db.commit()
    db.refresh(new_checklog)
    try:
        redis_client.delete(f"monitor_stats:{user_id}")
    except Exception as redis_err:
        print(f"Redis DELETE failed: {redis_err}")
    print(f"DB query took for checking monitor: {time.perf_counter() - start:.3f}s")
    return new_checklog

@app.get("/urls/{url_id}")
def get_individual_monitor(url_id: int, db: Session = Depends(get_db), user_id: uuid.UUID = Depends(get_current_user_id)):
    start = time.perf_counter()
    monitor = check_monitor_exist(db, url_id, user_id)
    print(f"DB query took for getting one monitor: {time.perf_counter() - start:.3f}s")
    return monitor

@app.get("/urls/{url_id}/logs")
def check_log(url_id:int, db:Session = Depends(get_db), user_id: uuid.UUID = Depends(get_current_user_id)):
    start = time.perf_counter()
    check_monitor_id_exist(db,url_id, user_id)
    logs = db.query(CheckLog).filter(CheckLog.monitor_id == url_id).order_by(desc(CheckLog.checked_at)).limit(20).all()
    print(f"DB query took for getting logs: {time.perf_counter() - start:.3f}s")
    return logs

@app.patch("/url/{url_id}")
def update_monitor(url_id:int, payload: Url, db:Session = Depends(get_db), user_id: uuid.UUID = Depends(get_current_user_id)):
    start = time.perf_counter()
    monitor = check_monitor_exist(db, url_id, user_id)
    monitor.name = payload.name
    monitor.url = str(payload.url)
    monitor.interval_check_time = payload.interval_check_time

    db.commit()
    db.refresh(monitor)
    try:
        redis_client.delete(f"monitor_stats:{user_id}")
    except Exception as redis_err:
        print(f"Redis DELETE failed: {redis_err}")

    print(f"DB query took for updating monitor: {time.perf_counter() - start:.3f}s")
    return monitor

@app.delete("/url/{url_id}")
def delete_url(url_id:int, db: Session = Depends(get_db), user_id: uuid.UUID = Depends(get_current_user_id)):

    message = ""
    try:
        start = time.perf_counter()
        monitor = check_monitor_exist(db, url_id, user_id)
        db.delete(monitor)
        db.commit()
        try:
            redis_client.delete(f"monitor_stats:{user_id}")
        except Exception as redis_err:
            print(f"Redis DELETE failed: {redis_err}")
        print(f"DB query took for deleting monitor: {time.perf_counter() - start:.3f}s")
        message = "Deleted Successfully!"
    except SQLAlchemyError as e:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Database error while deleting monitor")
    return {"message": message}


@app.get("/urls/{url_id}/stats")
def getStats(url_id:int, db: Session = Depends(get_db), user_id: uuid.UUID = Depends(get_current_user_id)):
    start = time.perf_counter()
    check_monitor_id_exist(db, url_id, user_id)
    stats = get_stats(db, url_id)
    print(f"DB query took for getting stats for a monitor: {time.perf_counter() - start:.3f}s")
    return stats

@app.get("/urls/{url_id}/incidents")
def get_incidents(url_id:int, db: Session = Depends(get_db), user_id: uuid.UUID = Depends(get_current_user_id)):
    start = time.perf_counter()
    check_monitor_id_exist(db, url_id, user_id)
    incidents = db.query(Incident).filter(Incident.monitor_id == url_id).order_by(desc(Incident.incident_time)).limit(20).all()
    print(f"DB query took for getting incidents: {time.perf_counter() - start:.3f}s")
    return incidents
