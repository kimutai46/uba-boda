from flask_sqlalchemy import SQLAlchemy
from flask_jwt_extended import create_access_token, create_refresh_token
from datetime import datetime, timedelta
import bcrypt
import json
import uuid

# Use SQLAlchemy with proper configuration
db = SQLAlchemy()

# ============== USER MODELS ==============

class User(db.Model):
    """Base User Model - Authentication and core user data"""
    __tablename__ = 'users'
    
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.String(20), unique=True, nullable=False, 
                      default=lambda: f"UB{datetime.utcnow().strftime('%Y%m')}{uuid.uuid4().hex[:6].upper()}")
    phone = db.Column(db.String(20), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=True)
    password_hash = db.Column(db.String(200), nullable=False)
    first_name = db.Column(db.String(50), nullable=False)
    last_name = db.Column(db.String(50), nullable=False)
    user_type = db.Column(db.String(20), nullable=False)  # passenger, rider, admin
    
    # Account status
    is_active = db.Column(db.Boolean, default=True)
    is_blocked = db.Column(db.Boolean, default=False)
    is_verified = db.Column(db.Boolean, default=False)
    verification_code = db.Column(db.String(6))
    verification_expiry = db.Column(db.DateTime)
    last_login = db.Column(db.DateTime)
    
    # Ratings
    average_rating = db.Column(db.Float, default=0.0)
    total_ratings = db.Column(db.Integer, default=0)
    
    # Statistics
    total_rides = db.Column(db.Integer, default=0)
    total_cancellations = db.Column(db.Integer, default=0)
    
    # Preferences
    language = db.Column(db.String(10), default='en')
    push_notifications = db.Column(db.Boolean, default=True)
    
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    # Relationships
    rider_profile = db.relationship('RiderProfile', foreign_keys='RiderProfile.user_id', backref='user', uselist=False, lazy='select')
    passenger_rides = db.relationship('Ride', foreign_keys='Ride.passenger_id', backref='passenger', lazy='dynamic')
    rider_rides = db.relationship('Ride', foreign_keys='Ride.rider_id', backref='rider', lazy='dynamic')
    ratings_given = db.relationship('Rating', foreign_keys='Rating.rater_id', backref='rater', lazy='dynamic')
    ratings_received = db.relationship('Rating', foreign_keys='Rating.rated_user_id', backref='rated_user', lazy='dynamic')
    notifications = db.relationship('Notification', backref='user', lazy='dynamic')
    
    def set_password(self, password):
        self.password_hash = bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')
    
    def check_password(self, password):
        return bcrypt.checkpw(password.encode('utf-8'), self.password_hash.encode('utf-8'))
    
    def generate_verification_code(self):
        import random
        self.verification_code = ''.join(random.choices('0123456789', k=6))
        self.verification_expiry = datetime.utcnow() + timedelta(minutes=10)
        return self.verification_code
    
    def verify_account(self, code):
        if self.verification_code == code and datetime.utcnow() < self.verification_expiry:
            self.is_verified = True
            self.verification_code = None
            self.verification_expiry = None
            return True
        return False
    
    def generate_tokens(self):
        access_token = create_access_token(
            identity=str(self.id),
            additional_claims={
                'user_id': self.user_id,
                'user_type': self.user_type,
                'phone': self.phone,
                'verified': self.is_verified
            }
        )
        refresh_token = create_refresh_token(identity=str(self.id))
        return {'access_token': access_token, 'refresh_token': refresh_token}
    
    def update_rating(self):
        ratings = self.ratings_received.all()
        if ratings:
            self.average_rating = round(sum(r.rating for r in ratings) / len(ratings), 2)
            self.total_ratings = len(ratings)
        else:
            self.average_rating = 0
            self.total_ratings = 0
        db.session.commit()
    
    def to_dict(self, include_sensitive=False):
        data = {
            'id': self.id,
            'user_id': self.user_id,
            'phone': self.phone,
            'email': self.email,
            'first_name': self.first_name,
            'last_name': self.last_name,
            'full_name': f"{self.first_name} {self.last_name}",
            'user_type': self.user_type,
            'is_verified': self.is_verified,
            'is_active': self.is_active,
            'average_rating': round(self.average_rating, 2),
            'total_ratings': self.total_ratings,
            'total_rides': self.total_rides,
            'created_at': self.created_at.isoformat() if self.created_at else None
        }
        
        if self.rider_profile:
            data.update(self.rider_profile.to_dict())
        
        return data


