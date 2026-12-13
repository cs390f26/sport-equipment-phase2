"""Concurrent borrows and returns against MySQL.

Each thread uses its own connection, matching two Gunicorn workers or two EC2
instances writing to one database. The module skips when MySQL from .env is
unreachable. Rows created here are removed afterward.
"""

import secrets
import threading
import time

import pymysql
import pytest

from equipment.db import DatabaseUnavailableError, EquipmentStorage
from equipment.locker import ConflictError, LockerApp, NotFoundError
from equipment.settings import ensure_settings
from equipment.types import EquipmentData


@pytest.fixture(scope="module")
def mysql_locker():
    """One MySQL-backed locker, or a skip when that database is down."""
    try:
        settings = ensure_settings()
    except RuntimeError as exc:
        pytest.skip(str(exc))

    storage = EquipmentStorage.from_settings(settings)
    try:
        storage.ping()
    except DatabaseUnavailableError as exc:
        storage.close()
        pytest.skip(f"MySQL is not available: {exc}")

    locker = _MysqlLocker(storage, settings)
    yield locker
    locker.close()


def test_two_borrows_of_the_last_unit_store_one_ticket(mysql_locker):
    equipment = mysql_locker.add_equipment(total=1)
    outcomes = _run_together(
        [
            lambda: mysql_locker.app.create_ticket("Alex", 1, equipment.equipment_id),
            lambda: mysql_locker.app.create_ticket("Blair", 1, equipment.equipment_id),
        ]
    )

    _assert_one_success(outcomes, ConflictError)
    _assert_stock(mysql_locker, equipment.equipment_id, total=1, borrowed=1)


def test_two_borrows_cannot_take_more_than_total(mysql_locker):
    equipment = mysql_locker.add_equipment(total=5)
    outcomes = _run_together(
        [
            lambda: mysql_locker.app.create_ticket("Alex", 3, equipment.equipment_id),
            lambda: mysql_locker.app.create_ticket("Blair", 3, equipment.equipment_id),
        ]
    )

    _assert_one_success(outcomes, ConflictError)
    _assert_stock(mysql_locker, equipment.equipment_id, total=5, borrowed=3)


@pytest.mark.parametrize(
    ("total", "already_taken", "requested"),
    [(1, 1, 1), (5, 3, 3)],
)
def test_borrow_conflicts_when_locked_stock_is_taken(
    mysql_locker, total, already_taken, requested
):
    """Hold the equipment row, take the stock, then let the other borrow proceed.

    The borrow must wait on that row and then conflict. One ticket remains.
    """
    equipment = mysql_locker.add_equipment(total=total)
    done = {}
    borrower = threading.Thread(
        target=_attempt,
        args=(
            lambda: mysql_locker.app.create_ticket(
                "Blair", requested, equipment.equipment_id
            ),
            done,
        ),
        daemon=True,
    )
    connection = _connect(mysql_locker.settings)
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT total FROM Equipment WHERE equipmentId = %s FOR UPDATE",
                (equipment.equipment_id,),
            )
            assert cursor.fetchone()["total"] == total
        borrower.start()
        _wait_until_borrow_blocks(connection, done)
        _insert_ticket(connection, equipment.equipment_id, already_taken)
        connection.commit()
    finally:
        _release(connection)
        borrower.join(timeout=5)

    assert not borrower.is_alive()
    assert isinstance(done.get("error"), ConflictError)
    _assert_stock(
        mysql_locker,
        equipment.equipment_id,
        total=total,
        borrowed=already_taken,
    )


def test_concurrent_borrows_receive_different_ticket_ids(mysql_locker):
    equipment = mysql_locker.add_equipment(total=2)
    outcomes = _run_together(
        [
            lambda: mysql_locker.app.create_ticket("Alex", 1, equipment.equipment_id),
            lambda: mysql_locker.app.create_ticket("Blair", 1, equipment.equipment_id),
        ]
    )

    tickets = _values(outcomes)
    assert _errors(outcomes) == []
    assert len(tickets) == 2
    assert tickets[0].ticket_id != tickets[1].ticket_id
    _assert_stock(mysql_locker, equipment.equipment_id, total=2, borrowed=2)


