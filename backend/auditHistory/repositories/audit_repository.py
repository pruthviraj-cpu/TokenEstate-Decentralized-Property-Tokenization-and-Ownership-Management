from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from auditHistory.models.audit import AuditEventRecord, OwnershipHistoryRecord


class AuditRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def create_event(self, event: AuditEventRecord) -> AuditEventRecord:
        self.session.add(event)
        await self.session.flush()
        return event

    async def get_event_by_code(self, event_code: str) -> AuditEventRecord | None:
        result = await self.session.execute(
            select(AuditEventRecord).where(AuditEventRecord.event_code == event_code)
        )
        return result.scalar_one_or_none()

    async def list_events(
        self,
        property_id: str | None = None,
        event_type: str | None = None,
        actor_address: str | None = None,
        search: str | None = None,
        page: int = 1,
        page_size: int = 50,
    ) -> tuple[list[AuditEventRecord], int]:
        filters = []
        if property_id and property_id.strip():
            filters.append(
                func.lower(AuditEventRecord.property_id) == property_id.strip().lower()
            )
        if event_type and event_type.strip() and event_type.strip().upper() != "ALL":
            filters.append(AuditEventRecord.event_type == event_type.strip())
        if actor_address and actor_address.strip():
            filters.append(
                func.lower(AuditEventRecord.actor_address).like(
                    f"%{actor_address.strip().lower()}%"
                )
            )
        if search and search.strip():
            term = f"%{search.strip().lower()}%"
            filters.append(
                or_(
                    func.lower(AuditEventRecord.property_id).like(term),
                    func.lower(AuditEventRecord.details).like(term),
                    func.lower(func.coalesce(AuditEventRecord.tx_hash, "")).like(term),
                    func.lower(AuditEventRecord.actor_address).like(term),
                    func.lower(AuditEventRecord.event_code).like(term),
                )
            )

        base = select(AuditEventRecord).order_by(AuditEventRecord.recorded_at.desc())
        count_stmt = select(func.count()).select_from(AuditEventRecord)

        if filters:
            base = base.where(and_(*filters))
            count_stmt = count_stmt.where(and_(*filters))

        total_result = await self.session.execute(count_stmt)
        total = int(total_result.scalar_one())

        result = await self.session.execute(
            base.offset((page - 1) * page_size).limit(page_size)
        )
        return list(result.scalars().all()), total

    async def get_events_by_property(self, property_id: str) -> list[AuditEventRecord]:
        result = await self.session.execute(
            select(AuditEventRecord)
            .where(func.lower(AuditEventRecord.property_id) == property_id.strip().lower())
            .order_by(AuditEventRecord.recorded_at.desc())
        )
        return list(result.scalars().all())

    async def get_events_by_tx_hash(self, tx_hash: str) -> list[AuditEventRecord]:
        result = await self.session.execute(
            select(AuditEventRecord)
            .where(func.lower(AuditEventRecord.tx_hash) == tx_hash.strip().lower())
            .order_by(AuditEventRecord.recorded_at.asc())
        )
        return list(result.scalars().all())

    async def list_transactions(self, limit: int = 50) -> list[AuditEventRecord]:
        result = await self.session.execute(
            select(AuditEventRecord)
            .where(
                and_(
                    AuditEventRecord.tx_hash.is_not(None),
                    AuditEventRecord.tx_hash != "",
                )
            )
            .order_by(AuditEventRecord.recorded_at.desc())
            .limit(limit)
        )
        return list(result.scalars().all())

    async def create_ownership_record(
        self, record: OwnershipHistoryRecord
    ) -> OwnershipHistoryRecord:
        self.session.add(record)
        await self.session.flush()
        return record

    async def get_ownership_history(
        self, property_id: str
    ) -> list[OwnershipHistoryRecord]:
        result = await self.session.execute(
            select(OwnershipHistoryRecord)
            .where(
                func.lower(OwnershipHistoryRecord.property_id)
                == property_id.strip().lower()
            )
            .order_by(OwnershipHistoryRecord.sequence_no.asc())
        )
        return list(result.scalars().all())

    async def get_latest_ownership(
        self, property_id: str
    ) -> OwnershipHistoryRecord | None:
        result = await self.session.execute(
            select(OwnershipHistoryRecord)
            .where(
                func.lower(OwnershipHistoryRecord.property_id)
                == property_id.strip().lower()
            )
            .order_by(OwnershipHistoryRecord.sequence_no.desc())
            .limit(1)
        )
        return result.scalar_one_or_none()
