from database import sessionLocal
from models import Monitor, CheckLog, Incident
from probe import check_website, CheckResult
from sqlalchemy import desc, func
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from alerts import send_alert

def add_incident(monitor_id, last_logs):
    return Incident(monitor_id=monitor_id, checklog_id=last_logs[0].id, incident_time=last_logs[0].checked_at)
    

#This function is used for assigning a single thread for each monitor so that every monitor will check simultaneously.
def run_check_cycle():
    db = sessionLocal()
    try:
        # Subquery: get the latest checked_at timestamp for each monitor
        latest_check_subq = (
            db.query(
                CheckLog.monitor_id,
                func.max(CheckLog.checked_at).label("last_checked_at"),
            )
            .group_by(CheckLog.monitor_id)
            .subquery()
        )

        # Fetch all monitors along with their latest checked_at (LEFT JOIN keeps new monitors)
        rows = (
            db.query(Monitor.id, Monitor.interval_check_time, latest_check_subq.c.last_checked_at)
            .outerjoin(latest_check_subq, Monitor.id == latest_check_subq.c.monitor_id)
            .all()
        )
    except Exception as e:
        print(f"Cycle failed fetching monitors: {e}")
        return
    finally:
        db.close()

    now = datetime.now(timezone.utc)
    due_monitor_ids = [
        monitor_id
        for monitor_id, interval, last_checked_at in rows
        if last_checked_at is None or (now - last_checked_at).total_seconds() >= interval
    ]

    with ThreadPoolExecutor(max_workers=5) as executor:
        futures = [executor.submit(run_check_each_monitor, mid) for mid in due_monitor_ids]
        for future in as_completed(futures):
            try:
                future.result()
            except Exception as e:
                print(f"Unexpected worker error: {e}")


    print("finished check")

# This function will do the task of actual monitor checking.
def run_check_each_monitor(mid: int):
    db = sessionLocal()
    try:
        monitor = db.query(Monitor).filter(Monitor.id == mid).first()
        if not monitor:
            return
        monitor_id = monitor.id
        monitor_url = monitor.url
        monitor_name = monitor.name
    except Exception as e:
        print(f"Error occurred while getting monitor {mid}: {e}")
        return
    finally:
        db.close()

    try:
        print(f"Checking: {monitor_url}")
        result: CheckResult = check_website(monitor_url)
    except Exception as e:
        print(f"Failed checking monitor {mid}: {e}")
        return

    down_alert_payload = None
    up_alert_payload = None

    db = sessionLocal()
    try:
        new_checklog = CheckLog(
            monitor_id=monitor_id,
            is_up=result.is_up,
            status_code=result.status_code,
            response_time_ms=result.response_time_ms,
            error_type=result.error_type,
            checked_at=result.checked_at,
        )
        db.add(new_checklog)
        db.commit()

        down_alert_payload = notice_incident(db, monitor_id, monitor_name, monitor_url)
        up_alert_payload = update_incident(db, monitor_id, monitor_name, monitor_url, new_checklog)
    except Exception as e:
        db.rollback()
        print(f"Failed to commit to database for monitor {monitor_id}: {e}")
    finally:
        db.close()

    # Send alerts after the DB session is closed
    if down_alert_payload:
        send_alert(down_alert_payload)
    if up_alert_payload:
        send_alert(up_alert_payload)


# This function will notice an incident, add it to the database, and return the alert payload.
def notice_incident(db, monitor_id: int, monitor_name: str, monitor_url: str):
    try:
        last_logs = (
            db.query(CheckLog)
            .filter(CheckLog.monitor_id == monitor_id)
            .order_by(desc(CheckLog.checked_at), desc(CheckLog.id))
            .limit(2)
            .all()
        )
        if (len(last_logs) == 2 and last_logs[1].is_up and not last_logs[0].is_up) or (
            len(last_logs) == 1 and not last_logs[0].is_up
        ):
            new_incident = add_incident(monitor_id, last_logs)
            db.add(new_incident)
            db.commit()
            return {
                "STATUS": "DOWN",
                "monitor_name": monitor_name,
                "monitor_url": monitor_url,
                "status_code": last_logs[0].status_code,
                "Error type": last_logs[0].error_type,
                "incident_time": new_incident.incident_time.astimezone().strftime("%Y-%m-%d %I:%M:%S %p"),
            }
    except Exception as e:
        db.rollback()
        print(f"Incident checking failed: {e}")
    return None


# This function will update an incident when it is rectified, save it to the database, and return the alert payload.
def update_incident(db, monitor_id: int, monitor_name: str, monitor_url: str, current_log: CheckLog):
    try:
        incident = (
            db.query(Incident)
            .filter(Incident.monitor_id == monitor_id)
            .order_by(desc(Incident.incident_time), desc(Incident.id))
            .first()
        )
        if incident and incident.incident_rectified_time is None and current_log.is_up:
            incident.incident_rectified_time = current_log.checked_at
            total_incident_time = current_log.checked_at - incident.incident_time
            print(total_incident_time)
            incident.incident_total_time = total_incident_time.total_seconds()
            db.commit()
            return {
                "STATUS": "UP",
                "monitor_name": monitor_name,
                "monitor_url": monitor_url,
                "status_code": current_log.status_code,
                "Error type": current_log.error_type,
                "incident_time": incident.incident_time.astimezone().strftime("%Y-%m-%d %I:%M:%S %p"),
                "incident_rectified_time": incident.incident_rectified_time.astimezone().strftime("%Y-%m-%d %I:%M:%S %p"),
                "total_incident_time": total_incident_time.total_seconds(),
            }
    except Exception as e:
        db.rollback()
        print(f"Update Incident failed: {e}")
    return None

        

if __name__=="__main__":
    while True:
        try:
            run_check_cycle()
            time.sleep(30)
        except KeyboardInterrupt:
            break
        
                    