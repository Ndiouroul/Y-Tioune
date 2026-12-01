import os


class RedisConfig:
    """
    Configuration Redis (no side effects).
    """

    def __init__(self):

        self.host = os.getenv("REDIS_HOST", "redis")
        self.port = int(os.getenv("REDIS_PORT", "6379"))
        self.db = int(os.getenv("REDIS_DB", "0"))
        self.password = os.getenv("REDIS_PASSWORD")

        self._validate()

    def _validate(self):

        if not self.host:
            raise ValueError("REDIS_HOST is missing")

        if not self.port:
            raise ValueError("REDIS_PORT is missing")

        if self.db is None:
            raise ValueError("REDIS_DB is missing")

        if not self.password:
            raise ValueError("REDIS_PASSWORD is missing")

    def __repr__(self):

        return f"<RedisConfig host={self.host} db={self.db}>"