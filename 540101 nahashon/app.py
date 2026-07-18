from flask import Flask, request, jsonify, render_template, send_from_directory
from flask_cors import CORS
from flask_jwt_extended import JWTManager, jwt_required, get_jwt_identity, create_access_token, create_refresh_token
from werkzeug.datastructures import Authorization
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from datetime import datetime, timedelta
import logging
import json
from sqlalchemy import or_

from config import Config
from models import db, User, RiderProfile, Ride, RideLocation, Rating, PaymentTransaction, Notification, SurgePricingZone
from utils.gps import GPSService
from utils.dispatch import DispatchService
from utils.mpesa import MpesaService
from utils.auth import admin_required, rider_required, passenger_required, verified_required
from utils.helpers import validate_phone, format_phone, generate_otp, generate_reference, calculate_eta, get_pagination_params

# Initialize Flask app
app = Flask(__name__, 
            template_folder='templates',
            static_folder='static')
app.config.from_object(Config)

# Initialize extensions
CORS(app, origins=app.config['CORS_ORIGINS'])
jwt = JWTManager(app)
limiter = Limiter(app=app, key_func=get_remote_address, default_limits=[app.config['RATELIMIT_DEFAULT']])
db.init_app(app)

# Setup logging
logging.basicConfig(level=getattr(logging, app.config['LOG_LEVEL']))
logger = logging.getLogger(__name__)


def initialize_app():
    """Create database tables and seed default data on startup."""
    with app.app_context():
        try:
            db.create_all()
        except Exception as exc:
            logger.warning(f"Database initialization warning: {exc}")

        if not SurgePricingZone.query.first():
            from utils.gps import GPSService

            for zone_name, zone_data in GPSService.NAIROBI_ZONES.items():
                zone = SurgePricingZone(
                    name=zone_name,
                    min_lat=zone_data['lat'] - 0.05,
                    max_lat=zone_data['lat'] + 0.05,
                    min_lng=zone_data['lng'] - 0.05,
                    max_lng=zone_data['lng'] + 0.05,
                    center_lat=zone_data['lat'],
                    center_lng=zone_data['lng']
                )
                db.session.add(zone)

        if not User.query.filter_by(phone='+254700000000').first():
            admin = User(
                phone='+254700000000',
                email='admin@uberboda.com',
                first_name='System',
                last_name='Admin',
                user_type='admin',
                is_verified=True,
                is_active=True
            )
            admin.set_password('Admin@123')
            db.session.add(admin)

        db.session.commit()


initialize_app()

# ============== HELPER FUNCTIONS ==============

def create_response(data=None, error=None, status_code=200):
    """Create a standardized API response"""
    if error:
        return jsonify({'error': error}), status_code
    return jsonify({'data': data}), status_code

def get_current_user():
    """Get the current authenticated user"""
    user_id = get_jwt_identity()
    return User.query.get(int(user_id)) if str(user_id).isdigit() else None


@app.before_request
def normalize_auth_header():
    """Accept JWTs sent as Bearer tokens or plain tokens in the Authorization header."""
    auth_header = request.headers.get('Authorization', '')
    if auth_header and auth_header.startswith('Bearer ') and ' ' not in auth_header[7:].strip():
        return None
    if auth_header and not auth_header.startswith('Bearer '):
        request.headers['Authorization'] = f'Bearer {auth_header}'

# ============== AUTHENTICATION ROUTES ==============

@app.route('/api/auth/register', methods=['POST'])
@limiter.limit("10/minute")
def register():
    """Register a new user"""
    data = request.get_json()
    
    # Validate required fields
    required = ['phone', 'password', 'first_name', 'last_name', 'user_type']
    for field in required:
        if field not in data:
            return create_response(error=f'Missing required field: {field}', status_code=400)
    
    # Validate phone
    if not validate_phone(data['phone']):
        return create_response(error='Invalid phone number format', status_code=400)
    
    # Check existing
    if User.query.filter_by(phone=data['phone']).first():
        return create_response(error='Phone number already registered', status_code=400)
    
    # Validate user type
    if data['user_type'] not in ['passenger', 'rider', 'admin']:
        return create_response(error='Invalid user type', status_code=400)

    email = None
    if data.get('email'):
        email = str(data['email']).strip().lower()
        if not email:
            email = None
        elif User.query.filter_by(email=email).first():
            logger.info(f"Duplicate email supplied during registration: {email}. Continuing without email.")
            email = None
        else:
            existing_user = User.query.filter_by(email=email).first()
            if existing_user and existing_user.phone != data['phone']:
                logger.info(f"Email already taken by another account: {email}. Continuing without email.")
                email = None
    
    # Create user
    user = User(
        phone=data['phone'],
        email=email,
        first_name=data['first_name'],
        last_name=data['last_name'],
        user_type=data['user_type']
    )
    user.set_password(data['password'])
    
    # Generate verification code
    user.generate_verification_code()
    
    try:
        db.session.add(user)
        db.session.flush()
        
        # Create rider profile if rider
        if data['user_type'] == 'rider':
            if not all([data.get('license_number'), data.get('motorcycle_reg'), data.get('motorcycle_model')]):
                db.session.rollback()
                return create_response(error='Rider requires license, registration, and model', status_code=400)
            
            rider_profile = RiderProfile(
                user_id=user.id,
                license_number=data['license_number'],
                motorcycle_reg=data['motorcycle_reg'],
                motorcycle_model=data['motorcycle_model'],
                motorcycle_color=data.get('motorcycle_color')
            )
            db.session.add(rider_profile)
        
        db.session.commit()
        
        # In production, send SMS with verification code
        logger.info(f"Verification code for {user.phone}: {user.verification_code}")
        
        return create_response({
            'message': 'Registration successful. Please verify your account.',
            'user': user.to_dict(),
            'verification_code': user.verification_code  # Remove in production
        }, status_code=201)
        
    except Exception as e:
        db.session.rollback()
        logger.error(f"Registration error: {str(e)}")
        return create_response(error=str(e), status_code=500)

