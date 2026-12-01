from handler_flask.wrapper.wrapper_handler_event import WrapperHandlerEvent



class RouterEventKafkaFlask:
    def __init__(self, topic, payload, socket):
        self.topic = topic
        self.payload = payload
        self.socket = socket
        self.wrapper = WrapperHandlerEvent()

    def router_event_kafka(self):
        if self.topic.endswith('-sio'):
            self.wrapper.process_sending_event_to_front(self.payload, self.socket)


