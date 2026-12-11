"""Database models.

Importing this package registers every model with SQLAlchemy's metadata.
"""

from .active_timer import ActiveTimer
from .audit import AuditEvent, record_event
from .client import CLIENT_TYPES, Client
from .contact import Contact
from .firm import Firm
from .invoice import (
    INVOICE_STATUS_DRAFT,
    INVOICE_STATUS_FINAL,
    INVOICE_STATUSES,
    Invoice,
    InvoiceLine,
)
from .matter import (
    MATTER_CONTACT_CLASSIFICATIONS,
    Matter,
    MatterContact,
    MatterType,
)
from .time_entry import TimeEntry
from .types import UTCDateTime, utcnow
from .user import (
    ADMIN_PROFESSIONAL_ROLE_DEFAULT,
    PROFESSIONAL_ROLE_DEFAULT,
    PROFESSIONAL_ROLES,
    ROLE_ADMIN,
    ROLE_MEMBER,
    User,
)

__all__ = [
    "ADMIN_PROFESSIONAL_ROLE_DEFAULT",
    "ActiveTimer",
    "AuditEvent",
    "CLIENT_TYPES",
    "Client",
    "Contact",
    "Firm",
    "INVOICE_STATUS_DRAFT",
    "INVOICE_STATUS_FINAL",
    "INVOICE_STATUSES",
    "Invoice",
    "InvoiceLine",
    "MATTER_CONTACT_CLASSIFICATIONS",
    "Matter",
    "MatterContact",
    "MatterType",
    "PROFESSIONAL_ROLE_DEFAULT",
    "PROFESSIONAL_ROLES",
    "ROLE_ADMIN",
    "ROLE_MEMBER",
    "TimeEntry",
    "UTCDateTime",
    "User",
    "record_event",
    "utcnow",
]
