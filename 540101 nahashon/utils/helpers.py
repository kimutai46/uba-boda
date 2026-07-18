import re
import random
import string
from datetime import datetime, timedelta

def validate_phone(phone):
    """Validate phone number format (Kenyan numbers)"""
    pattern = r'^\+?254[0-9]{9}$|^0[0-9]{9}$'
    return re.match(pattern, phone) is not None

def format_phone(phone):
    """Format phone number to international format"""
    if phone.startswith('0'):
        return '254' + phone[1:]
    elif phone.startswith('+'):
        return phone[1:]
    return phone

def generate_otp():
    """Generate a 6-digit OTP"""
    return ''.join(random.choices('0123456789', k=6))

def generate_reference(prefix='REF'):
    """Generate a unique reference number"""
    timestamp = datetime.utcnow().strftime('%Y%m%d%H%M%S')
    random_str = ''.join(random.choices(string.ascii_uppercase + string.digits, k=4))
    return f"{prefix}{timestamp}{random_str}"

def calculate_eta(distance_km, traffic_factor=1.0):
    """Calculate ETA in minutes"""
    if not distance_km or distance_km <= 0:
        return 5
    
    # Average speed: 25 km/h in city
    speed_kmh = 25 / traffic_factor
    eta_minutes = (distance_km / speed_kmh) * 60
    return int(max(eta_minutes, 3))  # Minimum 3 minutes

def format_currency(amount):
    """Format amount in Kenyan Shillings"""
    return f"KES {amount:,.2f}"

def parse_boolean(value):
    """Parse various boolean string representations"""
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.lower() in ['true', 'yes', '1', 't']
    return bool(value)

def get_pagination_params(request):
    """Extract pagination parameters from request"""
    page = request.args.get('page', 1, type=int)
    per_page = request.args.get('per_page', 20, type=int)
    per_page = min(per_page, 100)  # Max 100 per page
    return page, per_page

def filter_by_date_range(query, date_field, start_date, end_date):
    """Apply date range filter to query"""
    if start_date:
        query = query.filter(date_field >= start_date)
    if end_date:
        query = query.filter(date_field <= end_date)
    return query