@app.route('/api/auth/verify', methods=['POST'])
def verify_account():
    """Verify user account with code"""
    data = request.get_json()
    
    if 'phone' not in data or 'code' not in data:
        return create_response(error='Phone and verification code required', status_code=400)
    
    user = User.query.filter_by(phone=data['phone']).first()
    if not user:
        return create_response(error='User not found', status_code=404)
    
    if user.is_verified:
        return create_response(error='Account already verified', status_code=400)
    
    if user.verify_account(data['code']):
        db.session.commit()
        return create_response({
            'message': 'Account verified successfully',
            'user': user.to_dict()
        })
    else:
        return create_response(error='Invalid or expired verification code', status_code=400)

@app.route('/api/auth/resend-code', methods=['POST'])
@limiter.limit("3/minute")
def resend_verification():
    """Resend verification code"""
    data = request.get_json()
    
    if 'phone' not in data:
        return create_response(error='Phone number required', status_code=400)
    
    user = User.query.filter_by(phone=data['phone']).first()
    if not user:
        return create_response(error='User not found', status_code=404)
    
    if user.is_verified:
        return create_response(error='Account already verified', status_code=400)
    
    # Generate new code
    user.generate_verification_code()
    db.session.commit()
    
    # In production, send SMS
    logger.info(f"New verification code for {user.phone}: {user.verification_code}")
    
    return create_response({
        'message': 'Verification code sent',
        'verification_code': user.verification_code  # Remove in production
    })

@app.route('/api/auth/login', methods=['POST'])
@limiter.limit("5/minute")
def login():
    """Login user"""
    data = request.get_json()
    
    if 'phone' not in data or 'password' not in data:
        return create_response(error='Phone and password required', status_code=400)
    
    user = User.query.filter_by(phone=data['phone']).first()
    
    if not user or not user.check_password(data['password']):
        return create_response(error='Invalid credentials', status_code=401)
    
    if not user.is_active:
        return create_response(error='Account is deactivated', status_code=403)
    
    if user.is_blocked:
        return create_response(error='Account is blocked. Please contact support.', status_code=403)
    
    user.last_login = datetime.utcnow()
    db.session.commit()
    
    tokens = user.generate_tokens()
    return create_response({
        'message': 'Login successful',
        'user': user.to_dict(),
        'tokens': tokens
    })

@app.route('/api/auth/refresh', methods=['POST'])
@jwt_required(refresh=True)
def refresh_token():
    """Refresh access token"""
    user_id = get_jwt_identity()
    user = User.query.get(int(user_id)) if str(user_id).isdigit() else None
    if not user:
        return create_response(error='User not found', status_code=404)
    
    new_access_token = create_access_token(
        identity=user_id,
        additional_claims={
            'user_id': user.user_id,
            'user_type': user.user_type,
            'phone': user.phone
        }
    )
    
    return create_response({
        'access_token': new_access_token
    })

@app.route('/api/auth/profile', methods=['GET'])
@jwt_required()
def get_profile():
    """Get current user profile"""
    user = get_current_user()
    if not user:
        return create_response(error='User not found', status_code=404)
    
    return create_response({'user': user.to_dict()})

@app.route('/api/auth/profile', methods=['PUT'])
@jwt_required()
def update_profile():
    """Update user profile"""
    user = get_current_user()
    if not user:
        return create_response(error='User not found', status_code=404)
    
    data = request.get_json()
    
    # Update allowed fields
    allowed_fields = ['first_name', 'last_name', 'email', 'emergency_contact', 'emergency_contact_name']
    for field in allowed_fields:
        if field in data:
            setattr(user, field, data[field])
    
    # Update rider profile
    if user.user_type == 'rider' and user.rider_profile:
        rider_fields = ['license_number', 'motorcycle_reg', 'motorcycle_model', 'motorcycle_color']
        for field in rider_fields:
            if field in data:
                setattr(user.rider_profile, field, data[field])
    
    try:
        db.session.commit()
        return create_response({
            'message': 'Profile updated successfully',
            'user': user.to_dict()
        })
    except Exception as e:
        db.session.rollback()
        return create_response(error=str(e), status_code=500)

@app.route('/api/auth/change-password', methods=['POST'])
@jwt_required()
def change_password():
    """Change user password"""
    user = get_current_user()
    if not user:
        return create_response(error='User not found', status_code=404)
    
    data = request.get_json()
    
    if 'old_password' not in data or 'new_password' not in data:
        return create_response(error='Old and new password required', status_code=400)
    
    if not user.check_password(data['old_password']):
        return create_response(error='Invalid old password', status_code=400)
    
    user.set_password(data['new_password'])
    db.session.commit()
    
    return create_response({'message': 'Password changed successfully'})

@app.route('/api/auth/riders/online', methods=['PUT'])
@jwt_required()
@rider_required()
def toggle_availability():
    """Toggle rider availability"""
    user = get_current_user()
    if not user or not user.rider_profile:
        return create_response(error='Rider profile not found', status_code=404)
    
    data = request.get_json()
    is_available = data.get('is_available', not user.rider_profile.is_available)
    
    user.rider_profile.is_available = is_available
    
    # Update location when going online
    if is_available and data.get('lat') and data.get('lng'):
        user.rider_profile.current_lat = data['lat']
        user.rider_profile.current_lng = data['lng']
        user.rider_profile.last_location_update = datetime.utcnow()
        user.rider_profile.current_zone = GPSService.get_zone(data['lat'], data['lng'])
    
    try:
        db.session.commit()
        return create_response({
            'message': f"Rider is now {'online' if is_available else 'offline'}",
            'is_available': user.rider_profile.is_available,
            'current_location': {
                'lat': user.rider_profile.current_lat,
                'lng': user.rider_profile.current_lng
            } if is_available else None
        })
    except Exception as e:
        db.session.rollback()
        return create_response(error=str(e), status_code=500)

# ============== RIDE ROUTES ==============