class RiderProfile(db.Model):
    """Extended Rider Data - Vehicle info, GPS, earnings"""
    __tablename__ = 'rider_profiles'
    
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), unique=True, nullable=False)
    
    # Vehicle details
    license_number = db.Column(db.String(50), nullable=False)
    motorcycle_reg = db.Column(db.String(20), nullable=False)
    motorcycle_model = db.Column(db.String(50), nullable=False)
    motorcycle_color = db.Column(db.String(30))
    motorcycle_photo = db.Column(db.String(200))
    
    # Document verification
    driving_license_photo = db.Column(db.String(200))
    national_id_photo = db.Column(db.String(200))
    verification_documents = db.Column(db.Text)  # JSON array of document URLs
    verification_notes = db.Column(db.String(500))
    verified_by = db.Column(db.Integer, db.ForeignKey('users.id'))
    verified_at = db.Column(db.DateTime)
    
    # Availability
    is_available = db.Column(db.Boolean, default=True)
    current_lat = db.Column(db.Float)
    current_lng = db.Column(db.Float)
    last_location_update = db.Column(db.DateTime)
    current_zone = db.Column(db.String(50))
    
    # Earnings and stats
    total_earnings = db.Column(db.Float, default=0.0)
    total_rides_completed = db.Column(db.Integer, default=0)
    total_rides_cancelled = db.Column(db.Integer, default=0)
    average_response_time = db.Column(db.Float, default=0.0)
    
    # Rider ratings breakdown
    rating_driving_skill = db.Column(db.Float, default=0.0)
    rating_punctuality = db.Column(db.Float, default=0.0)
    rating_professionalism = db.Column(db.Float, default=0.0)
    rating_vehicle_condition = db.Column(db.Float, default=0.0)
    
    # Current ride
    current_ride_id = db.Column(db.Integer, db.ForeignKey('rides.id'))
    
    # Preferences
    max_ride_distance = db.Column(db.Float, default=30)
    preferred_zones = db.Column(db.Text)  # JSON array of preferred zone names
    
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    def to_dict(self):
        return {
            'license_number': self.license_number,
            'motorcycle_reg': self.motorcycle_reg,
            'motorcycle_model': self.motorcycle_model,
            'motorcycle_color': self.motorcycle_color,
            'is_available': self.is_available,
            'current_lat': self.current_lat,
            'current_lng': self.current_lng,
            'current_zone': self.current_zone,
            'total_earnings': round(self.total_earnings, 2),
            'total_rides_completed': self.total_rides_completed,
            'average_response_time': round(self.average_response_time, 2) if self.average_response_time else 0,
            'rating_driving_skill': round(self.rating_driving_skill, 2),
            'rating_punctuality': round(self.rating_punctuality, 2),
            'rating_professionalism': round(self.rating_professionalism, 2),
            'rating_vehicle_condition': round(self.rating_vehicle_condition, 2)
        }


# ============== RIDE MODELS ==============

