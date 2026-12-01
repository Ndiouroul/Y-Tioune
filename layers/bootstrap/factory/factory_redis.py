import redis


class RedisFactory:
    """
    Factory for Redis connections.
    """

    @staticmethod
    def create_client(config):
        """
        Create Redis client.
        """

        client = redis.Redis(
            host=config.host,
            port=config.port,
            db=config.db,
            password=config.password,
            decode_responses=True
        )

        # simple health check
        client.ping()

        return client