@app.route('/api/rides/request', methods=['POST'])
@jwt_required()
@passenger_required()
@verified_required()
def request_ride():
    """Request a new ride"""
    user = get_current_user()
    data = request.get_json()
    
    # Validate required fields
    required = ['pickup_lat', 'pickup_lng', 'pickup_address', 'dropoff_lat', 'dropoff_lng', 'dropoff_address']
    for field in required:
        if field not in data:
            return create_response(error=f'Missing required field: {field}', status_code=400)
    
    # Calculate distance
    distance = GPSService.calculate_distance(
        data['pickup_lat'], data['pickup_lng'],
        data['dropoff_lat'], data['dropoff_lng']
    )
    
    if distance > 50:
        return create_response(error='Ride distance exceeds maximum allowed (50km)', status_code=400)
    
    # Check for existing active rides
    active_rides = Ride.query.filter(
        Ride.passenger_id == user.id,
        Ride.status.in_(['pending', 'assigned', 'arrived', 'in_progress'])
    ).first()
    
    if active_rides:
        return create_response(error='You have an active ride. Complete or cancel it first.', status_code=400)
    
    # Get surge multiplier
    zone = GPSService.get_zone(data['pickup_lat'], data['pickup_lng'])
    surge_zone = SurgePricingZone.query.filter_by(name=zone).first()
    surge_multiplier = surge_zone.current_multiplier if surge_zone else 1.0
    
    # Calculate fare
    fare = GPSService.calculate_fare(distance, surge_multiplier)
    eta = GPSService.calculate_eta(distance)
    
    # Create ride
    ride = Ride(
        passenger_id=user.id,
        pickup_lat=data['pickup_lat'],
        pickup_lng=data['pickup_lng'],
        pickup_address=data['pickup_address'],
        pickup_zone=zone,
        dropoff_lat=data['dropoff_lat'],
        dropoff_lng=data['dropoff_lng'],
        dropoff_address=data['dropoff_address'],
        dropoff_zone=GPSService.get_zone(data['dropoff_lat'], data['dropoff_lng']),
        distance=distance,
        duration=eta,
        estimated_fare=fare,
        payment_method=data.get('payment_method', 'cash'),
        surge_multiplier=surge_multiplier,
        status='pending'
    )
    
    ride.fare = ride.calculate_fare()
    
    try:
        db.session.add(ride)
        db.session.flush()
        
        # Find best rider
        best_rider = DispatchService.find_best_rider(
            data['pickup_lat'], data['pickup_lng'], ride.id
        )
        
        if best_rider:
            # Assign rider
            ride.rider_id = best_rider.user_id
            ride.status = 'assigned'
            ride.assigned_at = datetime.utcnow()
            best_rider.is_available = False
            best_rider.current_ride_id = ride.id
            
            # Create notification for rider
            notification = Notification(
                user_id=best_rider.user_id,
                type='ride_assigned',
                title='New Ride Assignment',
                message=f'New ride from {ride.pickup_address} to {ride.dropoff_address}',
                data=json.dumps({'ride_id': ride.id}),
                action='view_ride'
            )
            db.session.add(notification)
        else:
            # No rider found, searching status
            ride.status = 'searching'
        
        db.session.commit()
        
        return create_response({
            'message': 'Ride requested successfully' if best_rider else 'Searching for available riders...',
            'ride': ride.to_dict(),
            'assigned_rider': best_rider.user.to_dict() if best_rider else None,
            'eta_seconds': eta,
            'fare_estimate': fare,
            'surge_multiplier': surge_multiplier
        }, status_code=201)
        
    except Exception as e:
        db.session.rollback()
        logger.error(f"Request ride error: {str(e)}")
        return create_response(error=str(e), status_code=500)

@app.route('/api/rides/current', methods=['GET'])
@jwt_required()
def get_current_ride():
    """Return the latest active ride for the current user."""
    user = get_current_user()
    if not user:
        return create_response(error='User not found', status_code=404)

    active_statuses = ['pending', 'searching', 'assigned', 'arrived', 'in_progress']
    ride = Ride.query.filter(
        or_(Ride.passenger_id == user.id, Ride.rider_id == user.id),
        Ride.status.in_(active_statuses)
    ).order_by(Ride.requested_at.desc()).first()

    return create_response({
        'ride': ride.to_dict() if ride else None,
        'message': 'No active ride found' if not ride else None
    })

@app.route('/api/rides/open', methods=['GET'])
@jwt_required()
@rider_required()
def open_rides():
    """Return pending rides that riders can accept."""
    rides = Ride.query.filter(Ride.status.in_(['pending', 'searching'])).order_by(Ride.requested_at.desc()).all()
    return create_response({
        'rides': [ride.to_dict() for ride in rides]
    })

@app.route('/api/rides/search', methods=['GET'])
@jwt_required()
def search_rides():
    """Search for rides with filters"""
    user = get_current_user()
    
    # Query rides
    query = Ride.query
    
    if user.user_type == 'passenger':
        query = query.filter_by(passenger_id=user.id)
    elif user.user_type == 'rider':
        query = query.filter_by(rider_id=user.id)
    
    # Filters
    status = request.args.get('status')
    if status:
        query = query.filter_by(status=status)
    
    # Date range
    start_date = request.args.get('start_date')
    end_date = request.args.get('end_date')
    if start_date:
        query = query.filter(Ride.requested_at >= start_date)
    if end_date:
        query = query.filter(Ride.requested_at <= end_date)
    
    # Pagination
    page, per_page = get_pagination_params(request)
    rides = query.order_by(Ride.requested_at.desc()).paginate(page=page, per_page=per_page)
    
    return create_response({
        'rides': [ride.to_dict() for ride in rides.items],
        'total': rides.total,
        'page': page,
        'pages': rides.pages
    })

@app.route('/api/rides/<int:ride_id>', methods=['GET'])
@jwt_required()
def get_ride(ride_id):
    """Get ride details"""
    user = get_current_user()
    ride = Ride.query.get(ride_id)
    
    if not ride:
        return create_response(error='Ride not found', status_code=404)
    
    # Check authorization
    if ride.passenger_id != user.id and ride.rider_id != user.id and user.user_type != 'admin':
        return create_response(error='Not authorized to view this ride', status_code=403)
    
    return create_response({'ride': ride.to_dict(include_location_history=True)})

