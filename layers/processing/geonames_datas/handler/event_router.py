from geonames_datas.handler.wrapper.wrapper_geonames_processing import WrapperGeonamesProcessingData


class EventRouterProcessingGeonames:
    def __init__(self):
        self.wrapper = WrapperGeonamesProcessingData()

    def router_event_kafka(self, topic, payload):
        if topic == "downloading-geonames-data-SN-complete":
            wrapper_out = self.wrapper.init_geonames_processing()
            wrapper_out.service_geonames_processing()
