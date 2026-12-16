from database import sessionLocal
from models import Monitor, CheckLog, Incident
from probe import check_website, CheckResult
from sqlalchemy import desc
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from alerts import send_alert

def add_incident(monitor_id, last_logs):
    return Incident(monitor_id=monitor_id, checklog_id=last_logs[0].id, incident_time=last_logs[0].checked_at)


#This function will do the task of checking each monitor's last log and checking when it should do the next check.
def check_schedule(monitor_id: int):
    db = sessionLocal()
    try:
        monitor = db.query(Monitor).filter(Monitor.id == monitor_id).first()
        if not monitor:
            return
        last_check_log = db.query(CheckLog).filter(CheckLog.monitor_id == monitor_id).order_by(desc(CheckLog.checked_at)).first()
        if(last_check_log == None):
            run_check_each_monitor(db, monitor)
        elif((datetime.now(timezone.utc) - last_check_log.checked_at).total_seconds() >= monitor.interval_check_time):
            run_check_each_monitor(db, monitor)
    except Exception as e:
            db.rollback()
            print(f"Failed checking monitor {monitor_id}: {e}")
    finally:
        db.close()
    

#This function is used for assigning a single thread for each monitor so that every monitor will check simultaneously.
def run_check_cycle():
    db = sessionLocal()
    try:
        monitor_ids = [m.id for m in db.query(Monitor.id).all()]
    except Exception as e:
        print(f"Cycle failed fetching monitors: {e}")
        return
    finally:
        db.close()
    with ThreadPoolExecutor(max_workers=5) as executor:
        futures = [
            executor.submit(check_schedule, monitor_id)
            for monitor_id in monitor_ids
        ]

        for future in as_completed(futures):
            try:
                future.result()
            except Exception as e:
                print(f"Unexpected worker error: {e}")

    print("finished check")

#This function will do the task of actual monitor checking.
def run_check_each_monitor(db, monitor: Monitor):
    try:
        if not monitor:
            return
        print(f"Checking: {monitor.url}")
        result: CheckResult = check_website(monitor.url)
        new_checklog = CheckLog(monitor_id=monitor.id, is_up=result.is_up, status_code=result.status_code, response_time_ms=result.response_time_ms, error_type=result.error_type, checked_at=result.checked_at)
        db.add(new_checklog)
        db.commit()
        notice_incident(db, monitor)
        update_incident(db, monitor, new_checklog)

    except Exception as e:
        db.rollback()
        print(f"Failed checking monitor {monitor.id}: {e}")


#This function will notice an incident and add it to database and send email alert to the user.
def notice_incident(db, monitor: Monitor):
    try:
        last_logs = db.query(CheckLog).filter(CheckLog.monitor_id == monitor.id).order_by(desc(CheckLog.checked_at), desc(CheckLog.id)).limit(2).all()
        if((len(last_logs) == 2 and last_logs[1].is_up and last_logs[0].is_up == False) or (len(last_logs) == 1 and last_logs[0].is_up == False)):
            new_incident = add_incident(monitor.id, last_logs)
            db.add(new_incident)
            db.commit()
            send_alert({"STATUS": "DOWN", "monitor_name": monitor.name, "monitor_url": monitor.url, "status_code": last_logs[0].status_code, "Error type": last_logs[0].error_type, "incident_time": ((new_incident.incident_time).astimezone()).strftime("%Y-%m-%d %I:%M:%S %p")})
    except Exception as e:
        db.rollback()
        print(f"Incident checking failed: {e}")

#This function will update an incident when it is rectified and update it to database and send email alert to the user.
def update_incident(db, monitor: Monitor, current_log: CheckLog):
    try:
        incident = db.query(Incident).filter(Incident.monitor_id == monitor.id).order_by(desc(Incident.incident_time), desc(Incident.id)).first()
        if(incident):
            if(incident.incident_rectified_time == None):
                if(current_log.is_up):
                    incident.incident_rectified_time = current_log.checked_at
                    total_incident_time = current_log.checked_at - incident.incident_time
                    print(total_incident_time)
                    incident.incident_total_time = total_incident_time.total_seconds()
                    db.commit()
                    update_incident_payload = {"STATUS":"UP", "monitor_name": monitor.name, "monitor_url": monitor.url, "status_code": current_log.status_code, "Error type": current_log.error_type, "incident_time": ((incident.incident_time).astimezone()).strftime("%Y-%m-%d %I:%M:%S %p"), "incident_rectified_time": ((incident.incident_rectified_time).astimezone()).strftime("%Y-%m-%d %I:%M:%S %p"), "total_incident_time": total_incident_time.total_seconds()}
                    send_alert(update_incident_payload)
        else:
            return
    except Exception as e:
        db.rollback()
        print(f"Update Incident failed: {e}")
        

if __name__=="__main__":
    while True:
        try:
            print("Checking after 5s...")
            time.sleep(5)
            print("5s completed")
            run_check_cycle()
        except KeyboardInterrupt:
            break
        
                    