@app.route('/api/rides/<int:ride_id>/accept', methods=['PUT'])
@jwt_required()
@rider_required()
@verified_required()
def accept_ride(ride_id):
    """Accept a ride as rider"""
    user = get_current_user()
    ride = Ride.query.get(ride_id)
    
    if not ride:
        return create_response(error='Ride not found', status_code=404)
    
    if ride.status not in ['pending', 'searching']:
        return create_response(error='Ride is no longer available', status_code=400)
    
    if not user.rider_profile.is_available:
        return create_response(error='Rider is not available', status_code=400)
    
    if user.rider_profile.current_ride_id:
        return create_response(error='You have an active ride', status_code=400)
    
    # Check distance
    if user.rider_profile.current_lat and user.rider_profile.current_lng:
        dist = GPSService.calculate_distance(
            user.rider_profile.current_lat, user.rider_profile.current_lng,
            ride.pickup_lat, ride.pickup_lng
        )
        if dist > (user.rider_profile.max_ride_distance or 30):
            return create_response(error='You are too far from pickup location', status_code=400)
    
    # Assign rider
    ride.rider_id = user.id
    ride.status = 'assigned'
    ride.assigned_at = datetime.utcnow()
    
    user.rider_profile.is_available = False
    user.rider_profile.current_ride_id = ride.id
    
    # Create notification for passenger
    notification = Notification(
        user_id=ride.passenger_id,
        type='ride_accepted',
        title='Ride Accepted',
        message=f'Your ride has been accepted. Rider is on the way.',
        data=json.dumps({'ride_id': ride.id}),
        action='view_ride'
    )
    db.session.add(notification)
    
    try:
        db.session.commit()
        return create_response({
            'message': 'Ride accepted successfully',
            'ride': ride.to_dict(),
            'eta_to_pickup': GPSService.calculate_eta(
                GPSService.calculate_distance(
                    user.rider_profile.current_lat, user.rider_profile.current_lng,
                    ride.pickup_lat, ride.pickup_lng
                )
            ) if user.rider_profile.current_lat and user.rider_profile.current_lng else None
        })
    except Exception as e:
        db.session.rollback()
        return create_response(error=str(e), status_code=500)

@app.route('/api/rides/<int:ride_id>/arrive', methods=['PUT'])
@jwt_required()
@rider_required()
def arrive_at_pickup(ride_id):
    """Rider arrives at pickup location"""
    user = get_current_user()
    ride = Ride.query.get(ride_id)
    
    if not ride:
        return create_response(error='Ride not found', status_code=404)
    
    if ride.rider_id != user.id:
        return create_response(error='Not assigned to this ride', status_code=403)
    
    if ride.status != 'assigned':
        return create_response(error='Ride cannot be marked as arrived', status_code=400)
    
    ride.status = 'arrived'
    ride.arrived_at = datetime.utcnow()
    
    # Notify passenger
    notification = Notification(
        user_id=ride.passenger_id,
        type='rider_arrived',
        title='Rider Has Arrived',
        message='Your rider has arrived at the pickup location.',
        data=json.dumps({'ride_id': ride.id}),
        action='view_ride'
    )
    db.session.add(notification)
    
    try:
        db.session.commit()
        return create_response({
            'message': 'Rider has arrived',
            'ride': ride.to_dict()
        })
    except Exception as e:
        db.session.rollback()
        return create_response(error=str(e), status_code=500)

@app.route('/api/rides/<int:ride_id>/start', methods=['PUT'])
@jwt_required()
@rider_required()
def start_ride(ride_id):
    """Start the ride"""
    user = get_current_user()
    ride = Ride.query.get(ride_id)
    
    if not ride:
        return create_response(error='Ride not found', status_code=404)
    
    if ride.rider_id != user.id:
        return create_response(error='Not assigned to this ride', status_code=403)
    
    if ride.status not in ['assigned', 'arrived']:
        return create_response(error='Ride cannot be started', status_code=400)
    
    ride.start_ride()
    
    try:
        db.session.commit()
        return create_response({
            'message': 'Ride started successfully',
            'ride': ride.to_dict()
        })
    except Exception as e:
        db.session.rollback()
        return create_response(error=str(e), status_code=500)

@app.route('/api/rides/<int:ride_id>/location', methods=['POST'])
@jwt_required()
@rider_required()
def update_location(ride_id):
    """Update rider location during ride"""
    user = get_current_user()
    ride = Ride.query.get(ride_id)
    
    if not ride:
        return create_response(error='Ride not found', status_code=404)
    
    if ride.rider_id != user.id:
        return create_response(error='Not assigned to this ride', status_code=403)
    
    data = request.get_json()
    if 'lat' not in data or 'lng' not in data:
        return create_response(error='Latitude and longitude required', status_code=400)
    
    # Update rider location
    rider_profile = user.rider_profile
    rider_profile.current_lat = data['lat']
    rider_profile.current_lng = data['lng']
    rider_profile.last_location_update = datetime.utcnow()
    rider_profile.current_zone = GPSService.get_zone(data['lat'], data['lng'])
    
    # Save location history for active ride
    if ride.status == 'in_progress':
        location = RideLocation(
            ride_id=ride.id,
            rider_id=user.id,
            lat=data['lat'],
            lng=data['lng'],
            accuracy=data.get('accuracy'),
            speed=data.get('speed'),
            heading=data.get('heading'),
            altitude=data.get('altitude'),
            ride_status=ride.status
        )
        db.session.add(location)
    
    try:
        db.session.commit()
        return create_response({
            'message': 'Location updated',
            'location': {
                'lat': data['lat'],
                'lng': data['lng'],
                'timestamp': datetime.utcnow().isoformat()
            }
        })
    except Exception as e:
        db.session.rollback()
        return create_response(error=str(e), status_code=500)

