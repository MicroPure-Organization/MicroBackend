"""MicroPure member accounts: the routes the MicroFrontend login, sign-up, profile and settings pages call.

The contract is in MicroFrontend's _projects/systems/micropure/README.md ("Member accounts").
"""
import re

from flask import Blueprint, g
from flask_restful import Api, Resource
from sqlalchemy import func

from api.authorize import token_required
from api.request_body import json_object
from api.user import UserAPI
from model import account_types
from model.micropure import QUIZ, MicropureProfile, check_answers, read_member
from model.user import PASSWORD_RULE, User, meets_password_rule

micropure_api = Blueprint('micropure_api', __name__, url_prefix='/api')
api = Api(micropure_api)

_UID = re.compile(r'[A-Za-z0-9._-]{3,40}')


def _clean_name(value):
    """(name, error) with the same limits as the form."""
    name = value.strip() if isinstance(value, str) else ''
    if not 2 <= len(name) <= 100:
        return None, 'Name must be 2 to 100 characters'
    return name, None


class MicropureAPI:
    class _Login(Resource):
        def get(self):
            """Lets the pages confirm this is the MicroPure server before they send a password."""
            return {
                'service': 'micropure-accounts',
                'status': 'ready',
                'accounts_available': User.query.filter_by(active=True).first() is not None,
            }

        def post(self):
            """Sign in: the same check and cookie as POST /api/authenticate."""
            body = json_object()
            if not all(isinstance(body.get(key), str) and body[key] for key in ('uid', 'password')):
                return {'message': 'Enter your username and password'}, 400
            return UserAPI._Security().post()

        @token_required()
        def delete(self):
            """Sign out: the same as DELETE /api/authenticate."""
            return UserAPI._Security().delete()

    class _Signup(Resource):
        def post(self):
            """Create a member. Anyone can, so the account gets the Member role, which can make only the
            requests listed for it in account_types.json."""
            body = json_object()
            name, error = _clean_name(body.get('name'))
            if error:
                return {'message': error}, 400
            uid = body.get('uid')
            if not isinstance(uid, str) or not _UID.fullmatch(uid):
                return {'message': 'Username must be 3-40 letters, numbers, dots, dashes, or underscores'}, 400
            password = body.get('password')
            # The model stores text that starts like a hash as it is, so it is not accepted as a new password
            if not meets_password_rule(password) or password.startswith('pbkdf2:'):
                return {'message': PASSWORD_RULE}, 400
            if not 12 <= len(password) <= 200:
                return {'message': 'Password must be 12 to 200 characters'}, 400

            # "Admin" must not be able to pass for "admin"
            taken = {'message': 'That username is taken. Choose another, or sign in.'}, 409
            if User.query.filter(func.lower(User._uid) == uid.lower()).first():
                return taken
            user = User(name=name, uid=uid, password=password, role=account_types.get('member')['role']).create()
            if user is None:  # someone took it between the check and the save
                return taken
            user.activate()
            return read_member(user), 201

    class _Quiz(Resource):
        def get(self):
            return {'questions': QUIZ}

    class _Profile(Resource):
        @token_required()
        def get(self):
            return read_member(g.current_user)

        @token_required()
        def put(self):
            body = json_object()
            name, error = _clean_name(body.get('name'))
            if error:
                return {'message': error}, 400
            answers, error = check_answers(body.get('answers'))
            if error:
                return {'message': error}, 400
            MicropureProfile.save(g.current_user, name, answers)
            return read_member(g.current_user)

    api.add_resource(_Login, '/login')
    api.add_resource(_Signup, '/micropure/signup')
    api.add_resource(_Quiz, '/micropure/quiz')
    api.add_resource(_Profile, '/micropure/profile')