class Ride(db.Model):
    """Complete Ride Lifecycle: Request → Dispatch → Completion"""
    __tablename__ = 'rides'
    
    id = db.Column(db.Integer, primary_key=True)
    ride_id = db.Column(db.String(20), unique=True, nullable=False,
                      default=lambda: f"RD{datetime.utcnow().strftime('%Y%m%d')}{uuid.uuid4().hex[:6].upper()}")
    passenger_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    rider_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    
    # Location details
    pickup_lat = db.Column(db.Float, nullable=False)
    pickup_lng = db.Column(db.Float, nullable=False)
    pickup_address = db.Column(db.String(200), nullable=False)
    pickup_zone = db.Column(db.String(50))
    dropoff_lat = db.Column(db.Float, nullable=False)
    dropoff_lng = db.Column(db.Float, nullable=False)
    dropoff_address = db.Column(db.String(200), nullable=False)
    dropoff_zone = db.Column(db.String(50))
    
    # Ride details
    status = db.Column(db.String(20), default='pending')
    distance = db.Column(db.Float)
    duration = db.Column(db.Integer)
    fare = db.Column(db.Float)
    estimated_fare = db.Column(db.Float)
    surge_multiplier = db.Column(db.Float, default=1.0)
    
    # Waypoints for multi-stop
    waypoints = db.Column(db.Text)
    
    # Payment
    payment_method = db.Column(db.String(20), default='cash')
    payment_status = db.Column(db.String(20), default='pending')
    payment_reference = db.Column(db.String(100))
    
    # Timestamps
    requested_at = db.Column(db.DateTime, default=datetime.utcnow)
    assigned_at = db.Column(db.DateTime)
    accepted_at = db.Column(db.DateTime)
    arrived_at = db.Column(db.DateTime)
    started_at = db.Column(db.DateTime)
    completed_at = db.Column(db.DateTime)
    cancelled_at = db.Column(db.DateTime)
    no_show_at = db.Column(db.DateTime)
    
    # Tracking
    distance_traveled = db.Column(db.Float)
    duration_traveled = db.Column(db.Integer)
    route_data = db.Column(db.Text)
    
    # Cancellation
    cancelled_by = db.Column(db.String(20))
    cancellation_reason = db.Column(db.String(200))
    cancellation_fee = db.Column(db.Float, default=0)
    
    # Ratings
    passenger_rating_given = db.Column(db.Boolean, default=False)
    rider_rating_given = db.Column(db.Boolean, default=False)
    
    # Safety
    emergency_triggered = db.Column(db.Boolean, default=False)
    emergency_timestamp = db.Column(db.DateTime)
    emergency_contact_notified = db.Column(db.Boolean, default=False)
    
    # Notes
    notes = db.Column(db.String(500))
    
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    # Relationships
    locations = db.relationship('RideLocation', backref='ride', lazy='dynamic')
    ratings = db.relationship('Rating', backref='ride', lazy='dynamic')
    payment = db.relationship('PaymentTransaction', backref='ride', uselist=False)
    
    def calculate_fare(self):
        base = 50
        per_km = 30
        if self.distance:
            fare = base + (self.distance * per_km)
            fare = max(fare, 100)
            fare = fare * self.surge_multiplier
            return round(fare, 2)
        return 100
    
    def calculate_cancellation_fee(self):
        if self.status in ['assigned', 'arrived']:
            return self.cancellation_fee or 50
        return 0
    
    def start_ride(self):
        self.status = 'in_progress'
        self.started_at = datetime.utcnow()
    
    def complete_ride(self):
        self.status = 'completed'
        self.completed_at = datetime.utcnow()
        if self.started_at:
            self.duration_traveled = int((self.completed_at - self.started_at).total_seconds())
    
    def cancel_ride(self, cancelled_by, reason=None):
        self.status = 'cancelled'
        self.cancelled_at = datetime.utcnow()
        self.cancelled_by = cancelled_by
        self.cancellation_reason = reason
        self.cancellation_fee = self.calculate_cancellation_fee()
    
    def to_dict(self, include_location_history=False):
        data = {
            'id': self.id,
            'ride_id': self.ride_id,
            'status': self.status,
            'pickup': {
                'lat': self.pickup_lat,
                'lng': self.pickup_lng,
                'address': self.pickup_address,
                'zone': self.pickup_zone
            },
            'dropoff': {
                'lat': self.dropoff_lat,
                'lng': self.dropoff_lng,
                'address': self.dropoff_address,
                'zone': self.dropoff_zone
            },
            'distance': round(self.distance, 2) if self.distance else None,
            'duration': self.duration,
            'fare': round(self.fare, 2) if self.fare else None,
            'estimated_fare': round(self.estimated_fare, 2) if self.estimated_fare else None,
            'surge_multiplier': self.surge_multiplier,
            'payment_method': self.payment_method,
            'payment_status': self.payment_status,
            'cancellation_fee': round(self.cancellation_fee, 2) if self.cancellation_fee else 0,
            'emergency_triggered': self.emergency_triggered,
            'requested_at': self.requested_at.isoformat() if self.requested_at else None,
            'assigned_at': self.assigned_at.isoformat() if self.assigned_at else None,
            'accepted_at': self.accepted_at.isoformat() if self.accepted_at else None,
            'arrived_at': self.arrived_at.isoformat() if self.arrived_at else None,
            'started_at': self.started_at.isoformat() if self.started_at else None,
            'completed_at': self.completed_at.isoformat() if self.completed_at else None,
            'cancelled_at': self.cancelled_at.isoformat() if self.cancelled_at else None,
            'cancelled_by': self.cancelled_by,
            'cancellation_reason': self.cancellation_reason
        }
        
        # Add passenger info
        if self.passenger:
            data['passenger'] = {
                'id': self.passenger.id,
                'user_id': self.passenger.user_id,
                'name': f"{self.passenger.first_name} {self.passenger.last_name}",
                'phone': self.passenger.phone,
                'rating': round(self.passenger.average_rating, 2)
            }
        
        # Add rider info
        if self.rider:
            data['rider'] = {
                'id': self.rider.id,
                'user_id': self.rider.user_id,
                'name': f"{self.rider.first_name} {self.rider.last_name}",
                'phone': self.rider.phone,
                'rating': round(self.rider.average_rating, 2),
                'motorcycle': self.rider.rider_profile.motorcycle_reg if self.rider.rider_profile else None,
                'current_lat': self.rider.rider_profile.current_lat if self.rider.rider_profile else None,
                'current_lng': self.rider.rider_profile.current_lng if self.rider.rider_profile else None
            }
        
        return data


