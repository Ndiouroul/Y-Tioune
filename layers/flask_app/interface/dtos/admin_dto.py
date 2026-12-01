from dataclasses import dataclass


@dataclass
class AdminDTO:
    nom: str
    prenom: str
    email: str
    pseudo: str
    pwd1: str
    pwd2: str
    role: str

    def full_name(self) -> str:
        return f"{self.nom} {self.prenom}"