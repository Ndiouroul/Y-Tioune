from exceptions.exceptions import DomainException
from domaine.ports.postgres_port import PortLogin
from flask_socketio import SocketIO
from werkzeug.security import check_password_hash



class LoginService:
    def __init__(self, login_port: PortLogin):
        self.login_port = login_port

    def submit_service(self, doc):

        # 2. authentification
        user = self.login_port.login(doc['pseudo'])
        if user:
            if check_password_hash(user['password'], doc['pwd']):
                return user
            else:
                raise DomainException("Mot de passe incorrect !")

        raise DomainException("Utilisateur introuvable")


        print("EMIT scrapping")
        SocketIO.emit("scrapping", {
            "step": "Debut",
            "message": "Initialisation..."
        })


        return user