class RideLocation(db.Model):
    """Real-time GPS tracking points during active rides"""
    __tablename__ = 'ride_locations'
    
    id = db.Column(db.Integer, primary_key=True)
    ride_id = db.Column(db.Integer, db.ForeignKey('rides.id'), nullable=False)
    rider_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    
    lat = db.Column(db.Float, nullable=False)
    lng = db.Column(db.Float, nullable=False)
    accuracy = db.Column(db.Float)
    speed = db.Column(db.Float)
    heading = db.Column(db.Float)
    altitude = db.Column(db.Float)
    
    ride_status = db.Column(db.String(20))
    is_off_route = db.Column(db.Boolean, default=False)
    deviation_distance = db.Column(db.Float)
    
    timestamp = db.Column(db.DateTime, default=datetime.utcnow)
    
    def to_dict(self):
        return {
            'lat': self.lat,
            'lng': self.lng,
            'accuracy': self.accuracy,
            'speed': self.speed,
            'heading': self.heading,
            'ride_status': self.ride_status,
            'timestamp': self.timestamp.isoformat() if self.timestamp else None
        }


# ============== RATING MODELS ==============

class Rating(db.Model):
    """Dual rating system with category ratings"""
    __tablename__ = 'ratings'
    
    id = db.Column(db.Integer, primary_key=True)
    ride_id = db.Column(db.Integer, db.ForeignKey('rides.id'), nullable=False)
    rater_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    rated_user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    
    rating = db.Column(db.Integer, nullable=False)
    
    # Category ratings
    driving_skill = db.Column(db.Integer)
    punctuality = db.Column(db.Integer)
    professionalism = db.Column(db.Integer)
    vehicle_condition = db.Column(db.Integer)
    communication = db.Column(db.Integer)
    
    # Feedback
    comment = db.Column(db.String(500))
    categories = db.Column(db.Text)
    would_recommend = db.Column(db.Boolean, default=True)
    
    rating_type = db.Column(db.String(20))
    
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    def to_dict(self):
        return {
            'id': self.id,
            'ride_id': self.ride_id,
            'rating': self.rating,
            'driving_skill': self.driving_skill,
            'punctuality': self.punctuality,
            'professionalism': self.professionalism,
            'vehicle_condition': self.vehicle_condition,
            'communication': self.communication,
            'comment': self.comment,
            'categories': json.loads(self.categories) if self.categories else [],
            'would_recommend': self.would_recommend,
            'rating_type': self.rating_type,
            'created_at': self.created_at.isoformat() if self.created_at else None
        }


# ============== PAYMENT MODELS ==============

class PaymentTransaction(db.Model):
    """M-Pesa payment records with receipt tracking"""
    __tablename__ = 'payment_transactions'
    
    id = db.Column(db.Integer, primary_key=True)
    payment_id = db.Column(db.String(20), unique=True, nullable=False,
                          default=lambda: f"PAY{datetime.utcnow().strftime('%Y%m%d')}{uuid.uuid4().hex[:6].upper()}")
    ride_id = db.Column(db.Integer, db.ForeignKey('rides.id'), nullable=False)
    
    amount = db.Column(db.Float, nullable=False)
    payment_method = db.Column(db.String(20), nullable=False)
    
    transaction_id = db.Column(db.String(100))
    reference = db.Column(db.String(100))
    checkout_request_id = db.Column(db.String(100))
    merchant_request_id = db.Column(db.String(100))
    
    result_code = db.Column(db.Integer)
    result_desc = db.Column(db.String(200))
    mpesa_receipt = db.Column(db.String(50))
    phone_number = db.Column(db.String(20))
    
    status = db.Column(db.String(20), default='pending')
    
    payment_data = db.Column(db.Text)
    receipt_url = db.Column(db.String(200))
    
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    processed_at = db.Column(db.DateTime)
    completed_at = db.Column(db.DateTime)
    refunded_at = db.Column(db.DateTime)
    
    def to_dict(self):
        return {
            'id': self.id,
            'payment_id': self.payment_id,
            'ride_id': self.ride_id,
            'amount': round(self.amount, 2),
            'payment_method': self.payment_method,
            'transaction_id': self.transaction_id,
            'reference': self.reference,
            'mpesa_receipt': self.mpesa_receipt,
            'status': self.status,
            'checkout_request_id': self.checkout_request_id,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'processed_at': self.processed_at.isoformat() if self.processed_at else None,
            'completed_at': self.completed_at.isoformat() if self.completed_at else None
        }


