from geopy.distance import geodesic
from geopy.geocoders import Nominatim
import math
import json

class GPSService:
    """GPS calculations and Nairobi zone management"""
    
    # Nairobi zones with boundaries
    NAIROBI_ZONES = {
        'CBD': {'lat': -1.286389, 'lng': 36.817223, 'radius': 2},
        'Westlands': {'lat': -1.267306, 'lng': 36.813766, 'radius': 2},
        'Kileleshwa': {'lat': -1.284444, 'lng': 36.782778, 'radius': 2},
        'Kilimani': {'lat': -1.299444, 'lng': 36.782222, 'radius': 2},
        'Ngong Road': {'lat': -1.311111, 'lng': 36.782222, 'radius': 3},
        'Mombasa Road': {'lat': -1.316667, 'lng': 36.833333, 'radius': 3},
        'Thika Road': {'lat': -1.233333, 'lng': 36.883333, 'radius': 4},
        'Juja Road': {'lat': -1.283333, 'lng': 36.866667, 'radius': 3},
        'Kasarani': {'lat': -1.216667, 'lng': 36.900000, 'radius': 3},
        'Ruaka': {'lat': -1.200000, 'lng': 36.816667, 'radius': 3},
        'Kawangware': {'lat': -1.283333, 'lng': 36.733333, 'radius': 2},
        'Uthiru': {'lat': -1.266667, 'lng': 36.716667, 'radius': 2},
        'Githurai': {'lat': -1.233333, 'lng': 36.866667, 'radius': 3},
        'Donholm': {'lat': -1.298611, 'lng': 36.873611, 'radius': 2},
        'Embakasi': {'lat': -1.316667, 'lng': 36.883333, 'radius': 3},
        'Syokimau': {'lat': -1.350000, 'lng': 36.883333, 'radius': 3},
        'Athi River': {'lat': -1.366667, 'lng': 36.950000, 'radius': 4},
        'Karen': {'lat': -1.316667, 'lng': 36.716667, 'radius': 3},
        'Langata': {'lat': -1.316667, 'lng': 36.750000, 'radius': 3},
        'Kenyatta University': {'lat': -1.183333, 'lng': 36.933333, 'radius': 2}
    }
    
    @staticmethod
    def calculate_distance(lat1, lng1, lat2, lng2):
        """Calculate distance between two points in kilometers"""
        if not all([lat1, lng1, lat2, lng2]):
            return 0
        point1 = (lat1, lng1)
        point2 = (lat2, lng2)
        return geodesic(point1, point2).kilometers
    
    @staticmethod
    def calculate_eta(distance_km, traffic_factor=1.0):
        """Calculate estimated time of arrival in seconds"""
        if not distance_km or distance_km <= 0:
            return 300
        
        # Base speed: 25 km/h in city, adjusted for traffic
        base_speed = 25
        effective_speed = base_speed * (1 / traffic_factor)
        eta_seconds = (distance_km / effective_speed) * 3600
        return int(max(eta_seconds, 180))  # Minimum 3 minutes

    @staticmethod
    def calculate_fare(distance_km, surge_multiplier=1.0, base_fare=120, per_km_rate=87, min_fare=100):
        """Calculate a fare estimate for a ride."""
        if not distance_km or distance_km <= 0:
            return min_fare

        fare = base_fare + (distance_km * per_km_rate)
        fare = max(fare, min_fare)
        fare = fare * surge_multiplier
        return round(fare, 2)
    
    @staticmethod
    def get_zone(lat, lng):
        """Determine which zone a location belongs to"""
        for zone_name, zone_data in GPSService.NAIROBI_ZONES.items():
            distance = GPSService.calculate_distance(
                lat, lng,
                zone_data['lat'], zone_data['lng']
            )
            if distance <= zone_data['radius']:
                return zone_name
        return 'Other'
    
    @staticmethod
    def get_nearby_zones(lat, lng, radius=5):
        """Get all zones within a certain radius"""
        nearby_zones = []
        for zone_name, zone_data in GPSService.NAIROBI_ZONES.items():
            distance = GPSService.calculate_distance(
                lat, lng,
                zone_data['lat'], zone_data['lng']
            )
            if distance <= radius:
                nearby_zones.append({
                    'name': zone_name,
                    'distance': round(distance, 2),
                    'center': {
                        'lat': zone_data['lat'],
                        'lng': zone_data['lng']
                    }
                })
        return sorted(nearby_zones, key=lambda x: x['distance'])
    
    @staticmethod
    def calculate_route_distance(waypoints):
        """Calculate total distance for a route with waypoints"""
        if not waypoints or len(waypoints) < 2:
            return 0
        
        total_distance = 0
        for i in range(len(waypoints) - 1):
            total_distance += GPSService.calculate_distance(
                waypoints[i]['lat'], waypoints[i]['lng'],
                waypoints[i+1]['lat'], waypoints[i+1]['lng']
            )
        return total_distance
    
    @staticmethod
    def reverse_geocode(lat, lng):
        """Convert coordinates to address (requires internet)"""
        try:
            geolocator = Nominatim(user_agent="uber_boda")
            location = geolocator.reverse(f"{lat}, {lng}")
            return location.address if location else None
        except:
            return None
    
    @staticmethod
    def is_in_nairobi(lat, lng):
        """Check if coordinates are within Nairobi area"""
        # Rough bounding box for Nairobi
        return (-1.4 <= lat <= -1.1 and 36.6 <= lng <= 37.0)
    
    @staticmethod
    def get_traffic_factor(day_of_week, hour):
        """Get traffic factor based on time"""
        # Weekday peak hours: 7-9 AM, 5-7 PM
        if day_of_week in [0, 1, 2, 3, 4]:  # Monday to Friday
            if 7 <= hour <= 9:
                return 2.0  # Heavy traffic
            elif 17 <= hour <= 19:
                return 2.5  # Very heavy traffic
            elif 12 <= hour <= 14:
                return 1.5  # Moderate traffic
            else:
                return 1.0
        else:  # Weekend
            return 0.8  # Lighter traffic