def test_borrow_and_return_stay_within_total(mysql_locker):
    equipment = mysql_locker.add_equipment(total=1)
    ticket = mysql_locker.app.create_ticket("Alex", 1, equipment.equipment_id)
    outcomes = _run_together(
        [
            lambda: mysql_locker.app.return_ticket(ticket.ticket_id),
            lambda: mysql_locker.app.create_ticket("Blair", 1, equipment.equipment_id),
        ]
    )

    for error in _errors(outcomes):
        assert isinstance(error, (ConflictError, NotFoundError))
    borrowed = _borrowed(mysql_locker, equipment.equipment_id)
    assert borrowed <= equipment.total
    assert borrowed in (0, 1)


def test_two_returns_of_the_same_ticket(mysql_locker):
    equipment = mysql_locker.add_equipment(total=1)
    ticket = mysql_locker.app.create_ticket("Alex", 1, equipment.equipment_id)
    outcomes = _run_together(
        [
            lambda: mysql_locker.app.return_ticket(ticket.ticket_id),
            lambda: mysql_locker.app.return_ticket(ticket.ticket_id),
        ]
    )

    assert len(_values(outcomes)) == 1
    assert len(_errors(outcomes)) == 1
    assert isinstance(_errors(outcomes)[0], NotFoundError)
    _assert_stock(mysql_locker, equipment.equipment_id, total=1, borrowed=0)


def test_two_returns_of_different_tickets(mysql_locker):
    equipment = mysql_locker.add_equipment(total=2)
    first = mysql_locker.app.create_ticket("Alex", 1, equipment.equipment_id)
    second = mysql_locker.app.create_ticket("Blair", 1, equipment.equipment_id)
    outcomes = _run_together(
        [
            lambda: mysql_locker.app.return_ticket(first.ticket_id),
            lambda: mysql_locker.app.return_ticket(second.ticket_id),
        ]
    )

    assert _errors(outcomes) == []
    assert len(_values(outcomes)) == 2
    _assert_stock(mysql_locker, equipment.equipment_id, total=2, borrowed=0)


def test_two_adds_of_the_same_name_store_two_items(mysql_locker):
    outcomes = _run_together(
        [
            lambda: _add(mysql_locker, "shoe", 2),
            lambda: _add(mysql_locker, "shoe", 4),
        ]
    )

    created = _values(outcomes)
    assert _errors(outcomes) == []
    assert len(created) == 2
    assert created[0].equipment_id != created[1].equipment_id
    assert {item.item_name for item in created} == {"shoe"}


def test_simultaneous_shoe_and_Shoe_are_different_items(mysql_locker):
    outcomes = _run_together(
        [
            lambda: _add(mysql_locker, "shoe", 2),
            lambda: _add(mysql_locker, "Shoe", 2),
        ]
    )

    created = _values(outcomes)
    assert _errors(outcomes) == []
    assert len(created) == 2
    assert {item.item_name for item in created} == {"shoe", "Shoe"}


class _MysqlLocker:
    """Tracks equipment rows this module inserts so they can be deleted."""

    def __init__(self, storage, settings):
        self.storage = storage
        self.settings = settings
        self.app = LockerApp(storage)
        self.created = []

    def add_equipment(self, total, name="Concurrent gear"):
        equipment = EquipmentData(
            equipment_id=secrets.token_hex(4),
            item_name=name,
            total=total,
        )
        self.storage.add_equipment(equipment)
        self.created.append(equipment.equipment_id)
        return equipment

    def close(self):
        for equipment_id in self.created:
            self.storage._execute(
                "DELETE FROM Ticket WHERE equipmentId = %s",
                (equipment_id,),
                commit=True,
            )
            self.storage._execute(
                "DELETE FROM Equipment WHERE equipmentId = %s",
                (equipment_id,),
                commit=True,
            )
        self.storage.close()


