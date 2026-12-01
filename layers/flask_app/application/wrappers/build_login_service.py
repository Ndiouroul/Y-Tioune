from application.use_cases.login import LoginService
from infrastructure.persistence.adapters.postgres_adapter import AdapterLogin
from infrastructure.persistence.executors.postgres_executor import PostgresExecutor
from interface.controller.login_controller import LoginController
from connexion import PostgresConfig


def init_login_service():
    conn = PostgresConfig.create_connection()

    executor = PostgresExecutor()

    port_postgres = AdapterLogin(
        conn=conn,
        executor=executor
    )

    service = LoginService(
        login_port=port_postgres
    )

    controller = LoginController(
        login_service=service
    )

    return controller
