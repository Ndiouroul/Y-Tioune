from domaine.ports.arango_port import PortArangoSignup


class ArangoSaveAdmin(PortArangoSignup):
    def __init__(self, conn_no, executor):
        self.conn_no = conn_no
        self.executor = executor

    def insert_admin(self, doc):
        query = "INSERT @doc INTO users"
        params = {"doc": doc}

        try:
            res =self.executor.fetch(query, params, self.conn_no)
            return res
        except Exception as e:
            print(f"Erreur insertion arango : {e}")


