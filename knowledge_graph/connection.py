"""Manage the official Neo4j driver and expose secret-safe failures."""

from contextlib import contextmanager

CONNECT_TIMEOUT = 5.0
ACQUISITION_TIMEOUT = 10.0


class DatabaseError(RuntimeError):
    def __init__(self, category, message):
        self.category = category
        super().__init__(message)


def _driver_factory(*args, **kwargs):
    try:
        from neo4j import GraphDatabase
    except ImportError:
        raise DatabaseError("driver_missing", "Install the Neo4j Python driver from requirements.txt.") from None
    return GraphDatabase.driver(*args, **kwargs)


def _translate(error):
    if isinstance(error, DatabaseError):
        return error
    causes = []
    while error is not None and error not in causes:
        causes.append(error)
        error = error.__cause__ or error.__context__
    codes = {getattr(exc, "code", "") or "" for exc in causes}
    names = {cls.__name__ for exc in causes for cls in type(exc).__mro__}
    if any(code.endswith(("DatabaseNotFound", "DatabaseUnavailable")) for code in codes):
        if any(code.endswith("DatabaseNotFound") for code in codes):
            return DatabaseError("database_not_found", "The requested database was not found. Check NEO4J_DATABASE.")
        return DatabaseError("unavailable", "The requested Neo4j database is unavailable. Check that it is online.")
    if ("AuthError" in names or any(".Security." in code for code in codes)):
        return DatabaseError("authentication", "Neo4j denied access. Check the username, password, and database permissions.")
    if (names & {"TimeoutError", "ConnectionAcquisitionTimeoutError", "SocketDeadlineExceeded"}
            or any("TimedOut" in code for code in codes)):
        return DatabaseError("timeout", "Neo4j timed out. Check that the local server is running and responsive.")
    if names & {"ServiceUnavailable", "SessionExpired", "ConnectionError", "OSError"}:
        return DatabaseError("unavailable", "Neo4j could not be reached. Check that it is running and verify the configured port.")
    if names & {"ConfigurationError"}:
        return DatabaseError("configuration", "The driver rejected the Neo4j configuration. Check NEO4J_URI.")
    return DatabaseError("operation_failed", "Neo4j could not complete the operation. Check the local database status and logs.")


@contextmanager
def _driver_errors():
    try:
        yield
    except DatabaseError:
        raise
    except Exception as error:
        raise _translate(error) from None


class Neo4jConnection:
    """A driver context with database-scoped, managed transactions."""

    def __init__(self, config, *, driver_factory=None):
        self.config = config
        self._factory = driver_factory or _driver_factory
        self._driver = None

    def __enter__(self):
        if self._driver is not None:
            raise DatabaseError("operation_failed", "The Neo4j connection context is already open.")
        with _driver_errors():
            self._driver = self._factory(
                self.config.uri, auth=(self.config.username, self.config.password),
                connection_timeout=CONNECT_TIMEOUT, connection_acquisition_timeout=ACQUISITION_TIMEOUT,
                max_transaction_retry_time=0.0,
            )
        return self

    def __exit__(self, error_type, error, traceback):
        try:
            self.close()
        except DatabaseError:
            if error is None:
                raise

    def close(self):
        driver, self._driver = self._driver, None
        if driver is not None:
            with _driver_errors():
                driver.close()

    def _opened_driver(self):
        if self._driver is None:
            raise DatabaseError("operation_failed", "Open the Neo4j connection context first.")
        return self._driver

    def verify_connectivity(self):
        with _driver_errors():
            self._opened_driver().verify_connectivity()

    @contextmanager
    def session(self):
        with _driver_errors():
            with self._opened_driver().session(database=self.config.database) as session:
                yield session

    def execute_read(self, operation, *args, **kwargs):
        with self.session() as session:
            return session.execute_read(operation, *args, **kwargs)

    def execute_write(self, operation, *args, **kwargs):
        with self.session() as session:
            return session.execute_write(operation, *args, **kwargs)
