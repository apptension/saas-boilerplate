"""
Database connection lifecycle under ASGI.

The backend runs Django on uvicorn (ASGI). Sync ORM code runs in executor threads, and a
connection opened in such a thread stays open until something closes it. These tests count
the test database's client backends in pg_stat_activity, from a separate connection, to catch
connections left open by the HTTP and websocket paths.
"""

import asyncio
import json
import secrets
import runpy
import time

import psycopg2
import pytest
from asgiref.sync import sync_to_async
from asgiref.testing import ApplicationCommunicator
from django.db import connections

from apps.integrations.ai_assistant.consumer import AiAssistantConsumer

pytestmark = pytest.mark.django_db

REQUEST_COUNT = 5

TOKEN_AUTH_MUTATION = """
    mutation($input: ObtainTokenMutationInput!) {
      tokenAuth(input: $input) {
        access
      }
    }
"""


def _count_backends(db_name):
    # Django's own connection parameters (test database, OPTIONS included); the query excludes this probe.
    admin_conn = psycopg2.connect(**{**connections["default"].get_connection_params(), "connect_timeout": 2})
    try:
        with admin_conn.cursor() as cursor:
            cursor.execute(
                "SELECT count(*) FROM pg_stat_activity "
                "WHERE datname = %s AND backend_type = 'client backend' AND pid <> pg_backend_pid()",
                [db_name],
            )
            return cursor.fetchone()[0]
    finally:
        admin_conn.close()


def _wait_for_backends_at_most(db_name, limit, timeout=3.0):
    # A closed client connection leaves pg_stat_activity shortly after, not at once.
    deadline = time.monotonic() + timeout
    count = _count_backends(db_name)
    while count > limit and time.monotonic() < deadline:
        time.sleep(0.1)
        count = _count_backends(db_name)
    return count


@pytest.fixture
def aws_settings(monkeypatch, mocker):
    """config.settings as evaluated for the DB_CONNECTION (AWS RDS Proxy) branch."""
    mocker.patch("config.monitoring.init")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv(
        "DB_CONNECTION",
        json.dumps({"dbname": "backend", "username": "user", "password": "secret", "host": "db", "port": 5432}),
    )
    monkeypatch.setenv("DB_PROXY_ENDPOINT", "proxy.example.com")
    return runpy.run_module("config.settings", run_name="settings_under_test")


@pytest.fixture
def aws_conn_max_age(aws_settings, monkeypatch):
    # The test env may select the DATABASE_URL branch (DB_CONN_MAX_AGE defaults to 60), so connections
    # opened during the test take CONN_MAX_AGE from the AWS branch, whichever branch the test env uses.
    monkeypatch.setitem(
        connections.settings["default"], "CONN_MAX_AGE", aws_settings["DATABASES"]["default"]["CONN_MAX_AGE"]
    )


@pytest.fixture
def db_name():
    return connections["default"].settings_dict["NAME"]


@pytest.fixture
def baseline(db_name):
    # The test's own connection holds its transaction open, so it counts in the baseline.
    yield _count_backends(db_name)
    # Close whatever the shared executor thread still holds, so the count cannot carry over.
    asyncio.run(sync_to_async(connections.close_all, thread_sensitive=True)())


async def _post_graphql(application, body, client_ip):
    payload = json.dumps(body).encode()
    communicator = ApplicationCommunicator(
        application,
        {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": "POST",
            "scheme": "http",
            "path": "/api/graphql/",
            "raw_path": b"/api/graphql/",
            "query_string": b"",
            "headers": [
                (b"host", b"testserver"),
                (b"content-type", b"application/json"),
                (b"content-length", str(len(payload)).encode()),
            ],
            "client": (client_ip, 12345),
            "server": ("testserver", 80),
        },
    )
    await communicator.send_input({"type": "http.request", "body": payload, "more_body": False})
    start = await communicator.receive_output(timeout=10)
    response_body = b""
    while True:
        message = await communicator.receive_output(timeout=10)
        response_body += message.get("body", b"")
        if not message.get("more_body", False):
            break
    await communicator.wait(timeout=10)
    return start["status"], json.loads(response_body)


class TestAwsDatabaseSettings:
    """The DB_CONNECTION (AWS RDS Proxy) branch of config/settings.py."""

    def test_connections_are_not_persistent(self, aws_settings):
        assert aws_settings["DATABASES"]["default"]["CONN_MAX_AGE"] == 0

    def test_connect_times_out(self, aws_settings):
        assert aws_settings["DATABASES"]["default"]["OPTIONS"]["connect_timeout"] == 30

    def test_host_is_the_proxy_endpoint(self, aws_settings):
        assert aws_settings["DATABASES"]["default"]["HOST"] == "proxy.example.com"


@pytest.mark.usefixtures("aws_conn_max_age")
class TestHttpConnections:
    def test_requests_through_asgi_application_do_not_leave_connections_open(self, db_name, baseline):
        from config.asgi import application

        # The GraphQL view's anonymous throttle and tokenAuth's own limit both count per client IP in the shared
        # Redis cache, so repeated runs from one address would be throttled before the user lookup.
        client_ip = f"10.{secrets.randbelow(256)}.{secrets.randbelow(256)}.{secrets.randbelow(254) + 1}"

        async def send_requests():
            for _ in range(REQUEST_COUNT):
                # A failed login looks the user up in the database.
                status, body = await _post_graphql(
                    application,
                    {
                        "query": TOKEN_AUTH_MUTATION,
                        "variables": {"input": {"email": "nobody@example.com", "password": "wrong"}},
                    },
                    client_ip,
                )
                assert status == 200
                # The serializer raises no_active_account after the user lookup, so the request reached the
                # database. A schema or input error would fail earlier, with a different error.
                [error] = body["errors"]
                assert [e["code"] for e in error["extensions"]["non_field_errors"]] == ["no_active_account"]

        asyncio.run(send_requests())

        assert _wait_for_backends_at_most(db_name, baseline) <= baseline


@pytest.mark.usefixtures("aws_conn_max_age")
class TestWebsocketConnections:
    def test_validate_tenant_access_closes_its_connection(self, db_name, baseline, user, tenant_factory, mocker):
        logger = mocker.patch("apps.integrations.ai_assistant.consumer.logger")
        consumer = AiAssistantConsumer()
        consumer.user = user
        consumer.tenant_id = str(tenant_factory().id)

        # The user and tenant are uncommitted rows in the test's transaction. The query runs on the
        # executor thread's own connection, which cannot see them, so it runs and finds nothing.
        has_access = asyncio.run(consumer.validate_tenant_access())

        # validate_tenant_access also returns False when it fails, possibly before opening a connection,
        # and it logs the error then. No error means the query ran.
        logger.error.assert_not_called()
        assert has_access is False
        assert _wait_for_backends_at_most(db_name, baseline) <= baseline
