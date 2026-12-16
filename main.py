from fastapi import FastAPI, HTTPException, status, Depends
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, HttpUrl, Field
from sqlalchemy.orm import Session
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy import desc

from probe import check_website, CheckResult
from database import engine, Base, get_db
from models import Monitor, CheckLog, Incident

import os

Base.metadata.create_all(bind=engine)
class Url(BaseModel):
    name: str
    url:HttpUrl
    interval_check_time: float = Field(default=60.0, ge=10.0)

app = FastAPI(title="WatchTower", version="1.0.0")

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

def check_monitor_exist(db, url_id) -> Monitor:
    monitor = db.query(Monitor).filter(Monitor.id == url_id).first()
    if not monitor:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Monitor with id {url_id} not found",
        )
    return monitor

def get_stats(monitor_id,logs):
    if not logs:
        return {"monitor_id": monitor_id, "total_checks": 0, "uptime_percentage": 0.0, "avg_response_time_ms": 0.0, "current_status": "UNKNOWN"}
    total_checks = len(logs)
    total_uptime_times = 0
    total_response_time_ms = 0
    for log in logs:
        if(log.is_up):
            total_uptime_times += 1
            total_response_time_ms += log.response_time_ms
        else:
            pass
    uptime_percentage = round((total_uptime_times / len(logs)) * 100, 2)
    if(total_uptime_times == 0):
        avg_response_time_ms = 0
    else:
        avg_response_time_ms = round((total_response_time_ms / total_uptime_times), 2)
    current_status = "UP" if logs[0].is_up else "DOWN"

    return {"monitor_id": monitor_id, "total_checks": total_checks, "uptime_percentage": uptime_percentage, "avg_response_time_ms": avg_response_time_ms, "current_status": current_status}
    
    
    

@app.get("/")
def health_check():
    return {"status": "online"}

@app.post("/addurl", status_code=status.HTTP_201_CREATED)
def add_url(payload: Url, db: Session = Depends(get_db)):
    new_monitor = Monitor(name=payload.name, url=str(payload.url), interval_check_time=payload.interval_check_time)
    db.add(new_monitor)
    db.commit()
    db.refresh(new_monitor)
    return {"id": new_monitor.id, "name": new_monitor.name, "url": new_monitor.url, "interval_check_time": new_monitor.interval_check_time}


@app.get("/urls")
def get_urls(db:Session = Depends(get_db)):
    monitors = db.query(Monitor).all()
    return monitors

@app.post("/checkurl/{url_id}")
def check_url(url_id: int, db:Session = Depends(get_db)):
    monitor = check_monitor_exist(db, url_id)
    result: CheckResult = check_website(monitor.url)
    new_checklog = CheckLog(monitor_id=monitor.id, is_up=result.is_up, status_code=result.status_code, response_time_ms=result.response_time_ms, error_type=result.error_type, checked_at=result.checked_at)
    db.add(new_checklog)
    db.commit()
    db.refresh(new_checklog)
    return new_checklog

@app.get("/urls/{url_id}")
def get_individual_monitor(url_id: int, db: Session = Depends(get_db)):
    monitor = check_monitor_exist(db, url_id)
    return monitor

@app.get("/urls/{url_id}/logs")
def check_log(url_id:int, db:Session = Depends(get_db)):
    monitor = check_monitor_exist(db, url_id)
    logs = db.query(CheckLog).filter(CheckLog.monitor_id == url_id).order_by(desc(CheckLog.checked_at)).limit(20).all()
    return logs

@app.patch("/url/{url_id}")
def update_monitor(url_id:int, payload: Url, db:Session = Depends(get_db)):
    monitor = check_monitor_exist(db, url_id)
    monitor.name = payload.name
    monitor.url = str(payload.url)
    monitor.interval_check_time = payload.interval_check_time

    db.commit()
    db.refresh(monitor)
    return monitor

@app.delete("/url/{url_id}")
def delete_url(url_id:int, db: Session = Depends(get_db)):
    message = ""
    try:
        monitor = check_monitor_exist(db, url_id)
        db.delete(monitor)
        db.commit()
        message = "Deleted Successfully!"
    except SQLAlchemyError as e:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Database error while deleting monitor")
    return {"message": message}


@app.get("/urls/{url_id}/stats")
def getStats(url_id:int, db: Session = Depends(get_db)):
    monitor = check_monitor_exist(db, url_id)
    logs = db.query(CheckLog).filter(CheckLog.monitor_id == url_id).order_by(desc(CheckLog.checked_at)).limit(100).all()
    stats = get_stats(monitor.id,logs)
    return stats

@app.get("/urls/{url_id}/incidents")
def get_incidents(url_id:int, db: Session = Depends(get_db)):
    monitor = check_monitor_exist(db, url_id)
    incidents = db.query(Incident).filter(Incident.monitor_id == url_id).order_by(desc(Incident.incident_time)).all()
    return incidents
