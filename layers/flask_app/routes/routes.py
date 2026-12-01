from flask import (Blueprint, render_template, session, redirect, url_for,
                   request, jsonify, send_from_directory)
import os
from application.wrappers.build_login_service import init_login_service
from application.wrappers.build_signup_service import init_signup_service
from application.wrappers.build_ingestion_service import init_ingestion_service
from tools.decorateurs.active_session import login_required


route_blueprint = Blueprint('main', __name__)
storage_path = os.getenv('STORAGE_PATH')


# --- ACCUEIL & AUTHENTIFICATION ---


@route_blueprint.route("/ingestion", methods=["POST"])
def converse_new_data():
    controller = init_ingestion_service()
    return controller.controller_getting_file_ingestion()


@route_blueprint.route('/', methods=['GET'])
def index():
    return render_template('index.html')


@route_blueprint.route('/login', methods=['GET'])
def login():
    return render_template('login.html')


@route_blueprint.route('/dashboard', methods=['GET'])
@login_required
def dashboard():
    return render_template('dashboard/dashboard-index.html')


@route_blueprint.route('/inscription', methods=['GET'])
def signup():
    return render_template('signup.html')


@route_blueprint.route('/send-link-recovery', methods=['GET'])
def send_link_recovery():
    return render_template('password/send_recovery_link.html')


@route_blueprint.route('/logout')
def logout():
    session.clear()
    response = redirect(url_for('main.login'))
    response.delete_cookie('session')
    return response


@route_blueprint.route('/app/storage/<folder>/<filename>')
def serve_storage_file(folder, filename):
    storage_path = os.getenv('STORAGE_PATH')
    full_path = os.path.join(storage_path, folder)
    return send_from_directory(full_path, filename)

# Request to Controllers


@route_blueprint.route("/connexion/submit", methods=["POST"])
def login_submit():
    controller = init_login_service()
    return controller.submit()


@route_blueprint.route("/inscription/submit", methods=["POST"])
def signup_submit():
    controller = init_signup_service()
    return controller.submit()
