import calendar
from datetime import date, timedelta
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from app.continuity_models import Obligation, ReminderDelivery, Notice
from app.models import now

def occurrences(row, start, end):
    anchor = date.fromisoformat(row.due)
    if not row.active:
        return []
    step = {"once": 0, "monthly": 1, "quarterly": 3, "yearly": 12}[row.recurrence]
    result = []
    for i in range(1200 if step else 1):
        month = anchor.year * 12 + anchor.month - 1 + i * step
        year, m = divmod(month, 12)
        if year > 9999:
            break
        d = date(year, m + 1, min(anchor.day, calendar.monthrange(year, m + 1)[1]))
        if d > end:
            break
        if d >= start:
            result.append(d)
    return result

async def deliver(db, owner=None, today=None):
    today = today or now().date()
    query = select(Obligation).where(Obligation.active.is_(True), Obligation.lead_days.is_not(None))
    if owner:
        query = query.where(Obligation.owner_id == owner)
    rows = (await db.execute(query.with_for_update())).scalars().all()
    for row in rows:
        # A reminder expires after its due day. Never infer payment.
        for due in occurrences(row, today, today + timedelta(days=row.lead_days)):
            stmt = insert(ReminderDelivery).values(obligation_id=row.id, revision=row.revision, due=due.isoformat())
            inserted = (await db.execute(stmt.on_conflict_do_nothing(
                index_elements=["obligation_id", "revision", "due"]).returning(ReminderDelivery.id))).scalar_one_or_none()
            if inserted:
                db.add(Notice(user_id=row.owner_id, message=f"Reminder: {row.name} is due {due.isoformat()}. Payment status is unconfirmed."))
    await db.commit()