def _run_together(calls):
    """Run each call on its own thread, starting them together."""
    barrier = threading.Barrier(len(calls))
    outcomes = [None] * len(calls)

    def worker(index, fn):
        try:
            barrier.wait(timeout=5)
        except threading.BrokenBarrierError as exc:
            outcomes[index] = ("error", exc)
            return
        _attempt(fn, outcomes, index)

    threads = [
        threading.Thread(target=worker, args=(index, fn))
        for index, fn in enumerate(calls)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10)
    assert all(not thread.is_alive() for thread in threads)
    assert all(outcome is not None for outcome in outcomes)
    return outcomes


def _attempt(fn, destination, index=None):
    try:
        value = fn()
    except Exception as exc:  # noqa: BLE001 - keep a thread failure on the outcome list
        result = ("error", exc)
    else:
        result = ("ok", value)
    if index is None:
        destination["error" if result[0] == "error" else "result"] = result[1]
        destination["kind"] = result[0]
    else:
        destination[index] = result


def _add(locker, name, total):
    created = locker.app.add_equipment(name, total)
    locker.created.append(created.equipment_id)
    return created


def _assert_one_success(outcomes, error_type):
    assert len(_values(outcomes)) == 1
    errors = _errors(outcomes)
    assert len(errors) == 1
    assert isinstance(errors[0], error_type)


def _values(outcomes):
    return [value for kind, value in outcomes if kind == "ok"]


def _errors(outcomes):
    return [value for kind, value in outcomes if kind == "error"]


def _borrowed(locker, equipment_id):
    tickets = locker.storage.list_tickets(equipment_id)
    return sum(ticket.quantity for ticket in tickets)


def _assert_stock(locker, equipment_id, total, borrowed):
    assert _borrowed(locker, equipment_id) == borrowed
    view = next(
        item
        for item in locker.app.list_equipment()
        if item.equipment_id == equipment_id
    )
    assert view.total == total
    assert view.available == total - borrowed


def _connect(settings):
    return pymysql.connect(
        host=settings["MYSQL_HOST"],
        port=int(settings["MYSQL_PORT"]),
        user=settings["MYSQL_USER"],
        password=settings["MYSQL_PASSWORD"],
        database=settings["MYSQL_DATABASE"],
        cursorclass=pymysql.cursors.DictCursor,
        autocommit=False,
        connect_timeout=3,
        charset="utf8mb4",
    )


def _insert_ticket(connection, equipment_id, quantity):
    with connection.cursor() as cursor:
        cursor.execute(
            """
            INSERT INTO Ticket
                (ticketId, createdAt, name, quantity, equipmentId)
            VALUES (%s, %s, %s, %s, %s)
            """,
            (
                secrets.token_hex(4),
                "2026-01-01T00:00:00.000Z",
                "Held",
                quantity,
                equipment_id,
            ),
        )


def _wait_until_borrow_blocks(connection, done, timeout=5):
    """Return once the borrow is waiting on the held equipment row."""
    deadline = time.monotonic() + timeout
    lock_waits_unavailable = False
    while time.monotonic() < deadline:
        if done:
            raise AssertionError(f"borrow finished while the row was locked: {done}")
        if not lock_waits_unavailable:
            waiting = _lock_wait_count(connection)
            if waiting is None:
                lock_waits_unavailable = True
            elif waiting >= 1:
                return
        elif not done:
            time.sleep(0.5)
            if done:
                raise AssertionError(
                    f"borrow finished while the row was locked: {done}"
                )
            return
        time.sleep(0.05)
    raise AssertionError("borrow never waited on the equipment row lock")


def _lock_wait_count(connection):
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT COUNT(*) AS waiting FROM performance_schema.data_lock_waits"
            )
            return int(cursor.fetchone()["waiting"])
    except pymysql.MySQLError:
        return None


def _release(connection):
    try:
        connection.rollback()
    except pymysql.MySQLError:
        pass
    connection.close()
