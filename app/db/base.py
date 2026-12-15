from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    """Общая база моделей. Метаданные собирают все импортированные модели."""
