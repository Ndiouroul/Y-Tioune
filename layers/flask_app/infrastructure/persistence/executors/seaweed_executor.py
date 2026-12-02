from exceptions.exceptions import DomainException


class SeaweedExecutor:
    def __init__(self):
        pass

    def put_object(self, bucket_name, object_name, client=None, data=None,
                   length=None, content_type=None, **kwargs):
        try:
            body = data.read() if hasattr(data, "read") else data
            extra = {}
            if content_type:
                extra["ContentType"] = content_type
            client.put_object(
                Bucket=bucket_name,
                Key=object_name,
                Body=body,
                **extra,
            )
            return True
        except Exception as e:
            print(f"Erreur SeaweedFS Put: {e}")
            raise DomainException(f"Echec sauvegarde seaweed : {e}")

    def get_object(self, bucket_name, object_name, client=None):
        try:
            response = client.get_object(Bucket=bucket_name, Key=object_name)
            return response["Body"].read()
        except Exception as e:
            print(f"\u274c Erreur Ex\u00e9cuteur | Bucket: {bucket_name} | Key: {object_name}")
            raise e

    def remove_object(self, bucket_name, object_name, client=None):
        if client is None:
            client = getattr(self, "client", None)
        try:
            client.delete_object(Bucket=bucket_name, Key=object_name)
            return True
        except Exception as e:
            print(f"Erreur SeaweedFS Remove (Bucket: {bucket_name}, Key: {object_name}) : {repr(e)}")
            return False
