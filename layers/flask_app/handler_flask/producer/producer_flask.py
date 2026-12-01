from confluent_kafka import Producer
import json
import os

# Variable globale privée qui stockera l'unique instance du Producer
_PRODUCER_INSTANCE = None


class ProducerFlask:

    def get_kafka_producer(self):
        """
        Retourne l'instance unique du Producer (Pattern Singleton).
        Initialise la connexion uniquement au premier appel.
        """
        global _PRODUCER_INSTANCE

        if _PRODUCER_INSTANCE is None:
            # Récupère l'adresse (ex: reudpanda_broker:9092 dans Docker, ou localhost:19092 en local)
            bootstrap_servers = os.getenv("KAFKA_BOOTSTRAP_SERVERS", "localhost:19092")

            conf = {
                'bootstrap.servers': bootstrap_servers,
                'client.id': 'flask-ingestion-producer',
                'acks': 'all',  # Attend qe le broker confirme la persistance
                'retries': 5,  # Re-tente automatiquement si micro-coupure réseau

                # Optimisations de performance pour les flux IA de Dash :
                'linger.ms': 10,  # Attente de 10ms max pour regrouper les messages en paquets (batchs)
                'compression.codec': 'snappy'
                # Compresse les payloads JSON à la volée (léger sur le CPU, top pour le réseau)
            }

            print(f"🚀 Initialisation unique du Producer Kafka sur : {bootstrap_servers}")
            _PRODUCER_INSTANCE = Producer(conf)

        return _PRODUCER_INSTANCE


    def _delivery_report(self, err, msg):
        """
        Fonction de rappel (Callback) exécutée automatiquement dès que Redpanda
        a validé (ou rejeté) le message.
        """
        if err is not None:
            print(f"❌ Échec de livraison du message dans Kafka : {err}")
        else:
            print(f"✅ Message livré avec succès au topic [{msg.topic()}] (Partition: {msg.partition()})")


    def send_kafka_event(self, topic: str, payload: dict, key: str = None):
        """
        FONCTION UNIQUE À APPELER PARTOUT DANS TON CODE.
        Gère la sérialisation et l'envoi asynchrone sécurisé.
        """
        try:
            # Récupération du Singleton
            producer = self.get_kafka_producer()

            # 1. Sérialisation du dictionnaire en chaîne JSON encodée en bytes (comme ton ancien value_serializer)
            serialized_value = json.dumps(payload).encode('utf-8')
            serialized_key = key.encode('utf-8') if key else None

            # 2. Envoi non-bloquant vers le buffer interne de confluent-kafka
            producer.produce(
                topic=topic,
                value=serialized_value,
                key=serialized_key,
                callback=self._delivery_report  # Suivi de la bonne réception
            )

            # 3. Sert à déclencher immédiatement les callbacks des messages précédents (évite l'accumulation)
            producer.poll(0)

        except Exception as e:
            print(f"💥 Erreur lors de la production de l'événement sur {topic} : {e}")
            raise e


    def flush_kafka(self):
        """
        À appeler impérativement à la fermeture de ton application / conteneur.
        Force l'envoi de tous les messages restés dans le buffer mémoire.
        """
        global _PRODUCER_INSTANCE
        if _PRODUCER_INSTANCE:
            print("⏳ Vidange des buffers du Producer Kafka avant l'arrêt...")
            _PRODUCER_INSTANCE.flush(timeout=5.0)