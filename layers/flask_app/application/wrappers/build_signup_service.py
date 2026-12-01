from application.use_cases.signup import SignupService
from infrastructure.persistence.adapters.postgres_adapter import AdapterSignupPostgres
from infrastructure.persistence.adapters.arango_adapter import ArangoSaveAdmin
from infrastructure.persistence.executors.postgres_executor import PostgresExecutor
from infrastructure.persistence.executors.arango_executor import ArangoExecutor
from interface.controller.signup_controller import SignupController
from connexion import PostgresConfig, ArangoConfig


def init_signup_service():
    conn = PostgresConfig.create_connection()
    conn_no = ArangoConfig.create_connection()

    executor = PostgresExecutor()
    executor_no = ArangoExecutor()

    port_postgres = AdapterSignupPostgres(
        conn=conn,
        executor=executor
    )

    port_arango = ArangoSaveAdmin(
        conn_no = conn_no,
        executor=executor_no
    )

    service = SignupService(
        signup_port_postgres=port_postgres,
        signup_port_arango=port_arango
    )

    controller = SignupController(
        signup_service=service
    )

    return controller
