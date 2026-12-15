"""SQLAlchemy 工作单元：一次用例一个会话、一个事务。"""

from __future__ import annotations

import threading
from types import TracebackType

from sqlalchemy import event
from sqlalchemy.orm import Session, sessionmaker

from app.infrastructure.repositories import (
    SqlAlchemyBudgetEventRepository,
    SqlAlchemyBudgetRepository,
    SqlAlchemyCategoryRepository,
    SqlAlchemyImportRecordRepository,
    SqlAlchemyPurchaseIntentRepository,
    SqlAlchemyRuleRepository,
    SqlAlchemySettingsRepository,
    SqlAlchemyTransactionRepository,
    SqlAlchemyWardrobeRepository,
)


class SqlAlchemyUnitOfWork:
    def __init__(
        self,
        session_factory: sessionmaker[Session],
        lock: threading.RLock | None = None,
        write_lock: threading.RLock | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._lock = lock
        self._write_lock = write_lock
        self._write_lock_held = False
        self._session: Session | None = None
        self.transactions: SqlAlchemyTransactionRepository
        self.categories: SqlAlchemyCategoryRepository
        self.rules: SqlAlchemyRuleRepository
        self.budgets: SqlAlchemyBudgetRepository
        self.budget_events: SqlAlchemyBudgetEventRepository
        self.imports: SqlAlchemyImportRecordRepository
        self.settings: SqlAlchemySettingsRepository
        self.wardrobe: SqlAlchemyWardrobeRepository
        self.intents: SqlAlchemyPurchaseIntentRepository

    def __enter__(self) -> SqlAlchemyUnitOfWork:
        if self._lock is not None:
            self._lock.acquire()
        try:
            self._session = self._session_factory()
            if self._write_lock is not None:
                event.listen(self._session, "before_flush", self._acquire_write_lock)
            self.transactions = SqlAlchemyTransactionRepository(self._session)
            self.categories = SqlAlchemyCategoryRepository(self._session)
            self.rules = SqlAlchemyRuleRepository(self._session)
            self.budgets = SqlAlchemyBudgetRepository(self._session)
            self.budget_events = SqlAlchemyBudgetEventRepository(self._session)
            self.imports = SqlAlchemyImportRecordRepository(self._session)
            self.settings = SqlAlchemySettingsRepository(self._session)
            self.wardrobe = SqlAlchemyWardrobeRepository(self._session)
            self.intents = SqlAlchemyPurchaseIntentRepository(self._session)
        except BaseException:
            if self._lock is not None:
                self._lock.release()
            raise
        return self

    def _acquire_write_lock(self, _session, _flush_context, _instances) -> None:
        if self._write_lock is not None and not self._write_lock_held:
            self._write_lock.acquire()
            self._write_lock_held = True

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        session = self._session
        self._session = None
        try:
            if session is not None:
                if self._write_lock is not None:
                    event.remove(session, "before_flush", self._acquire_write_lock)
                try:
                    if exc_type is not None:
                        session.rollback()
                finally:
                    session.close()
        finally:
            if self._write_lock is not None and self._write_lock_held:
                self._write_lock_held = False
                self._write_lock.release()
            if self._lock is not None:
                self._lock.release()

    @property
    def session(self) -> Session:
        if self._session is None:
            raise RuntimeError("UnitOfWork 未进入上下文")
        return self._session

    def commit(self) -> None:
        self.session.commit()

    def rollback(self) -> None:
        self.session.rollback()
