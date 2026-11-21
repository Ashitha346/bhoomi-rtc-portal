import uuid
from sqlalchemy import TypeDecorator, String

class GUID(TypeDecorator):
    """Platform-independent GUID type.
    Stores UUID as a 36-character string, fully compatible with both
    PostgreSQL and SQLite.
    """
    impl = String(36)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return value
        if isinstance(value, uuid.UUID):
            return str(value)
        try:
            return str(uuid.UUID(str(value)))
        except ValueError:
            return str(value)

    def process_result_value(self, value, dialect):
        if value is None:
            return value
        return str(value)

def generate_uuid():
    return str(uuid.uuid4())
