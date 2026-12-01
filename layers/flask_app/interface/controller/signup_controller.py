from exceptions.exceptions import DomainException
from flask import jsonify, request
from interface.dtos.admin_dto import AdminDTO


class SignupController:
    def __init__(self, signup_service):
        self.signup_service = signup_service

    def submit(self):
        f = request.form
        champs = ('nom', 'prenom', 'email', 'pseudo', 'pwd1', 'pwd2')
        missing = [element for element in champs if not f.get(element)]
        if missing:
            return jsonify({
                'success': False,
                # 'message': f"Ces champs sont obligatoires: {', '.join(missing)}"
                'message': "Veuillez renseigner tous les champs obligatoires."
            })

        odt_owner = AdminDTO(
            nom=f.get('nom'),
            prenom=f.get('prenom'),
            email=f.get('email'),
            pseudo=f.get('pseudo'),
            pwd1=f.get('pwd1'),
            pwd2=f.get('pwd2'),
            role="admin",
        )

        try:
            res = self.signup_service.submit(odt_owner)
            if res:
                return jsonify({
                    'success': True,
                    'message': 'Inscription effectuee avec success !'
                })
        except DomainException as e:
            return jsonify({
                'success': False,
                'message': f"{str(e)}"
            })
        except Exception as e:
            raise DomainException(f"Erreur : {e}")