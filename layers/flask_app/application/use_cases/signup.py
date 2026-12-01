import time
import uuid
from exceptions.exceptions import DomainException
from domaine.entities.admin import Admin
from interface.dtos.admin_dto import AdminDTO
from domaine.ports.postgres_port import PortPotsgresSignup
from domaine.ports.arango_port import PortArangoSignup
from werkzeug.security import generate_password_hash


class SignupService:

    def __init__(self, signup_port_postgres: PortPotsgresSignup, signup_port_arango: PortArangoSignup):
        self.signup_port_postgres = signup_port_postgres
        self.signup_port_arango = signup_port_arango

        self.user_matricule = f"user-{uuid.uuid4().hex[:10]}-{int(time.time())}"

    def submit(self, dto: AdminDTO):

        # 1. validation métier
        owner = Admin(
            nom=dto.nom,
            prenom=dto.prenom,
            email=dto.email,
            pseudo=dto.pseudo,
            pwd1=dto.pwd1,
            pwd2=dto.pwd2,
            role="admin",
        )

        owner.valider()

        doc = {k: v for k, v in owner.__dict__.items() if not k.startswith('_')}
        doc['matricule'] = self.user_matricule


        # 2. check duplication (Postgres)
        owner_check = self.signup_port_postgres.check_admin(owner.email, owner.pseudo)

        if owner_check:
            if owner_check['email'] == doc['email']:
                message = "Cette adresse email"
            else:
                message = "Ce pseudo"

            raise DomainException(
                f"{message} est déjà associé à un compte existant."
            )

        doc['pwd'] = generate_password_hash(doc['pwd1'])

        # 3. save Postgres
        self.signup_port_postgres.signup(doc)

        # 4. save Arango (graph_train / profil)
        doc2 = {k:v for k,v in doc.items() if not k.startswith("pwd")}
        self.signup_port_arango.insert_admin(doc2)

        return {
            "user_matricule": self.user_matricule,
            "status": "created"
        }