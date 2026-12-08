from __future__ import annotations
import asyncio
import logging
from datetime import datetime, timedelta, timezone
from sqlalchemy import select
from src.core.database import get_async_session_factory
from src.core.models.crm import Contact
from src.core.models.scheduling import Booking
from src.services.booking import set_booking_status
from src.worker import celery_app

logger = logging.getLogger(__name__)
_GRACE_MINUTES = 120
_LOOKBACK_HOURS = 48
_OPEN_STATUSES = ("confirmed", "rescheduled")


async def _auto_no_show() -> dict:
    factory = get_async_session_factory(system="no_show")
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(minutes=_GRACE_MINUTES)
    floor = now - timedelta(hours=_LOOKBACK_HOURS)
    marked = 0
    async with factory() as db:
        bookings = (
            (
                await db.execute(
                    select(Booking)
                    .where(
                        Booking.status.in_(_OPEN_STATUSES),
                        Booking.end_utc <= cutoff,
                        Booking.end_utc >= floor,
                    )
                    .order_by(Booking.end_utc)
                    .limit(500)
                )
            )
            .scalars()
            .all()
        )
        for booking in bookings:
            try:
                contact = None
                if booking.contact_id:
                    contact = (
                        await db.execute(select(Contact).where(Contact.id == booking.contact_id))
                    ).scalar_one_or_none()
                await set_booking_status(db, booking=booking, status="no_show", contact=contact)
                marked += 1
            except Exception as exc:
                logger.warning("no_show.mark_failed booking=%s %s", booking.id, str(exc)[:160])
        await db.commit()
    logger.info("appointments.auto_no_show marked=%s", marked)
    return {"marked": marked}


@celery_app.task(name="appointments.auto_no_show")
def auto_no_show_task() -> dict:
    return asyncio.run(_auto_no_show())