@app.route('/api/rides/<int:ride_id>/complete', methods=['PUT'])
@jwt_required()
def complete_ride(ride_id):
    """Complete the ride"""
    user = get_current_user()
    ride = Ride.query.get(ride_id)
    
    if not ride:
        return create_response(error='Ride not found', status_code=404)
    
    if ride.passenger_id != user.id and ride.rider_id != user.id and user.user_type != 'admin':
        return create_response(error='Not authorized to complete this ride', status_code=403)
    
    if ride.status != 'in_progress':
        return create_response(error='Ride cannot be completed', status_code=400)
    
    ride.complete_ride()
    
    # Update rider statistics
    rider_profile = RiderProfile.query.filter_by(user_id=ride.rider_id).first()
    if rider_profile:
        rider_profile.total_rides_completed += 1
        rider_profile.total_earnings = (rider_profile.total_earnings or 0) + ride.fare
        rider_profile.is_available = True
        rider_profile.current_ride_id = None
    
    # Update passenger statistics
    passenger = User.query.get(ride.passenger_id)
    if passenger:
        passenger.total_rides += 1
    
    # Create notification for passenger
    notification = Notification(
        user_id=ride.passenger_id,
        type='ride_completed',
        title='Ride Completed',
        message=f'Your ride is complete. Fare: KES {ride.fare:.2f}',
        data=json.dumps({'ride_id': ride.id, 'fare': ride.fare}),
        action='rate_ride'
    )
    db.session.add(notification)
    
    try:
        db.session.commit()
        return create_response({
            'message': 'Ride completed successfully',
            'ride': ride.to_dict(),
            'fare': ride.fare,
            'duration_traveled': ride.duration_traveled,
            'distance_traveled': ride.distance_traveled
        })
    except Exception as e:
        db.session.rollback()
        return create_response(error=str(e), status_code=500)

@app.route('/api/rides/<int:ride_id>/cancel', methods=['PUT'])
@jwt_required()
def cancel_ride(ride_id):
    """Cancel a ride"""
    user = get_current_user()
    ride = Ride.query.get(ride_id)
    
    if not ride:
        return create_response(error='Ride not found', status_code=404)
    
    # Check authorization
    if ride.passenger_id != user.id and ride.rider_id != user.id and user.user_type != 'admin':
        return create_response(error='Not authorized to cancel this ride', status_code=403)
    
    if ride.status not in ['pending', 'searching', 'assigned', 'arrived']:
        return create_response(error='Ride cannot be cancelled at this stage', status_code=400)
    
    data = request.get_json() or {}
    cancelled_by = 'passenger' if ride.passenger_id == user.id else 'rider' if ride.rider_id == user.id else 'system'
    
    ride.cancel_ride(cancelled_by, data.get('reason'))
    
    # Release rider if assigned
    if ride.rider_id:
        rider_profile = RiderProfile.query.filter_by(user_id=ride.rider_id).first()
        if rider_profile:
            rider_profile.is_available = True
            rider_profile.current_ride_id = None
            rider_profile.total_rides_cancelled += 1
    
    # Update passenger stats
    passenger = User.query.get(ride.passenger_id)
    if passenger:
        passenger.total_cancellations += 1
    
    try:
        db.session.commit()
        return create_response({
            'message': 'Ride cancelled successfully',
            'ride': ride.to_dict(),
            'cancellation_fee': ride.cancellation_fee
        })
    except Exception as e:
        db.session.rollback()
        return create_response(error=str(e), status_code=500)

@app.route('/api/rides/<int:ride_id>/emergency', methods=['POST'])
@jwt_required()
def trigger_emergency(ride_id):
    """Trigger emergency alert for a ride"""
    user = get_current_user()
    ride = Ride.query.get(ride_id)
    
    if not ride:
        return create_response(error='Ride not found', status_code=404)
    
    if ride.passenger_id != user.id and ride.rider_id != user.id:
        return create_response(error='Not authorized for this ride', status_code=403)
    
    ride.emergency_triggered = True
    ride.emergency_timestamp = datetime.utcnow()
    
    # Notify emergency contact
    passenger = User.query.get(ride.passenger_id)
    if passenger and passenger.emergency_contact:
        ride.emergency_contact_notified = True
        # In production, send SMS to emergency contact
    
    # Create high-priority notification
    notification = Notification(
        user_id=user.id,
        type='emergency',
        title='⚠️ Emergency Alert',
        message=f'Emergency triggered for ride {ride.ride_id}',
        data=json.dumps({'ride_id': ride.id}),
        action='view_emergency'
    )
    db.session.add(notification)
    
    try:
        db.session.commit()
        return create_response({
            'message': 'Emergency alert sent',
            'ride': ride.to_dict()
        })
    except Exception as e:
        db.session.rollback()
        return create_response(error=str(e), status_code=500)

# ============== PAYMENT ROUTES ==============

@app.route('/api/payments/mpesa/stkpush', methods=['POST'])
@jwt_required()
def initiate_mpesa_payment():
    """Initiate M-Pesa STK Push payment"""
    user = get_current_user()
    data = request.get_json()
    
    if 'ride_id' not in data or 'phone' not in data:
        return create_response(error='Ride ID and phone required', status_code=400)
    
    ride = Ride.query.get(data['ride_id'])
    if not ride:
        return create_response(error='Ride not found', status_code=404)
    
    if ride.passenger_id != user.id:
        return create_response(error='Not authorized for this ride', status_code=403)
    
    if ride.status != 'completed':
        return create_response(error='Ride must be completed before payment', status_code=400)
    
    if ride.payment_status == 'paid':
        return create_response(error='Ride already paid', status_code=400)
    
    # Format phone
    phone = format_phone(data['phone'])
    
    # Initiate M-Pesa
    mpesa = MpesaService()
    result, error = mpesa.stk_push(
        phone_number=phone,
        amount=ride.fare,
        account_reference=ride.ride_id,
        transaction_desc=f'Payment for ride {ride.ride_id}'
    )
    
    if error:
        return create_response(error=error, status_code=400)
    
    # Create payment record
    payment = PaymentTransaction(
        ride_id=ride.id,
        amount=ride.fare,
        payment_method='mpesa',
        transaction_id=result['checkout_request_id'],
        checkout_request_id=result['checkout_request_id'],
        merchant_request_id=result.get('merchant_request_id'),
        status='processing',
        phone_number=phone
    )
    
    try:
        db.session.add(payment)
        db.session.commit()
        
        return create_response({
            'message': 'M-Pesa STK Push initiated',
            'payment': payment.to_dict(),
            'checkout_request_id': result['checkout_request_id']
        })
    except Exception as e:
        db.session.rollback()
        return create_response(error=str(e), status_code=500)

