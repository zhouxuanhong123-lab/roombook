"""Portable logical backup for RoomBook's single business table."""
import hashlib
import json
import os
from datetime import date, datetime, timezone

from pydantic import TypeAdapter
from sqlalchemy.orm import Session

from backend.database import Base, Booking, Gate, lock_writes, records
from backend.domain import BookingView, overlaps


def save_json(path, value):
    temporary = path.with_suffix(".tmp")
    with temporary.open("w", encoding="utf-8") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2)
        stream.flush()
        os.fsync(stream.fileno())
    temporary.replace(path)


def rows(db):
    return [BookingView.model_validate(r).model_dump(mode="json") for r in records(db)]


def rule_result(data):
    """For each day and room, test a fixed enquiry from 09:00 to 10:00."""
    result = {}
    for row in data:
        key = f"{row['day']}/{row['room']}"
        result[key] = result.get(key, False) or overlaps(540, 600, row["start"], row["end"])
    return result


def checksum(value):
    encoded = json.dumps(value, sort_keys=True, ensure_ascii=False).encode()
    return hashlib.sha256(encoded).hexdigest()


def freeze(engine, run):
    with Session(engine) as db, db.begin():
        gate = lock_writes(db)
        if gate.owner not in ("", run):
            raise ValueError("另一项维护已锁定数据库")
        gate.owner = run


def backup(engine, path, source, run):
    with Session(engine) as db, db.begin():
        if lock_writes(db).owner != run:
            raise ValueError("源库未进入本次维护")
        data = rows(db)
    body = dict(version=1, source=source, run=run, created=datetime.now(timezone.utc).isoformat(),
                rows=data, rule=rule_result(data))
    save_json(path, {"body": body, "sha256": checksum(body)})


def read_backup(path, source, run):
    envelope = json.loads(path.read_text(encoding="utf-8"))
    body = envelope["body"]
    if (checksum(body) != envelope["sha256"] or body["version"] != 1
            or body["source"] != source or body["run"] != run):
        raise ValueError("备份校验失败")
    TypeAdapter(list[BookingView]).validate_python(body["rows"])
    if body["rule"] != rule_result(body["rows"]):
        raise ValueError("备份中的规则结果无效")
    return body


def restore(engine, body):
    Base.metadata.create_all(engine)
    with Session(engine) as db, db.begin():
        gate = db.get(Gate, 1)
        if gate is None:
            gate = Gate(id=1, owner=body["run"])
            db.add(gate)
            db.flush()
        if lock_writes(db).owner != body["run"]:
            raise ValueError("目标数据库已被其他应用使用")
        current = rows(db)
        if not current:
            for item in body["rows"]:
                db.add(Booking(**BookingView.model_validate(item).model_dump()))
            db.flush()
        restored = rows(db)
        if restored != body["rows"] or rule_result(restored) != body["rule"]:
            raise ValueError("恢复后的记录或冲突检测结果不符")


def probe(engine, run, marker):
    """Commit a temporary record; the controller reads it back through Render."""
    with Session(engine) as db, db.begin():
        if lock_writes(db).owner != run:
            raise ValueError("目标库维护锁不符")
        row = db.get(Booking, marker)
        if row is None:
            row = Booking(id=marker, room="A101", day=date(2000, 1, 1), start=0, end=1,
                          title=f"maintenance-{run}")
            db.add(row)
        elif row.title != f"maintenance-{run}":
            raise ValueError("测试写入标识冲突")


def remove_probe(engine, run, marker):
    with Session(engine) as db, db.begin():
        if lock_writes(db).owner != run:
            raise ValueError("目标库维护锁不符")
        row = db.get(Booking, marker)
        if row is not None:
            if row.title != f"maintenance-{run}":
                raise ValueError("测试记录归属不符")
            db.delete(row)


def release(engine, run):
    with Session(engine) as db, db.begin():
        gate = lock_writes(db)
        if gate.owner not in (run, ""):
            raise ValueError("维护锁归属不符")
        gate.owner = ""

