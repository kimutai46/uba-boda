import os
from datetime import timedelta
from dotenv import load_dotenv

load_dotenv()

class Config:
    # Application
    APP_NAME = "Uber Boda"
    SECRET_KEY = os.environ.get('SECRET_KEY') or 'dev-secret-key-change-in-production'
    DEBUG = os.environ.get('DEBUG', 'True').lower() == 'true'
    
    # Database
    SQLALCHEMY_DATABASE_URI = os.environ.get('DATABASE_URL') or 'sqlite:///uber_boda.db'
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ECHO = False
    
    # JWT Authentication
    JWT_SECRET_KEY = os.environ.get('JWT_SECRET_KEY') or 'jwt-secret-key-change-in-production'
    JWT_ACCESS_TOKEN_EXPIRES = timedelta(hours=24)
    JWT_REFRESH_TOKEN_EXPIRES = timedelta(days=30)
    JWT_TOKEN_LOCATION = ['headers']
    JWT_HEADER_NAME = 'Authorization'
    JWT_HEADER_TYPE = 'Bearer'
    
    # Rate Limiting
    RATELIMIT_ENABLED = True
    RATELIMIT_DEFAULT = "200/hour"
    RATELIMIT_STORAGE_URL = "memory://"
    
    # CORS
    CORS_ORIGINS = os.environ.get('CORS_ORIGINS', '*')
    
    # Google Maps
    GOOGLE_MAPS_API_KEY = os.environ.get('GOOGLE_MAPS_API_KEY') or 'your-google-maps-api-key'
    
    # Ride Configuration
    BASE_FARE = 120  # KES
    PER_KM_RATE = 87 # KES
    MIN_FARE = 100  # KES
    MAX_RIDE_DISTANCE = 55  # KM
    RIDE_TIMEOUT = 300  # Seconds (5 minutes)
    SEARCH_RADIUS = 15  # KM
    WAITING_TIME = 1200  # Seconds (20 minutes)
    CANCELLATION_FEE = 87  # KES
    
    # M-Pesa Configuration
    MPESA_CONSUMER_KEY = os.environ.get('MPESA_CONSUMER_KEY')
    MPESA_CONSUMER_SECRET = os.environ.get('MPESA_CONSUMER_SECRET')
    MPESA_PASSKEY = os.environ.get('MPESA_PASSKEY')
    MPESA_SHORTCODE = os.environ.get('MPESA_SHORTCODE')
    MPESA_ENVIRONMENT = os.environ.get('MPESA_ENVIRONMENT', 'sandbox')  # sandbox or production
    MPESA_CALLBACK_URL = os.environ.get('MPESA_CALLBACK_URL', 'https://your-domain.com/api/mpesa/callback')
    
    # Surge Pricing
    SURGE_ENABLED = True
    SURGE_THRESHOLD = 3  # Number of rides in area to trigger surge
    SURGE_MULTIPLIER_MAX = 2.5
    
    # Notification
    SMS_ENABLED = True
    SMS_PROVIDER = os.environ.get('SMS_PROVIDER', 'africastalking')
    AFRICASTALKING_USERNAME = os.environ.get('AFRICASTALKING_USERNAME')
    AFRICASTALKING_API_KEY = os.environ.get('AFRICASTALKING_API_KEY')
    AFRICASTALKING_SENDER = os.environ.get('AFRICASTALKING_SENDER', 'UBERBODA')
    
    # Logging
    LOG_LEVEL = os.environ.get('LOG_LEVEL', 'INFO')
    LOG_FILE = os.environ.get('LOG_FILE', 'uber_boda.log')