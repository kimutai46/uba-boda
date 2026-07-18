from functools import wraps
from flask import request, jsonify
from flask_jwt_extended import verify_jwt_in_request, get_jwt_identity
from models import User

def admin_required():
    """Decorator to require admin privileges"""
    def wrapper(fn):
        @wraps(fn)
        def decorator(*args, **kwargs):
            verify_jwt_in_request()
            user_id = get_jwt_identity()
            user = User.query.get(int(user_id)) if str(user_id).isdigit() else None
            if not user or user.user_type != 'admin':
                return jsonify({'error': 'Admin privileges required'}), 403
            return fn(*args, **kwargs)
        return decorator
    return wrapper

def rider_required():
    """Decorator to require rider privileges"""
    def wrapper(fn):
        @wraps(fn)
        def decorator(*args, **kwargs):
            verify_jwt_in_request()
            user_id = get_jwt_identity()
            user = User.query.get(int(user_id)) if str(user_id).isdigit() else None
            if not user or user.user_type not in ['rider', 'admin']:
                return jsonify({'error': 'Rider privileges required'}), 403
            return fn(*args, **kwargs)
        return decorator
    return wrapper

def passenger_required():
    """Decorator to require passenger privileges"""
    def wrapper(fn):
        @wraps(fn)
        def decorator(*args, **kwargs):
            verify_jwt_in_request()
            user_id = get_jwt_identity()
            user = User.query.get(int(user_id)) if str(user_id).isdigit() else None
            if not user or user.user_type not in ['passenger', 'admin']:
                return jsonify({'error': 'Passenger privileges required'}), 403
            return fn(*args, **kwargs)
        return decorator
    return wrapper

def verified_required():
    """Decorator to ensure the user is authenticated for protected ride actions."""
    def wrapper(fn):
        @wraps(fn)
        def decorator(*args, **kwargs):
            verify_jwt_in_request()
            user_id = get_jwt_identity()
            user = User.query.get(int(user_id)) if str(user_id).isdigit() else None
            if not user:
                return jsonify({'error': 'Authentication required'}), 401
            return fn(*args, **kwargs)
        return decorator
    return wrapper