# ============== NOTIFICATION MODELS ==============

class Notification(db.Model):
    """In-app push notifications"""
    __tablename__ = 'notifications'
    
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    notification_id = db.Column(db.String(20), unique=True, nullable=False,
                               default=lambda: f"NTF{datetime.utcnow().strftime('%Y%m%d')}{uuid.uuid4().hex[:6].upper()}")
    
    type = db.Column(db.String(50))
    title = db.Column(db.String(200), nullable=False)
    message = db.Column(db.String(500), nullable=False)
    data = db.Column(db.Text)
    
    action = db.Column(db.String(100))
    action_data = db.Column(db.Text)
    
    is_read = db.Column(db.Boolean, default=False)
    read_at = db.Column(db.DateTime)
    
    delivered = db.Column(db.Boolean, default=False)
    delivered_at = db.Column(db.DateTime)
    
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    def to_dict(self):
        return {
            'id': self.id,
            'notification_id': self.notification_id,
            'type': self.type,
            'title': self.title,
            'message': self.message,
            'data': json.loads(self.data) if self.data else {},
            'action': self.action,
            'is_read': self.is_read,
            'created_at': self.created_at.isoformat() if self.created_at else None
        }


# ============== SURGE PRICING MODELS ==============

class SurgePricingZone(db.Model):
    """Dynamic pricing zone management"""
    __tablename__ = 'surge_pricing_zones'
    
    id = db.Column(db.Integer, primary_key=True)
    zone_id = db.Column(db.String(20), unique=True, nullable=False,
                       default=lambda: f"ZONE{uuid.uuid4().hex[:6].upper()}")
    name = db.Column(db.String(50), nullable=False)
    
    min_lat = db.Column(db.Float, nullable=False)
    max_lat = db.Column(db.Float, nullable=False)
    min_lng = db.Column(db.Float, nullable=False)
    max_lng = db.Column(db.Float, nullable=False)
    
    center_lat = db.Column(db.Float, nullable=False)
    center_lng = db.Column(db.Float, nullable=False)
    
    base_multiplier = db.Column(db.Float, default=1.0)
    current_multiplier = db.Column(db.Float, default=1.0)
    demand_threshold = db.Column(db.Integer, default=5)
    max_multiplier = db.Column(db.Float, default=2.5)
    
    current_rides = db.Column(db.Integer, default=0)
    available_riders = db.Column(db.Integer, default=0)
    demand_score = db.Column(db.Float, default=0.0)
    
    is_active = db.Column(db.Boolean, default=True)
    active_start = db.Column(db.Time)
    active_end = db.Column(db.Time)
    
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    def calculate_surge(self, current_rides, available_riders):
        self.current_rides = current_rides
        self.available_riders = available_riders
        
        if available_riders == 0:
            self.demand_score = 1.0
        else:
            self.demand_score = current_rides / available_riders
        
        if self.demand_score >= self.demand_threshold:
            multiplier = self.base_multiplier * (1 + (self.demand_score - self.demand_threshold) * 0.1)
            self.current_multiplier = min(multiplier, self.max_multiplier)
        else:
            self.current_multiplier = self.base_multiplier
        
        return round(self.current_multiplier, 2)
    
    def contains_point(self, lat, lng):
        return (self.min_lat <= lat <= self.max_lat and 
                self.min_lng <= lng <= self.max_lng)
    
    def to_dict(self):
        return {
            'id': self.id,
            'zone_id': self.zone_id,
            'name': self.name,
            'center': {
                'lat': self.center_lat,
                'lng': self.center_lng
            },
            'bounds': {
                'min_lat': self.min_lat,
                'max_lat': self.max_lat,
                'min_lng': self.min_lng,
                'max_lng': self.max_lng
            },
            'current_multiplier': round(self.current_multiplier, 2),
            'base_multiplier': round(self.base_multiplier, 2),
            'current_rides': self.current_rides,
            'available_riders': self.available_riders,
            'demand_score': round(self.demand_score, 2),
            'is_active': self.is_active
        }