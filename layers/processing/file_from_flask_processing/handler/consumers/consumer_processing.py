from confluent_kafka import Consumer, KafkaError, KafkaException
import json
import os
from file_from_flask_processing.handler.event_router import RouterEventKafkaProcessing


class ConsumerKafkaProcessing:
    def run_multi_topic_consumer_check_finished_torrent_downlodding(self):
        router = RouterEventKafkaProcessing()
        # Récupération dynamique du broker (redpanda_broker:9092 dans Docker ou localhost:19092 en local)
        bootstrap_servers = os.getenv("KAFKA_BOOTSTRAP_SERVERS", "localhost:19092")

        conf = {
            'bootstrap.servers': bootstrap_servers,
            'group.id': "dash-ingestion-cluster-from-flask-to-processing",
            'auto.offset.reset': 'earliest',
            'enable.auto.commit': False  # Commit manuel pour valider l'Event Sourcing
        }

        consumer = Consumer(conf)

        # Topics à écouter en simultané
        topics_to_listen = [
            "ingestion-uploaded-via-flask"
        ]
        consumer.subscribe(topics_to_listen)

        print(f"📡 Consumer connecté ({bootstrap_servers}). Écoute simultanée de : {topics_to_listen}")

        try:
            while True:
                # Récupère le message (attente maximale de 1.0 seconde)
                msg = consumer.poll(timeout=1.0)

                if msg is None:
                    continue

                if msg.error():
                    # Case 1 : Fin de la partition (normal, on continue d'attendre)
                    if msg.error().code() == KafkaError._PARTITION_EOF:
                        continue

                    # Case 2 : Le topic est en cours de création par Redpanda
                    elif msg.error().code() == KafkaError.UNKNOWN_TOPIC_OR_PART:
                        print(
                            f"⏳ Un topic n'est pas encore totalement initialisé par Redpanda, attente au prochain cycle...: {msg.topic()}")
                        continue

                    # Case 3 : Erreur critique, on lève une exception
                    else:
                        print(f"❌ Erreur Kafka critique: {msg.error()}")
                        raise KafkaException(msg.error())

                # 💡 Extraction du TOPIC d'origine du message
                origin_topic = msg.topic()

                try:
                    # Décodage sécurisé du payload JSON
                    payload = json.loads(msg.value().decode('utf-8'))
                    print(f"📥 [Topic: {origin_topic}] Nouveau message reçu !")

                    # Injection du topic ET du payload dans ton routeur d'aiguillage
                    router.router_event_kafka(topic=origin_topic, payload=payload)

                    # ✅ Validation (Commit) manuelle uniquement après succès du traitement
                    consumer.commit(asynchronous=False)

                except json.JSONDecodeError:
                    print(f"💥 Payload invalide reçu sur {origin_topic} (Impossible de décoder le JSON)")
                    # On commit pour éviter de bloquer indéfiniment la file sur un message corrompu
                    consumer.commit(asynchronous=False)

                except Exception as e:
                    print(f"💥 Erreur de traitement applicatif sur le topic {origin_topic}: {e}")
                    # En production Dash, tu pourras envoyer ce message dans un topic DLQ (Dead Letter Queue) ici.
                    # Pour l'instant, on ne fait pas de commit pour pouvoir retenter le traitement au redémarrage.

        except KeyboardInterrupt:
            print("🛑 Arrêt du consumer demandé par l'utilisateur...")
        finally:
            # Fermeture propre du lien pour libérer les ressources et rééquilibrer le cluster Redpanda
            consumer.close()
            print("🔌 Connexion du Consumer fermée proprement.")

    def run_topic_consumer_processing_text_file_from_flask(self):
        router = RouterEventKafkaProcessing()
        # Récupération dynamique du broker (redpanda_broker:9092 dans Docker ou localhost:19092 en local)
        bootstrap_servers = os.getenv("KAFKA_BOOTSTRAP_SERVERS", "localhost:19092")

        conf = {
            'bootstrap.servers': bootstrap_servers,
            'group.id': "dash-ingestion-cluster-from-flask-to-processing",
            'auto.offset.reset': 'earliest',
            'enable.auto.commit': False  # Commit manuel pour valider l'Event Sourcing
        }

        consumer = Consumer(conf)

        # Topics à écouter en simultané
        topics_to_listen = [
            "start-processing-text-file-from-flask"
        ]
        consumer.subscribe(topics_to_listen)

        print(f"📡 Consumer connecté ({bootstrap_servers}). Écoute simultanée de : {topics_to_listen}")

        try:
            while True:
                # Récupère le message (attente maximale de 1.0 seconde)
                msg = consumer.poll(timeout=1.0)

                if msg is None:
                    continue

                if msg.error():
                    # Case 1 : Fin de la partition (normal, on continue d'attendre)
                    if msg.error().code() == KafkaError._PARTITION_EOF:
                        continue

                    # Case 2 : Le topic est en cours de création par Redpanda
                    elif msg.error().code() == KafkaError.UNKNOWN_TOPIC_OR_PART:
                        print(
                            f"⏳ Un topic n'est pas encore totalement initialisé par Redpanda, attente au prochain cycle...: {msg.topic()}")
                        continue

                    # Case 3 : Erreur critique, on lève une exception
                    else:
                        print(f"❌ Erreur Kafka critique: {msg.error()}")
                        raise KafkaException(msg.error())

                # 💡 Extraction du TOPIC d'origine du message
                origin_topic = msg.topic()

                try:
                    # Décodage sécurisé du payload JSON
                    payload = json.loads(msg.value().decode('utf-8'))
                    print(f"📥 [Topic: {origin_topic}] Nouveau message reçu !")

                    # Injection du topic ET du payload dans ton routeur d'aiguillage
                    router.router_event_kafka(topic=origin_topic, payload=payload)

                    # ✅ Validation (Commit) manuelle uniquement après succès du traitement
                    consumer.commit(asynchronous=False)

                except json.JSONDecodeError:
                    print(f"💥 Payload invalide reçu sur {origin_topic} (Impossible de décoder le JSON)")
                    # On commit pour éviter de bloquer indéfiniment la file sur un message corrompu
                    consumer.commit(asynchronous=False)

                except Exception as e:
                    print(f"💥 Erreur de traitement applicatif sur le topic {origin_topic}: {e}")
                    # En production Dash, tu pourras envoyer ce message dans un topic DLQ (Dead Letter Queue) ici.
                    # Pour l'instant, on ne fait pas de commit pour pouvoir retenter le traitement au redémarrage.

        except KeyboardInterrupt:
            print("🛑 Arrêt du consumer demandé par l'utilisateur...")
        finally:
            # Fermeture propre du lien pour libérer les ressources et rééquilibrer le cluster Redpanda
            consumer.close()
            print("🔌 Connexion du Consumer fermée proprement.")

    def run_topic_consumer_processing_video_file_from_flask(self):
        router = RouterEventKafkaProcessing()
        # Récupération dynamique du broker (redpanda_broker:9092 dans Docker ou localhost:19092 en local)
        bootstrap_servers = os.getenv("KAFKA_BOOTSTRAP_SERVERS", "localhost:19092")

        conf = {
            'bootstrap.servers': bootstrap_servers,
            'group.id': "dash-ingestion-cluster-from-flask-to-processing",
            'auto.offset.reset': 'earliest',
            'enable.auto.commit': False  # Commit manuel pour valider l'Event Sourcing
        }

        consumer = Consumer(conf)

        # Topics à écouter en simultané
        topics_to_listen = [
            "start-processing-video-file-from-flask"
        ]
        consumer.subscribe(topics_to_listen)

        print(f"📡 Consumer connecté ({bootstrap_servers}). Écoute simultanée de : {topics_to_listen}")

        try:
            while True:
                # Récupère le message (attente maximale de 1.0 seconde)
                msg = consumer.poll(timeout=1.0)

                if msg is None:
                    continue

                if msg.error():
                    # Case 1 : Fin de la partition (normal, on continue d'attendre)
                    if msg.error().code() == KafkaError._PARTITION_EOF:
                        continue

                    # Case 2 : Le topic est en cours de création par Redpanda
                    elif msg.error().code() == KafkaError.UNKNOWN_TOPIC_OR_PART:
                        print(
                            f"⏳ Un topic n'est pas encore totalement initialisé par Redpanda, attente au prochain cycle...: {msg.topic()}")
                        continue

                    # Case 3 : Erreur critique, on lève une exception
                    else:
                        print(f"❌ Erreur Kafka critique: {msg.error()}")
                        raise KafkaException(msg.error())

                # 💡 Extraction du TOPIC d'origine du message
                origin_topic = msg.topic()

                try:
                    # Décodage sécurisé du payload JSON
                    payload = json.loads(msg.value().decode('utf-8'))
                    print(f"📥 [Topic: {origin_topic}] Nouveau message reçu !")

                    # Injection du topic ET du payload dans ton routeur d'aiguillage
                    router.router_event_kafka(topic=origin_topic, payload=payload)

                    # ✅ Validation (Commit) manuelle uniquement après succès du traitement
                    consumer.commit(asynchronous=False)

                except json.JSONDecodeError:
                    print(f"💥 Payload invalide reçu sur {origin_topic} (Impossible de décoder le JSON)")
                    # On commit pour éviter de bloquer indéfiniment la file sur un message corrompu
                    consumer.commit(asynchronous=False)

                except Exception as e:
                    print(f"💥 Erreur de traitement applicatif sur le topic {origin_topic}: {e}")
                    # En production Dash, tu pourras envoyer ce message dans un topic DLQ (Dead Letter Queue) ici.
                    # Pour l'instant, on ne fait pas de commit pour pouvoir retenter le traitement au redémarrage.

        except KeyboardInterrupt:
            print("🛑 Arrêt du consumer demandé par l'utilisateur...")
        finally:
            # Fermeture propre du lien pour libérer les ressources et rééquilibrer le cluster Redpanda
            consumer.close()
            print("🔌 Connexion du Consumer fermée proprement.")

    def run_topic_consumer_processed_text_pdf(self):
        router = RouterEventKafkaProcessing()
        # Récupération dynamique du broker (redpanda_broker:9092 dans Docker ou localhost:19092 en local)
        bootstrap_servers = os.getenv("KAFKA_BOOTSTRAP_SERVERS", "localhost:19092")

        conf = {
            'bootstrap.servers': bootstrap_servers,
            'group.id': "dash-ingestion-cluster-from-flask-to-processing",
            'auto.offset.reset': 'earliest',
            'enable.auto.commit': False  # Commit manuel pour valider l'Event Sourcing
        }

        consumer = Consumer(conf)

        # Topics à écouter en simultané
        topics_to_listen = [
            "this-is-text-proccessed-to-train"
        ]
        consumer.subscribe(topics_to_listen)

        print(f"📡 Consumer connecté ({bootstrap_servers}). Écoute simultanée de : {topics_to_listen}")

        try:
            while True:
                # Récupère le message (attente maximale de 1.0 seconde)
                msg = consumer.poll(timeout=1.0)

                if msg is None:
                    continue

                if msg.error():
                    # Case 1 : Fin de la partition (normal, on continue d'attendre)
                    if msg.error().code() == KafkaError._PARTITION_EOF:
                        continue

                    # Case 2 : Le topic est en cours de création par Redpanda
                    elif msg.error().code() == KafkaError.UNKNOWN_TOPIC_OR_PART:
                        print(
                            f"⏳ Un topic n'est pas encore totalement initialisé par Redpanda, attente au prochain cycle...: {msg.topic()}")
                        continue

                    # Case 3 : Erreur critique, on lève une exception
                    else:
                        print(f"❌ Erreur Kafka critique: {msg.error()}")
                        raise KafkaException(msg.error())

                # 💡 Extraction du TOPIC d'origine du message
                origin_topic = msg.topic()

                try:
                    # Décodage sécurisé du payload JSON
                    payload = json.loads(msg.value().decode('utf-8'))
                    print(f"📥 [Topic: {origin_topic}] Nouveau message reçu !")

                    # Injection du topic ET du payload dans ton routeur d'aiguillage
                    router.router_event_kafka(topic=origin_topic, payload=payload)

                    # ✅ Validation (Commit) manuelle uniquement après succès du traitement
                    consumer.commit(asynchronous=False)

                except json.JSONDecodeError:
                    print(f"💥 Payload invalide reçu sur {origin_topic} (Impossible de décoder le JSON)")
                    # On commit pour éviter de bloquer indéfiniment la file sur un message corrompu
                    consumer.commit(asynchronous=False)

                except Exception as e:
                    print(f"💥 Erreur de traitement applicatif sur le topic {origin_topic}: {e}")
                    # En production Dash, tu pourras envoyer ce message dans un topic DLQ (Dead Letter Queue) ici.
                    # Pour l'instant, on ne fait pas de commit pour pouvoir retenter le traitement au redémarrage.

        except KeyboardInterrupt:
            print("🛑 Arrêt du consumer demandé par l'utilisateur...")
        finally:
            # Fermeture propre du lien pour libérer les ressources et rééquilibrer le cluster Redpanda
            consumer.close()
            print("🔌 Connexion du Consumer fermée proprement.")