@app.route('/api/payments/mpesa/callback', methods=['POST'])
def mpesa_callback():
    """M-Pesa callback endpoint"""
    data = request.get_json()
    
    logger.info(f"M-Pesa callback received: {json.dumps(data)}")
    
    try:
        # Extract data
        body = data.get('Body', {})
        stk_callback = body.get('stkCallback', {})
        
        result_code = stk_callback.get('ResultCode')
        result_desc = stk_callback.get('ResultDesc')
        checkout_request_id = stk_callback.get('CheckoutRequestID')
        
        # Find payment
        payment = PaymentTransaction.query.filter_by(checkout_request_id=checkout_request_id).first()
        if not payment:
            return create_response(error='Payment not found', status_code=404)
        
        # Update payment
        payment.result_code = result_code
        payment.result_desc = result_desc
        payment.processed_at = datetime.utcnow()
        
        if result_code == 0:  # Success
            payment.status = 'paid'
            payment.completed_at = datetime.utcnow()
            payment.mpesa_receipt = stk_callback.get('CallbackMetadata', {}).get('Item', [{}])[0].get('Value')
            
            # Update ride
            ride = Ride.query.get(payment.ride_id)
            if ride:
                ride.payment_status = 'paid'
                ride.payment_reference = payment.mpesa_receipt
        else:
            payment.status = 'failed'
        
        db.session.commit()
        
        return create_response({'message': 'Callback processed successfully'})
        
    except Exception as e:
        logger.error(f"M-Pesa callback error: {str(e)}")
        return create_response(error=str(e), status_code=500)

@app.route('/api/payments/<int:ride_id>/status', methods=['GET'])
@jwt_required()
def get_payment_status(ride_id):
    """Get payment status for a ride"""
    user = get_current_user()
    ride = Ride.query.get(ride_id)
    
    if not ride:
        return create_response(error='Ride not found', status_code=404)
    
    if ride.passenger_id != user.id and ride.rider_id != user.id and user.user_type != 'admin':
        return create_response(error='Not authorized', status_code=403)
    
    payment = PaymentTransaction.query.filter_by(ride_id=ride_id).first()
    
    if not payment:
        return create_response({
            'ride_id': ride_id,
            'payment_status': 'not_initiated',
            'amount': ride.fare
        })
    
    return create_response({'payment': payment.to_dict()})

@app.route('/api/payments/<int:ride_id>/cash', methods=['POST'])
@jwt_required()
def record_cash_payment(ride_id):
    """Record cash payment"""
    user = get_current_user()
    ride = Ride.query.get(ride_id)
    
    if not ride:
        return create_response(error='Ride not found', status_code=404)
    
    if ride.passenger_id != user.id and user.user_type != 'admin':
        return create_response(error='Not authorized', status_code=403)
    
    if ride.status != 'completed':
        return create_response(error='Ride must be completed before payment', status_code=400)
    
    if ride.payment_status == 'paid':
        return create_response(error='Ride already paid', status_code=400)
    
    # Create payment
    payment = PaymentTransaction(
        ride_id=ride.id,
        amount=ride.fare,
        payment_method='cash',
        transaction_id=f"CASH_{datetime.utcnow().strftime('%Y%m%d%H%M%S')}_{ride.ride_id}",
        status='paid',
        completed_at=datetime.utcnow()
    )
    
    ride.payment_status = 'paid'
    ride.payment_method = 'cash'
    ride.payment_reference = payment.transaction_id
    
    try:
        db.session.add(payment)
        db.session.commit()
        
        return create_response({
            'message': 'Cash payment recorded successfully',
            'payment': payment.to_dict()
        })
    except Exception as e:
        db.session.rollback()
        return create_response(error=str(e), status_code=500)

# ============== RATING ROUTES ==============

@app.route('/api/ratings/ride/<int:ride_id>', methods=['POST'])
@jwt_required()
def rate_ride(ride_id):
    """Submit a rating for a ride"""
    user = get_current_user()
    ride = Ride.query.get(ride_id)
    
    if not ride:
        return create_response(error='Ride not found', status_code=404)
    
    data = request.get_json()
    
    if 'rating' not in data or 'rated_user_id' not in data:
        return create_response(error='Rating and rated_user_id required', status_code=400)
    
    rating_value = data['rating']
    if not 1 <= rating_value <= 5:
        return create_response(error='Rating must be between 1 and 5', status_code=400)
    
    # Verify user is part of the ride
    if ride.passenger_id != user.id and ride.rider_id != user.id:
        return create_response(error='Not authorized to rate this ride', status_code=403)
    
    # Determine rating type
    if user.id == ride.passenger_id:
        rating_type = 'passenger_to_rider'
        if data['rated_user_id'] != ride.rider_id:
            return create_response(error='Passenger can only rate the rider', status_code=400)
    else:
        rating_type = 'rider_to_passenger'
        if data['rated_user_id'] != ride.passenger_id:
            return create_response(error='Rider can only rate the passenger', status_code=400)
    
    # Check existing rating
    existing = Rating.query.filter_by(
        ride_id=ride.id,
        rater_id=user.id,
        rating_type=rating_type
    ).first()
    
    if existing:
        return create_response(error='Already rated this ride', status_code=400)
    
    # Create rating
    rating = Rating(
        ride_id=ride.id,
        rater_id=user.id,
        rated_user_id=data['rated_user_id'],
        rating=rating_value,
        driving_skill=data.get('driving_skill'),
        punctuality=data.get('punctuality'),
        professionalism=data.get('professionalism'),
        vehicle_condition=data.get('vehicle_condition'),
        communication=data.get('communication'),
        comment=data.get('comment'),
        categories=json.dumps(data.get('categories', [])),
        would_recommend=data.get('would_recommend', True),
        rating_type=rating_type
    )
    
    # Update ride flags
    if rating_type == 'passenger_to_rider':
        ride.passenger_rating_given = True
    else:
        ride.rider_rating_given = True
    
    # Update user rating
    rated_user = User.query.get(data['rated_user_id'])
    if rated_user:
        rated_user.update_rating()
    
    try:
        db.session.add(rating)
        db.session.commit()
        
        return create_response({
            'message': 'Rating submitted successfully',
            'rating': rating.to_dict()
        }, status_code=201)
        
    except Exception as e:
        db.session.rollback()
        return create_response(error=str(e), status_code=500)

