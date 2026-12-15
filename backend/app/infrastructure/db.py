"""数据库连接与会话管理（引擎惰性创建，便于无 PG 驱动的环境下跑测试）。"""

from __future__ import annotations

import threading

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.infrastructure.models import Base
from app.infrastructure.unit_of_work import SqlAlchemyUnitOfWork

_MEMORY_URLS = (
    "sqlite://",
    "sqlite+pysqlite://",
    "sqlite:///:memory:",
    "sqlite+pysqlite:///:memory:",
)


def _is_memory_sqlite(url: str) -> bool:
    return url in _MEMORY_URLS or ":memory:" in url or "mode=memory" in url


class Database:
    def __init__(self, url: str, *, echo: bool = False) -> None:
        self._url = url
        self._echo = echo
        self._engine: Engine | None = None
        self._session_factory: sessionmaker[Session] | None = None
        # 内存 SQLite（StaticPool 单连接）必须串行化全部工作单元；
        # 文件 SQLite 启用 WAL 后允许并发读，仅在 flush 写事务时获取写锁。
        memory_sqlite = self._url.startswith("sqlite") and _is_memory_sqlite(self._url)
        file_sqlite = self._url.startswith("sqlite") and not memory_sqlite
        self._sqlite_lock = threading.RLock() if memory_sqlite else None
        self._sqlite_write_lock = threading.RLock() if file_sqlite else None

    @property
    def engine(self) -> Engine:
        if self._engine is None:
            kwargs: dict = {}
            connect_args: dict = {}
            if self._url.startswith("sqlite"):
                connect_args["check_same_thread"] = False
                connect_args["timeout"] = 30
                if _is_memory_sqlite(self._url):
                    kwargs["poolclass"] = StaticPool
            engine = create_engine(
                self._url, echo=self._echo, connect_args=connect_args, **kwargs
            )
            if self._sqlite_write_lock is not None:
                event.listen(engine, "connect", _set_sqlite_pragmas)
            self._engine = engine
        return self._engine

    @property
    def session_factory(self) -> sessionmaker[Session]:
        if self._session_factory is None:
            self._session_factory = sessionmaker(
                bind=self.engine, expire_on_commit=False, autoflush=False
            )
        return self._session_factory

    def create_schema(self) -> None:
        """开发/测试用；生产环境走 Alembic 迁移。"""
        Base.metadata.create_all(self.engine)

    def drop_schema(self) -> None:
        Base.metadata.drop_all(self.engine)

    def unit_of_work(self) -> SqlAlchemyUnitOfWork:
        return SqlAlchemyUnitOfWork(
            self.session_factory,
            lock=self._sqlite_lock,
            write_lock=self._sqlite_write_lock,
        )

    def dispose(self) -> None:
        if self._engine is not None:
            self._engine.dispose()
            self._engine = None
            self._session_factory = None


def _set_sqlite_pragmas(dbapi_connection, _connection_record) -> None:
    """文件 SQLite 开启 WAL 与忙等待，读不阻塞写、写不立即失败。"""
    cursor = dbapi_connection.cursor()
    try:
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA busy_timeout=30000")
        cursor.execute("PRAGMA synchronous=NORMAL")
    finally:
        cursor.close()
