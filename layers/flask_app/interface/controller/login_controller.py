from flask import jsonify, session, request
from exceptions.exceptions import DomainException, DomainExceptionPositive


class LoginController:
    def __init__(self, login_service):
        self.login_service = login_service

    def submit(self):
        f = request.form

        # 1. validation simple
        if not f.get('pseudo') or not f.get('pwd'):
            return jsonify({
                'success': False,
                'message': "Veuillez remplir tous les champs."
            })

        try:
            doc = {
                'pseudo': f.get('pseudo'),
                'pwd': f.get('pwd')
            }

            # 2. appel service
            res = self.login_service.submit_service(doc)

            # 3. session
            session['pseudo'] = res['pseudo']
            session['user_matricule'] = res['user_matricule']
            session['role'] = res['role']
            session['telephone'] = res['telephone']

            return jsonify({
                'success': True,
                'message': f"Bienvenue {res['pseudo']}"
            })

        except DomainException as e:
            return jsonify({
                'success': False,
                'message': str(e)
            })

        except DomainExceptionPositive as e:
            return jsonify({
                'success': True,
                'message': str(e)
            })

        except Exception as e:
            return jsonify({
                'success': False,
                'message': f"Erreur interne serveur: {e}"
            })