@app.route('/api/ratings/user/<int:user_id>', methods=['GET'])
def get_user_ratings(user_id):
    """Get ratings for a user"""
    user = User.query.get(user_id)
    if not user:
        return create_response(error='User not found', status_code=404)
    
    page, per_page = get_pagination_params(request)
    ratings = Rating.query.filter_by(rated_user_id=user_id)\
        .order_by(Rating.created_at.desc())\
        .paginate(page=page, per_page=per_page)
    
    return create_response({
        'user_id': user_id,
        'average_rating': round(user.average_rating, 2),
        'total_ratings': user.total_ratings,
        'ratings': [r.to_dict() for r in ratings.items],
        'total': ratings.total,
        'page': page,
        'pages': ratings.pages
    })

@app.route('/api/ratings/ride/<int:ride_id>', methods=['GET'])
@jwt_required()
def get_ride_ratings(ride_id):
    """Get all ratings for a ride"""
    ride = Ride.query.get(ride_id)
    if not ride:
        return create_response(error='Ride not found', status_code=404)
    
    ratings = Rating.query.filter_by(ride_id=ride_id).all()
    
    return create_response({
        'ride_id': ride_id,
        'ratings': [r.to_dict() for r in ratings]
    })

# ============== NOTIFICATION ROUTES ==============

@app.route('/api/notifications', methods=['GET'])
@jwt_required()
def get_notifications():
    """Get user notifications"""
    user = get_current_user()
    
    page, per_page = get_pagination_params(request)
    notifications = Notification.query.filter_by(user_id=user.id)\
        .order_by(Notification.created_at.desc())\
        .paginate(page=page, per_page=per_page)
    
    return create_response({
        'notifications': [n.to_dict() for n in notifications.items],
        'total': notifications.total,
        'unread': Notification.query.filter_by(user_id=user.id, is_read=False).count(),
        'page': page,
        'pages': notifications.pages
    })

@app.route('/api/notifications/<int:notification_id>/read', methods=['PUT'])
@jwt_required()
def mark_notification_read(notification_id):
    """Mark notification as read"""
    user = get_current_user()
    notification = Notification.query.get(notification_id)
    
    if not notification:
        return create_response(error='Notification not found', status_code=404)
    
    if notification.user_id != user.id:
        return create_response(error='Not authorized', status_code=403)
    
    notification.is_read = True
    notification.read_at = datetime.utcnow()
    
    try:
        db.session.commit()
        return create_response({'message': 'Notification marked as read'})
    except Exception as e:
        db.session.rollback()
        return create_response(error=str(e), status_code=500)

@app.route('/api/notifications/read-all', methods=['PUT'])
@jwt_required()
def mark_all_read():
    """Mark all notifications as read"""
    user = get_current_user()
    
    try:
        Notification.query.filter_by(user_id=user.id, is_read=False)\
            .update({'is_read': True, 'read_at': datetime.utcnow()})
        db.session.commit()
        return create_response({'message': 'All notifications marked as read'})
    except Exception as e:
        db.session.rollback()
        return create_response(error=str(e), status_code=500)

# ============== ADMIN ROUTES ==============

@app.route('/api/admin/users', methods=['GET'])
@jwt_required()
@admin_required()
def admin_get_users():
    """Admin - Get all users"""
    page, per_page = get_pagination_params(request)
    users = User.query.order_by(User.created_at.desc())\
        .paginate(page=page, per_page=per_page)
    
    return create_response({
        'users': [u.to_dict() for u in users.items],
        'total': users.total,
        'page': page,
        'pages': users.pages
    })

@app.route('/api/admin/users/<int:user_id>/block', methods=['PUT'])
@jwt_required()
@admin_required()
def admin_block_user(user_id):
    """Admin - Block/unblock user"""
    user = User.query.get(user_id)
    if not user:
        return create_response(error='User not found', status_code=404)
    
    data = request.get_json()
    user.is_blocked = data.get('block', True)
    
    try:
        db.session.commit()
        return create_response({
            'message': f"User {'blocked' if user.is_blocked else 'unblocked'}",
            'user': user.to_dict()
        })
    except Exception as e:
        db.session.rollback()
        return create_response(error=str(e), status_code=500)

@app.route('/api/admin/riders/verify', methods=['PUT'])
@jwt_required()
@admin_required()
def admin_verify_rider():
    """Admin - Verify a rider"""
    data = request.get_json()
    
    if 'user_id' not in data:
        return create_response(error='User ID required', status_code=400)
    
    user = User.query.get(data['user_id'])
    if not user or user.user_type != 'rider':
        return create_response(error='Rider not found', status_code=404)
    
    user.is_verified = True
    user.rider_profile.verified_at = datetime.utcnow()
    user.rider_profile.verified_by = int(get_jwt_identity()) if str(get_jwt_identity()).isdigit() else None
    user.rider_profile.verification_notes = data.get('notes')
    
    try:
        db.session.commit()
        return create_response({
            'message': 'Rider verified successfully',
            'user': user.to_dict()
        })
    except Exception as e:
        db.session.rollback()
        return create_response(error=str(e), status_code=500)

@app.route('/api/admin/surge-zones', methods=['GET'])
@jwt_required()
@admin_required()
def admin_get_surge_zones():
    """Admin - Get all surge zones"""
    zones = SurgePricingZone.query.all()
    return create_response({
        'zones': [z.to_dict() for z in zones]
    })

