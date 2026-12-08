from sqlalchemy.orm import DeclarativeBase

class Base(DeclarativeBase):
    """Shared registry. Every table class inherits from this."""