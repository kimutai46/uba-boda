from datetime import datetime, timedelta
import heapq
import math
import json
from models import db, User, Ride, RiderProfile, SurgePricingZone
from utils.gps import GPSService

class DispatchService:
    """Smart dispatch algorithm for rider matching"""
    
    @staticmethod
    def find_best_rider(pickup_lat, pickup_lng, ride_id=None):
        """Find the best available rider using multi-criteria scoring"""
        # Get all available riders
        available_riders = RiderProfile.query.join(User, RiderProfile.user_id == User.id).filter(
            User.is_active == True,
            User.is_blocked == False,
            RiderProfile.is_available == True,
            RiderProfile.current_ride_id.is_(None)
        ).all()
        
        if not available_riders:
            return None
        
        scored_riders = []
        for rider_profile in available_riders:
            if not rider_profile.current_lat or not rider_profile.current_lng:
                continue
            
            # Calculate distance
            distance = GPSService.calculate_distance(
                pickup_lat, pickup_lng,
                rider_profile.current_lat, rider_profile.current_lng
            )
            
            # Skip if too far
            if distance > (rider_profile.max_ride_distance or 30):
                continue
            
            # Calculate score
            score = DispatchService.calculate_rider_score(
                rider_profile, distance, pickup_lat, pickup_lng
            )
            
            scored_riders.append({
                'rider': rider_profile,
                'score': score,
                'distance': distance
            })
        
        if not scored_riders:
            return None
        
        # Sort by score (higher is better)
        scored_riders.sort(key=lambda x: x['score'], reverse=True)
        return scored_riders[0]['rider']
    
    @staticmethod
    def calculate_rider_score(rider_profile, distance, pickup_lat, pickup_lng):
        """Calculate a score for a rider based on multiple factors"""
        score = 0
        
        # 1. Distance factor (lower distance is better)
        if distance > 0:
            distance_score = max(0, 100 - (distance * 5))
        else:
            distance_score = 100
        score += distance_score * 0.4  # 40% weight
        
        # 2. Rating factor (higher rating is better)
        user = User.query.get(rider_profile.user_id)
        if user and user.average_rating:
            rating_score = user.average_rating * 20  # 5 stars = 100
            score += rating_score * 0.3  # 30% weight
        
        # 3. Response time factor (faster is better)
        if rider_profile.average_response_time > 0:
            # Lower response time = higher score
            response_score = max(0, 100 - (rider_profile.average_response_time / 10))
            score += response_score * 0.15  # 15% weight
        
        # 4. Zone preference factor
        zone = GPSService.get_zone(pickup_lat, pickup_lng)
        if rider_profile.preferred_zones:
            preferred_zones = json.loads(rider_profile.preferred_zones)
            if zone in preferred_zones:
                score += 20  # 20 point bonus for preferred zones
        
        # 5. Experience factor
        experience_score = min(rider_profile.total_rides_completed, 100)
        score += experience_score * 0.05  # 5% weight
        
        # 6. Traffic factor (reduced score if going through traffic)
        if distance > 3:
            # Check if route is through busy areas
            traffic_factor = GPSService.get_traffic_factor(
                datetime.utcnow().weekday(),
                datetime.utcnow().hour
            )
            if traffic_factor > 1.5:
                score *= 0.9  # 10% penalty for heavy traffic
        
        # 7. Reliability factor
        if rider_profile.total_rides_cancelled > 0:
            cancellation_rate = rider_profile.total_rides_cancelled / max(rider_profile.total_rides_completed, 1)
            if cancellation_rate > 0.2:
                score *= 0.85  # 15% penalty for high cancellation rate
        
        return round(score, 2)
    
    @staticmethod
    def assign_rider_to_ride(ride_id, rider_profile):
        """Assign a rider to a ride"""
        ride = Ride.query.get(ride_id)
        if not ride:
            return False
        
        ride.rider_id = rider_profile.user_id
        ride.status = 'assigned'
        ride.assigned_at = datetime.utcnow()
        
        rider_profile.is_available = False
        rider_profile.current_ride_id = ride_id
        
        db.session.commit()
        return True
    
    @staticmethod
    def release_rider_from_ride(rider_profile):
        """Release a rider after ride completion or cancellation"""
        rider_profile.is_available = True
        rider_profile.current_ride_id = None
        db.session.commit()
    
    @staticmethod
    def update_surge_zones():
        """Update surge pricing for all zones"""
        zones = SurgePricingZone.query.filter_by(is_active=True).all()
        
        for zone in zones:
            # Count active rides in zone
            active_rides = Ride.query.filter(
                Ride.pickup_lat.between(zone.min_lat, zone.max_lat),
                Ride.pickup_lng.between(zone.min_lng, zone.max_lng),
                Ride.status.in_(['pending', 'assigned', 'arrived'])
            ).count()
            
            # Count available riders in zone
            available_riders = RiderProfile.query.filter(
                RiderProfile.current_lat.between(zone.min_lat, zone.max_lat),
                RiderProfile.current_lng.between(zone.min_lng, zone.max_lng),
                RiderProfile.is_available == True
            ).count()
            
            zone.calculate_surge(active_rides, available_riders)
        
        db.session.commit()
    
    @staticmethod
    def get_nearby_riders(lat, lng, radius=5):
        """Get all available riders within a radius"""
        riders = RiderProfile.query.join(User, RiderProfile.user_id == User.id).filter(
            User.is_active == True,
            User.is_blocked == False,
            RiderProfile.is_available == True,
            RiderProfile.current_ride_id.is_(None)
        ).all()
        
        nearby = []
        for rider in riders:
            if rider.current_lat and rider.current_lng:
                distance = GPSService.calculate_distance(
                    lat, lng,
                    rider.current_lat, rider.current_lng
                )
                if distance <= radius:
                    nearby.append({
                        'rider': rider,
                        'distance': distance,
                        'user': User.query.get(rider.user_id)
                    })
        
        return sorted(nearby, key=lambda x: x['distance'])