@app.route('/api/admin/surge-zones', methods=['POST'])
@jwt_required()
@admin_required()
def admin_create_surge_zone():
    """Admin - Create a surge zone"""
    data = request.get_json()
    
    required = ['name', 'min_lat', 'max_lat', 'min_lng', 'max_lng', 'center_lat', 'center_lng']
    for field in required:
        if field not in data:
            return create_response(error=f'Missing required field: {field}', status_code=400)
    
    zone = SurgePricingZone(
        name=data['name'],
        min_lat=data['min_lat'],
        max_lat=data['max_lat'],
        min_lng=data['min_lng'],
        max_lng=data['max_lng'],
        center_lat=data['center_lat'],
        center_lng=data['center_lng'],
        base_multiplier=data.get('base_multiplier', 1.0),
        max_multiplier=data.get('max_multiplier', 2.5),
        demand_threshold=data.get('demand_threshold', 5)
    )
    
    try:
        db.session.add(zone)
        db.session.commit()
        return create_response({
            'message': 'Surge zone created',
            'zone': zone.to_dict()
        }, status_code=201)
    except Exception as e:
        db.session.rollback()
        return create_response(error=str(e), status_code=500)

# ============== DASHBOARD/STATS ROUTES ==============

@app.route('/api/stats', methods=['GET'])
@jwt_required()
def get_stats():
    """Get user statistics"""
    user = get_current_user()
    
    if user.user_type == 'passenger':
        # Passenger stats
        total_rides = Ride.query.filter_by(passenger_id=user.id).count()
        completed_rides = Ride.query.filter_by(passenger_id=user.id, status='completed').count()
        cancelled_rides = Ride.query.filter_by(passenger_id=user.id, status='cancelled').count()
        
        return create_response({
            'total_rides': total_rides,
            'completed_rides': completed_rides,
            'cancelled_rides': cancelled_rides,
            'rating': round(user.average_rating, 2),
            'total_ratings': user.total_ratings
        })
    
    elif user.user_type == 'rider':
        # Rider stats
        profile = user.rider_profile
        return create_response({
            'total_rides': profile.total_rides_completed,
            'total_earnings': round(profile.total_earnings, 2),
            'cancelled_rides': profile.total_rides_cancelled,
            'rating': round(user.average_rating, 2),
            'total_ratings': user.total_ratings,
            'is_available': profile.is_available,
            'current_ride': profile.current_ride_id
        })
    
    return create_response({'message': 'Stats not available'})

@app.route('/api/stats/admin', methods=['GET'])
@jwt_required()
@admin_required()
def get_admin_stats():
    """Admin - Get platform statistics"""
    # User stats
    total_users = User.query.count()
    total_passengers = User.query.filter_by(user_type='passenger').count()
    total_riders = User.query.filter_by(user_type='rider').count()
    verified_riders = User.query.filter_by(user_type='rider', is_verified=True).count()
    
    # Ride stats
    total_rides = Ride.query.count()
    completed_rides = Ride.query.filter_by(status='completed').count()
    cancelled_rides = Ride.query.filter_by(status='cancelled').count()
    active_rides = Ride.query.filter(Ride.status.in_(['pending', 'searching', 'assigned', 'arrived', 'in_progress'])).count()
    
    # Revenue stats
    total_revenue = db.session.query(db.func.sum(Ride.fare)).filter_by(status='completed').scalar() or 0
    
    # Rating stats
    avg_rating = db.session.query(db.func.avg(Rating.rating)).scalar() or 0
    
    return create_response({
        'users': {
            'total': total_users,
            'passengers': total_passengers,
            'riders': total_riders,
            'verified_riders': verified_riders
        },
        'rides': {
            'total': total_rides,
            'completed': completed_rides,
            'cancelled': cancelled_rides,
            'active': active_rides
        },
        'revenue': round(total_revenue, 2),
        'average_rating': round(avg_rating, 2)
    })

# ============== FRONTEND ROUTES ==============

@app.route('/')
def index():
    """Serve the main frontend"""
    return render_template('index.html')

@app.route('/dashboard')
def dashboard():
    """Serve the dashboard"""
    return render_template('dashboard.html')

@app.route('/rider-dashboard')
def rider_dashboard():
    """Serve the rider dashboard"""
    return render_template('rider_dashboard.html')

@app.route('/static/<path:path>')
def serve_static(path):
    """Serve static files"""
    return send_from_directory('static', path)

# ============== ERROR HANDLERS ==============

@app.errorhandler(404)
def not_found(error):
    return create_response(error='Resource not found', status_code=404)

@app.errorhandler(500)
def internal_error(error):
    logger.error(f"Internal server error: {str(error)}")
    return create_response(error='Internal server error', status_code=500)

@app.errorhandler(429)
def ratelimit_error(error):
    return create_response(error='Rate limit exceeded. Please try again later.', status_code=429)

# ============== CLI COMMANDS ==============

@app.cli.command("init-db")
def init_db():
    """Initialize the database"""
    db.create_all()
    print("✅ Database initialized")

@app.cli.command("seed-data")
def seed_data():
    """Seed database with initial data"""
    from utils.gps import GPSService
    
    # Create default surge zones
    for zone_name, zone_data in GPSService.NAIROBI_ZONES.items():
        if not SurgePricingZone.query.filter_by(name=zone_name).first():
            zone = SurgePricingZone(
                name=zone_name,
                min_lat=zone_data['lat'] - 0.05,
                max_lat=zone_data['lat'] + 0.05,
                min_lng=zone_data['lng'] - 0.05,
                max_lng=zone_data['lng'] + 0.05,
                center_lat=zone_data['lat'],
                center_lng=zone_data['lng']
            )
            db.session.add(zone)
    
    # Create admin user if not exists
    if not User.query.filter_by(phone='+254700000000').first():
        admin = User(
            phone='+254700000000',
            email='admin@uberboda.com',
            first_name='System',
            last_name='Admin',
            user_type='admin',
            is_verified=True,
            is_active=True
        )
        admin.set_password('Admin@123')
        db.session.add(admin)
    
    db.session.commit()
    print("✅ Database seeded successfully")

# ============== APPLICATION ENTRY POINT ==============

if __name__ == '__main__':
    with app.app_context():
        db.create_all()
    
    app.run(
        host='0.0.0.0',
        port=5000,
        debug=app.config['DEBUG']
    )