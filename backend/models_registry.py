"""Imports every ORM model so Base.metadata is complete (used by Alembic and the app)."""
from authentication.models.models import User, WalletNonce  # noqa: F401
from propertyRegistration.models.property import Property  # noqa: F401
from propertyRegistration.models.document import PropertyDocument  # noqa: F401
from transfers.models import Transfer  # noqa: F401
from audit.models import AuditEvent, ChainEventRecord, ChainSync  # noqa: F401
from liens.models import Caveat, Lien  # noqa: F401

from database import Base

metadata = Base.metadata
