import os
from uuid import UUID

AGENCY_ORG_ID = UUID(os.environ["PLATFORM_ORG_ID"]) if os.getenv("PLATFORM_ORG_ID") else None
