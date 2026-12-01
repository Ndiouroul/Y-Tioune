from confluent_kafka import Producer
import json
import os


class ProducerKafkaProcessingEra5:
    def __init__(self):
        self._PRODUCER_INSTANCE = None

    def get_kafka_producer(self):
        if self._PRODUCER_INSTANCE is None:
            bootstrap_servers = os.getenv("KAFKA_BOOTSTRAP_SERVERS", "localhost:19092")
            conf = {
                'bootstrap.servers': bootstrap_servers,
                'client.id': 'dash-ingestion-producer',
                'acks': 'all',
                'retries': 5,
                'linger.ms': 10,
                'compression.codec': 'snappy'
            }
            print(f"🚀 Initialisation unique du Producer Kafka sur : {bootstrap_servers}")
            self._PRODUCER_INSTANCE = Producer(conf)

        return self._PRODUCER_INSTANCE

    def _delivery_report(self, err, msg):
        if err is not None:
            print(f"❌ Échec de livraison du message dans Kafka : {err}")
        else:
            print(f"✅ Message livré avec succès au topic [{msg.topic()}] (Partition: {msg.partition()})")

    def send_kafka_event(self, topic: str, payload: dict, key: str = None):
        try:
            producer = self.get_kafka_producer()
            serialized_value = json.dumps(payload).encode('utf-8')
            serialized_key = key.encode('utf-8') if key else None
            producer.produce(
                topic=topic,
                value=serialized_value,
                key=serialized_key,
                callback=self._delivery_report
            )
            producer.poll(0)
        except Exception as e:
            print(f"💥 Erreur lors de la production de l'événement sur {topic} : {e}")
            raise e

    def flush_kafka(self):
        if self._PRODUCER_INSTANCE:  # ← plus de 'global', on utilise self
            print("⏳ Vidange des buffers du Producer Kafka avant l'arrêt...")
            self._PRODUCER_INSTANCE.flush(timeout=5.0)