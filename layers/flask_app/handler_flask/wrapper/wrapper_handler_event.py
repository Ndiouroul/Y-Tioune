import json


class WrapperHandlerEvent:
    def __init__(self):
        pass
    def process_sending_event_to_front(self, payload, socket):
        try:
            payload_clean = json.loads(json.dumps(payload, ensure_ascii=False))
            socket.emit(
                "back-working-events-tracking",
                payload_clean,
                namespace="/"
            )
            print("🚀 Event envoyé avec succès !")

        except Exception as e:
            print(f"Erreur emit socket : {e}")
